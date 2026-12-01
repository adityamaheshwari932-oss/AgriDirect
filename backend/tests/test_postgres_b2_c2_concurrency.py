"""Isolated PostgreSQL concurrency tests for Phase B2-C2 (DB-003).

Safety Guarantees:
- Operates ONLY on `agridirect_module3_test` via `tests.pg_test_utils`.
- Never accesses `agridirect_db`.
- Leaves all pre-existing PostgreSQL test files untouched.
"""

from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import threading
from unittest.mock import patch
import uuid

from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.models.listing import ProduceCategory, ProduceListing, STATUS_ACTIVE
from app.models.notification import Notification
from app.models.offer import OFFER_STATUS_PENDING, Offer, OfferItem
from app.models.order import ORDER_STATUS_CONFIRMED, Order
from app.models.transporter_connection import TransportConnectionRequest
from app.models.user import BuyerProfile, FarmerProfile, TransporterProfile, User
from app.notifications.service import NotificationService
from app.transporters.repository import TransporterRepository
from app.transporters.schemas import (
    TransportConnectionApprovalResponse,
    TransportConnectionRequestCreate,
    TransportConnectionRequestResponse,
)
from app.transporters.service import TransporterService
from tests.pg_test_utils import (
    PG_TEST_DB_URL,
    assert_isolated_pg_database,
    assert_pg_migration_state,
    cleanup_pg_test_tables,
    ensure_pg_test_schema_at_head,
)

_pg_engine = create_engine(PG_TEST_DB_URL, pool_pre_ping=True)
_SessionLocal = sessionmaker(bind=_pg_engine, expire_on_commit=False)


@pytest.fixture(scope="module", autouse=True)
def _verify_pg_setup() -> Generator[None, None, None]:
    ensure_pg_test_schema_at_head(PG_TEST_DB_URL)
    with _pg_engine.connect() as conn:
        assert_isolated_pg_database(conn)
    cleanup_pg_test_tables(_SessionLocal)
    yield
    cleanup_pg_test_tables(_SessionLocal)


@pytest.fixture
def pg_session() -> Generator[Session, None, None]:
    cleanup_pg_test_tables(_SessionLocal)
    with _SessionLocal() as db:
        assert_pg_migration_state(db, minimum_revision="g8b9c0d1e2f3")
        yield db
    cleanup_pg_test_tables(_SessionLocal)


def _seed_pg_user(db: Session, *, role: str) -> User:
    u = User(
        email=f"pg_{role}_{uuid.uuid4().hex[:8]}@b2c2.pg",
        phone_number=f"+9192{uuid.uuid4().int % 100000000:08d}",
        password_hash="argon2id$pgstub",
        role=role,
        account_status="active",
        verification_status="verified",
    )
    db.add(u)
    db.flush()
    if role == "farmer":
        db.add(
            FarmerProfile(
                user_id=u.id,
                full_name="PG Farmer",
                farm_name="PG Farm",
                farm_location_address="Road 1",
                city="Nashik",
                state="Maharashtra",
                postal_code="422001",
            )
        )
    elif role == "buyer":
        db.add(
            BuyerProfile(
                user_id=u.id,
                contact_person_name="PG Buyer",
                business_name="PG Foods",
                business_type="wholesaler",
                delivery_receiving_address="APMC",
                city="Pune",
                state="Maharashtra",
                postal_code="411001",
            )
        )
    elif role == "transporter":
        db.add(
            TransporterProfile(
                user_id=u.id,
                business_name="PG Haul",
                contact_name="PG Driver",
                phone_number=u.phone_number or "+919200000001",
                transport_type="mini_truck",
                vehicle_capacity_kg=Decimal("2000.00"),
                vehicle_registration_number=f"MH15{uuid.uuid4().hex[:5].upper()}",
                is_available=True,
                experience_years=5,
            )
        )
    db.flush()
    return u


def _seed_pg_offer(
    db: Session, *, farmer: User, buyer: User, with_order: bool = False
) -> tuple[Offer, Order | None]:
    from app.models.chat import Conversation

    cat = ProduceCategory(name=f"PGCat-{uuid.uuid4().hex[:6]}", slug=f"pgc-{uuid.uuid4().hex[:6]}")
    db.add(cat)
    db.flush()
    listing = ProduceListing(
        farmer_id=farmer.id,
        category_id=cat.id,
        product_name="Wheat",
        title="PG Wheat",
        initial_quantity=Decimal("100.000"),
        available_quantity=Decimal("100.000"),
        unit="kg",
        price_per_unit=Decimal("30.00"),
        location_state="Maharashtra",
        location_city="Nashik",
        available_from=date.today(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=10),
        status=STATUS_ACTIVE,
    )
    db.add(listing)
    conv = Conversation(farmer_id=farmer.id, buyer_id=buyer.id)
    db.add(conv)
    db.flush()

    offer = Offer(
        offer_number=f"OFF-PG-{uuid.uuid4().hex[:6].upper()}",
        conversation_id=conv.id,
        sender_id=buyer.id,
        recipient_id=farmer.id,
        total_amount=Decimal("600.00"),
        status="accepted" if with_order else OFFER_STATUS_PENDING,
    )
    db.add(offer)
    db.flush()
    db.add(
        OfferItem(
            offer_id=offer.id,
            listing_id=listing.id,
            product_name="Wheat",
            quantity=Decimal("20.000"),
            unit="kg",
            unit_price=Decimal("30.00"),
            subtotal=Decimal("600.00"),
            status="agreed" if with_order else "proposed",
        )
    )
    order = None
    if with_order:
        order = Order(
            order_number=f"ORD-PG-{uuid.uuid4().hex[:6].upper()}",
            source_offer_id=offer.id,
            farmer_id=farmer.id,
            buyer_id=buyer.id,
            total_amount=Decimal("600.00"),
            status=ORDER_STATUS_CONFIRMED,
            transport_status="none",
        )
        db.add(order)
    db.flush()
    return offer, order


