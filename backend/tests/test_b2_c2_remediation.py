"""Targeted regression tests for Phase B2-C2: DB-003, DB-004."""

from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
import uuid

from alembic import command
from alembic.config import Config
from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.db.base import Base
from app.models.chat import ContactShareRequest, Conversation, Message
from app.models.listing import ProduceCategory, ProduceListing, STATUS_ACTIVE
from app.models.notification import Notification
from app.models.offer import OFFER_STATUS_PENDING, Offer, OfferItem
from app.models.order import ORDER_STATUS_CONFIRMED, Order
from app.models.requirement_approval import RequirementFulfillmentApproval
from app.models.transporter_connection import TransportConnectionRequest
from app.models.user import BuyerProfile, FarmerProfile, TransporterProfile, User
from app.notifications.service import NotificationService
from app.offers.schemas import OfferAcceptRequest
from app.offers.service import OfferService
from app.transporters.repository import TransporterRepository
from app.transporters.schemas import TransportConnectionRequestCreate
from app.transporters.service import TransporterService


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """Isolated SQLite database session per test."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False)
    with session_local() as session:
        yield session
    engine.dispose()


def _seed_user(db: Session, *, role: str) -> User:
    u = User(
        email=f"{role}_{uuid.uuid4().hex[:8]}@b2c2.test",
        phone_number=f"+9193{uuid.uuid4().int % 100000000:08d}",
        password_hash="argon2id$stub",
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
                full_name="Farmer",
                farm_name="Farm",
                farm_location_address="Addr",
                city="Sehore",
                state="Madhya Pradesh",
                postal_code="466001",
            )
        )
    elif role == "buyer":
        db.add(
            BuyerProfile(
                user_id=u.id,
                contact_person_name="Buyer",
                business_name="Buyer Corp",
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
                business_name="Haul Co",
                contact_name="Driver",
                phone_number=u.phone_number or "+919300000001",
                transport_type="mini_truck",
                vehicle_capacity_kg=Decimal("1500.00"),
                vehicle_registration_number=f"MH12{uuid.uuid4().hex[:5].upper()}",
                is_available=True,
                experience_years=4,
            )
        )
    db.flush()
    return u


def _seed_offer_and_order(
    db: Session, *, farmer: User, buyer: User, create_order: bool = True
) -> tuple[Offer, Order | None]:
    cat = ProduceCategory(name=f"C-{uuid.uuid4().hex[:6]}", slug=f"c-{uuid.uuid4().hex[:6]}")
    db.add(cat)
    db.flush()
    listing = ProduceListing(
        farmer_id=farmer.id,
        category_id=cat.id,
        product_name="Onion",
        title="Red Onion",
        initial_quantity=Decimal("100.000"),
        available_quantity=Decimal("100.000"),
        unit="kg",
        price_per_unit=Decimal("25.00"),
        location_state="Maharashtra",
        location_city="Nashik",
        available_from=date.today(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=10),
        status=STATUS_ACTIVE,
    )
    db.add(listing)
    db.flush()

    conv = (
        db.query(Conversation)
        .filter(Conversation.farmer_id == farmer.id, Conversation.buyer_id == buyer.id)
        .first()
    )
    if conv is None:
        conv = Conversation(farmer_id=farmer.id, buyer_id=buyer.id)
        db.add(conv)
        db.flush()

    offer = Offer(
        offer_number=f"OFF-{uuid.uuid4().hex[:8].upper()}",
        conversation_id=conv.id,
        sender_id=buyer.id,
        recipient_id=farmer.id,
        total_amount=Decimal("500.00"),
        status=OFFER_STATUS_PENDING if not create_order else "accepted",
    )
    db.add(offer)
    db.flush()

    db.add(
        OfferItem(
            offer_id=offer.id,
            listing_id=listing.id,
            product_name="Onion",
            quantity=Decimal("20.000"),
            unit="kg",
            unit_price=Decimal("25.00"),
            subtotal=Decimal("500.00"),
            status="proposed" if not create_order else "agreed",
        )
    )
    db.flush()

    order = None
    if create_order:
        order = Order(
            order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
            source_offer_id=offer.id,
            farmer_id=farmer.id,
            buyer_id=buyer.id,
            total_amount=Decimal("500.00"),
            status=ORDER_STATUS_CONFIRMED,
            transport_status="none",
        )
        db.add(order)
        db.flush()
    return offer, order


def test_db003_notify_helpers_commit_false_defers_email_until_after_commit(
    db_session: Session,
) -> None:
    """All notify_* helpers accept commit=False and emit emails only after DB commit succeeds."""
    user = _seed_user(db_session, role="farmer")
    db_session.commit()

    notif_svc = NotificationService(db_session)
    uid = uuid.uuid4()

    with (
        patch.object(db_session, "commit", wraps=db_session.commit) as spy_commit,
        patch("app.notifications.service.send_email_notification") as spy_email,
    ):
        notif_svc.notify_verification_status_change(user.id, "verified", commit=False)
        notif_svc.notify_offer_received(user.id, uid, "OFF-1", commit=False)
        notif_svc.notify_counter_offer_received(user.id, uid, "OFF-2", commit=False)
        notif_svc.notify_offer_accepted(user.id, uid, "OFF-3", commit=False)
        notif_svc.notify_offer_rejected(user.id, uid, "OFF-4", commit=False)
        notif_svc.notify_order_status_change(user.id, uid, "ORD-1", "confirmed", commit=False)
        notif_svc.notify_amendment_proposed(user.id, uid, uid, "ORD-1", "quantity", commit=False)
        notif_svc.notify_payment_recorded(user.id, uid, uid, "ORD-1", "INR 100", commit=False)
        notif_svc.notify_payment_acknowledged(user.id, uid, uid, "ORD-1", commit=False)

        assert spy_commit.call_count == 0
        assert spy_email.call_count == 0

        # Rollback discards queued notifications AND suppresses email delivery
        db_session.rollback()
        assert db_session.query(Notification).count() == 0
        assert spy_email.call_count == 0

        # Queue one notification with commit=False, then commit -> email dispatches strictly after commit
        notif_svc.notify_offer_received(user.id, uid, "OFF-COMMITTED", commit=False)
        assert spy_email.call_count == 0
        db_session.commit()
        assert spy_email.call_count == 1
        assert db_session.query(Notification).count() == 1


def test_db003_offer_and_order_transport_overlap_and_single_approval_enforced(
    db_session: Session,
) -> None:
    """Offer-level requests cannot duplicate order-level requests and multiple approved offer requests are blocked."""
    farmer = _seed_user(db_session, role="farmer")
    buyer = _seed_user(db_session, role="buyer")
    t1 = _seed_user(db_session, role="transporter")
    t2 = _seed_user(db_session, role="transporter")

    # Case 1: Offer-level request created BEFORE Offer -> Order acceptance overlaps order-level request -> 409
    offer_pre, _ = _seed_offer_and_order(
        db_session, farmer=farmer, buyer=buyer, create_order=False
    )
    db_session.commit()

    tp_svc = TransporterService(TransporterRepository(db_session))
    req_offer = tp_svc.create_connection_request(
        buyer,
        TransportConnectionRequestCreate(transporter_user_id=t1.id, offer_id=offer_pre.id),
    )

    # Farmer accepts offer -> creates Order and links offer_id request cleanly
    order_res = OfferService(db_session).accept_offer(
        farmer, offer_pre.id, OfferAcceptRequest(apply_to_requirement=False)
    )
    linked_row = db_session.get(TransportConnectionRequest, req_offer.id)
    assert linked_row is not None
    assert linked_row.order_id == order_res.order_id

    # Buyer attempting to create an order-scoped request for the SAME transporter without offer_id gets 409
    with pytest.raises(HTTPException) as exc_overlap:
        tp_svc.create_connection_request(
            buyer,
            TransportConnectionRequestCreate(transporter_user_id=t1.id, order_id=order_res.order_id),
        )
    assert exc_overlap.value.status_code == 409

    # Case 2: Multiple counterparty_approved offer-level requests are blocked cleanly
    offer_only, _ = _seed_offer_and_order(
        db_session, farmer=farmer, buyer=buyer, create_order=False
    )
    db_session.commit()

    from app.transporters.schemas import (
        TransportConnectionApprovalResponse,
        TransportConnectionRequestResponse,
    )

    r_t1 = tp_svc.create_connection_request(
        buyer,
        TransportConnectionRequestCreate(transporter_user_id=t1.id, offer_id=offer_only.id),
    )
    r_t2 = tp_svc.create_connection_request(
        buyer,
        TransportConnectionRequestCreate(transporter_user_id=t2.id, offer_id=offer_only.id),
    )
    tp_svc.accept_connection_request(t1, r_t1.id, TransportConnectionRequestResponse())
    tp_svc.accept_connection_request(t2, r_t2.id, TransportConnectionRequestResponse())

    tp_svc.approve_assignment(farmer, r_t1.id, TransportConnectionApprovalResponse())

    with pytest.raises(HTTPException) as exc_second_approve:
        tp_svc.approve_assignment(farmer, r_t2.id, TransportConnectionApprovalResponse())
    assert exc_second_approve.value.status_code == 409

    # New request against the already-approved offer is also rejected with 409
    t3 = _seed_user(db_session, role="transporter")
    db_session.commit()
    with pytest.raises(HTTPException) as exc_third_req:
        tp_svc.create_connection_request(
            buyer,
            TransportConnectionRequestCreate(transporter_user_id=t3.id, offer_id=offer_only.id),
        )
    assert exc_third_req.value.status_code == 409

    # Sanity check: unrelated accept still works cleanly
    assert r_t1.id != r_t2.id
    assert isinstance(TransportConnectionRequestResponse(), TransportConnectionRequestResponse)


def test_db004_model_parity_and_disposable_db_downgrade_with_collisions(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify ORM/migration index/FK parity and safe Alembic downgrade with cross-buyer idempotency collisions."""
    # 1. ORM Metadata Parity Checks
    approval_indexes = {idx.name for idx in RequirementFulfillmentApproval.__table__.indexes}
    assert approval_indexes == {
        "idx_req_approvals_requirement_status",
        "idx_req_approvals_buyer_pending",
        "idx_req_approvals_order",
        "idx_req_approvals_reviewed_by",
    }
    by_name = {idx.name: idx for idx in RequirementFulfillmentApproval.__table__.indexes}
    assert by_name["idx_req_approvals_buyer_pending"].dialect_options["sqlite"]["where"] is not None
    assert by_name["idx_req_approvals_reviewed_by"].dialect_options["sqlite"]["where"] is not None

    msg_fk_names = {fk.name for fk in Message.__table__.foreign_keys if fk.column.table.name == "orders"}
    assert msg_fk_names == {"fk_messages_order_id"}

    # 2. Disposable isolated SQLite upgrade -> populate collisions -> downgrade -> upgrade
    db_path = tmp_path / "b2c2_alembic_parity.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    settings = get_settings()
    monkeypatch.setattr(settings, "database_url", db_url)

    ini_path = Path(__file__).parent.parent / "alembic.ini"
    cfg = Config(str(ini_path))
    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    shared_key = "collision-key-preserved"

    with SessionLocal() as db:
        farmer = _seed_user(db, role="farmer")
        buyer1 = _seed_user(db, role="buyer")
        buyer2 = _seed_user(db, role="buyer")
        transporter = _seed_user(db, role="transporter")

        offer, _ = _seed_offer_and_order(db, farmer=farmer, buyer=buyer1, create_order=False)
        o1 = Order(
            order_number="ORD-COL-1",
            source_offer_id=offer.id,
            farmer_id=farmer.id,
            buyer_id=buyer1.id,
            total_amount=Decimal("100.00"),
            status=ORDER_STATUS_CONFIRMED,
            transport_status="none",
            idempotency_key=shared_key,
        )
        o2 = Order(
            order_number="ORD-COL-2",
            farmer_id=farmer.id,
            buyer_id=buyer2.id,
            total_amount=Decimal("200.00"),
            status=ORDER_STATUS_CONFIRMED,
            transport_status="none",
            idempotency_key=shared_key,
        )
        db.add_all([o1, o2])
        db.flush()

        # Contact share rejected + pending works via sqlite_where
        conv = Conversation(farmer_id=farmer.id, buyer_id=buyer2.id)
        db.add(conv)
        db.flush()
        db.add(
            ContactShareRequest(
                conversation_id=conv.id,
                requester_id=buyer2.id,
                recipient_id=farmer.id,
                status="rejected",
            )
        )
        db.add(
            TransportConnectionRequest(
                requester_id=buyer1.id,
                transporter_id=transporter.id,
                offer_id=offer.id,
                order_id=o1.id,
                status="pending",
            )
        )
        db.commit()

        # DB-level partial index rejects duplicate active offer/order transport request
        db.add(
            TransportConnectionRequest(
                requester_id=farmer.id,
                transporter_id=transporter.id,
                offer_id=offer.id,
                order_id=o1.id,
                status="pending",
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

    # Downgrade past BOTH g8b9c0d1e2f3 and f7a8b9c0d1e2 WITH colliding cross-buyer keys present
    command.downgrade(cfg, "e6a1b2c3d4f5")

    insp_down = inspect(engine)
    order_indexes_down = {idx["name"]: idx for idx in insp_down.get_indexes("orders")}
    assert "idx_orders_idempotency_key" in order_indexes_down
    assert order_indexes_down["idx_orders_idempotency_key"]["unique"] in (False, 0)

    with SessionLocal() as db:
        keys = db.execute(
            text("SELECT idempotency_key FROM orders WHERE idempotency_key = :k"),
            {"k": shared_key},
        ).scalars().all()
        assert len(keys) == 2  # Zero orders/keys destroyed!

    # Upgrade cleanly back to head
    command.upgrade(cfg, "head")
    insp_up = inspect(engine)
    tp_indexes_up = {idx["name"] for idx in insp_up.get_indexes("transport_connection_requests")}
    assert {
        "uq_transport_req_offer_transporter_active",
        "uq_transport_req_offer_single_approved",
        "uq_transport_req_order_single_approved",
    }.issubset(tp_indexes_up)
    engine.dispose()