def test_pg_concurrent_offer_vs_order_transport_overlap(pg_session: Session) -> None:
    """Verify PostgreSQL Offer->Order lock & uq_transport_req_offer_transporter_active serialize overlap."""
    farmer = _seed_pg_user(pg_session, role="farmer")
    buyer = _seed_pg_user(pg_session, role="buyer")
    transporter = _seed_pg_user(pg_session, role="transporter")
    offer, order = _seed_pg_offer(pg_session, farmer=farmer, buyer=buyer, with_order=True)
    assert order is not None
    pg_session.commit()

    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, object]] = []
    lock = threading.Lock()

    def _create_req(use_order: bool, actor_id: uuid.UUID) -> None:
        with _SessionLocal() as thread_db:
            assert_isolated_pg_database(thread_db)
            user_row = thread_db.get(User, actor_id)
            svc = TransporterService(TransporterRepository(thread_db))
            payload = (
                TransportConnectionRequestCreate(
                    transporter_user_id=transporter.id,
                    order_id=order.id,
                )
                if use_order
                else TransportConnectionRequestCreate(
                    transporter_user_id=transporter.id,
                    offer_id=offer.id,
                )
            )
            barrier.wait(timeout=10)
            try:
                created = svc.create_connection_request(user_row, payload)
                with lock:
                    outcomes.append(("ok", created.id))
            except HTTPException as exc:
                with lock:
                    outcomes.append(("err", exc.status_code))

    t_offer = threading.Thread(target=_create_req, args=(False, buyer.id))
    t_order = threading.Thread(target=_create_req, args=(True, farmer.id))
    t_offer.start()
    t_order.start()
    t_offer.join(timeout=15)
    t_order.join(timeout=15)

    assert sorted(kind for kind, _ in outcomes) == ["err", "ok"]
    assert [v for k, v in outcomes if k == "err"] == [409]
    pg_session.expire_all()
    assert len(pg_session.scalars(select(TransportConnectionRequest)).all()) == 1


def test_pg_concurrent_dual_transporter_approval_on_same_offer(pg_session: Session) -> None:
    """Verify PostgreSQL partial unique index prevents dual counterparty_approved records on one offer."""
    farmer = _seed_pg_user(pg_session, role="farmer")
    buyer = _seed_pg_user(pg_session, role="buyer")
    t1 = _seed_pg_user(pg_session, role="transporter")
    t2 = _seed_pg_user(pg_session, role="transporter")
    offer, _ = _seed_pg_offer(pg_session, farmer=farmer, buyer=buyer, with_order=False)
    pg_session.commit()

    svc = TransporterService(TransporterRepository(pg_session))
    r1 = svc.create_connection_request(
        buyer, TransportConnectionRequestCreate(transporter_user_id=t1.id, offer_id=offer.id)
    )
    r2 = svc.create_connection_request(
        buyer, TransportConnectionRequestCreate(transporter_user_id=t2.id, offer_id=offer.id)
    )
    svc.accept_connection_request(t1, r1.id, TransportConnectionRequestResponse())
    svc.accept_connection_request(t2, r2.id, TransportConnectionRequestResponse())

    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, object]] = []
    lock = threading.Lock()

    def _approve(req_id: uuid.UUID) -> None:
        with _SessionLocal() as thread_db:
            assert_isolated_pg_database(thread_db)
            farmer_row = thread_db.get(User, farmer.id)
            t_svc = TransporterService(TransporterRepository(thread_db))
            barrier.wait(timeout=10)
            try:
                approved = t_svc.approve_assignment(
                    farmer_row, req_id, TransportConnectionApprovalResponse()
                )
                with lock:
                    outcomes.append(("ok", approved.id))
            except HTTPException as exc:
                with lock:
                    outcomes.append(("err", exc.status_code))

    ta = threading.Thread(target=_approve, args=(r1.id,))
    tb = threading.Thread(target=_approve, args=(r2.id,))
    ta.start()
    tb.start()
    ta.join(timeout=15)
    tb.join(timeout=15)

    assert sorted(kind for kind, _ in outcomes) == ["err", "ok"]
    assert [v for k, v in outcomes if k == "err"] == [409]
    pg_session.expire_all()
    approved_rows = pg_session.scalars(
        select(TransportConnectionRequest).where(
            TransportConnectionRequest.offer_id == offer.id,
            TransportConnectionRequest.status == "counterparty_approved",
        )
    ).all()
    assert len(approved_rows) == 1


def test_pg_notification_post_commit_email_and_rollback_suppression(pg_session: Session) -> None:
    """Verify PostgreSQL after_commit/after_rollback email semantics for commit=False notifications."""
    buyer = _seed_pg_user(pg_session, role="buyer")
    pg_session.commit()

    notif_svc = NotificationService(pg_session)
    with patch("app.notifications.service.send_email_notification") as spy_email:
        notif_svc.notify_offer_received(buyer.id, uuid.uuid4(), "OFF-PG-RB", commit=False)
        assert spy_email.call_count == 0
        pg_session.rollback()
        assert spy_email.call_count == 0
        assert len(pg_session.scalars(select(Notification)).all()) == 0

        notif_svc.notify_offer_received(buyer.id, uuid.uuid4(), "OFF-PG-OK", commit=False)
        assert spy_email.call_count == 0
        pg_session.commit()
        assert spy_email.call_count == 1
        assert len(pg_session.scalars(select(Notification)).all()) == 1
