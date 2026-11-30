"""Phase B2-E2 genuine PostgreSQL concurrency, locking, and transaction rollback tests.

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
from app.models.offer import OFFER_STATUS_ACCEPTED, Offer
from app.models.order import (
    ORDER_STATUS_CANCELLED,
    ORDER_STATUS_COMPLETED,
    ORDER_STATUS_CONFIRMED,
    Order,
    OrderItem,
)
from app.models.requirement import (
    BuyerRequirement,
    REQUIREMENT_STATUS_ACTIVE,
    REQUIREMENT_STATUS_PARTIALLY_FULFILLED,
)
from app.models.requirement_approval import (
    APPROVAL_STATUS_APPROVED,
    APPROVAL_STATUS_PENDING,
    APPROVAL_STATUS_REJECTED,
    RequirementFulfillmentApproval,
)
from app.models.review import RatingReview
from app.models.user import BuyerProfile, FarmerProfile, TransporterProfile, User
from app.offers.schemas import OfferCreate, OfferItemCreate
from app.offers.service import OfferService
from app.orders.schemas import OrderCancelRequest, OrderCreateRequest
from app.orders.service import OrderService
from app.requirements.approval_service import FulfillmentApprovalService
from app.requirements.schemas import (
    ApproveFulfillmentRequest,
    RejectFulfillmentRequest,
)
from app.reviews.schemas import ReviewCreate
from app.reviews.service import ReviewService
from app.transporters.repository import TransporterRepository
from app.transporters.schemas import OrderTransportCoordinationRequest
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
        email=f"pg_{role}_{uuid.uuid4().hex[:8]}@b2e2.pg",
        phone_number=f"+9194{uuid.uuid4().int % 100000000:08d}",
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
                farm_location_address="Survey 12",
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
                business_name="PG Buyer Co",
                business_type="wholesaler",
                delivery_receiving_address="APMC Plot 9",
                city="Pune",
                state="Maharashtra",
                postal_code="411001",
            )
        )
    elif role == "transporter":
        db.add(
            TransporterProfile(
                user_id=u.id,
                business_name="PG Logistics",
                contact_name="PG Driver",
                phone_number=u.phone_number or "+919400000001",
                transport_type="refrigerated",
                vehicle_capacity_kg=Decimal("5000.00"),
                vehicle_registration_number=f"MH14{uuid.uuid4().hex[:6].upper()}",
            )
        )
    db.flush()
    return u


def _seed_pg_listing(db: Session, farmer: User, *, qty: Decimal = Decimal("50.000")) -> ProduceListing:
    cat = db.execute(select(ProduceCategory).limit(1)).scalar_one_or_none()
    if cat is None:
        cat = ProduceCategory(name="Grains", slug=f"grains-{uuid.uuid4().hex[:6]}")
        db.add(cat)
        db.flush()
    listing = ProduceListing(
        farmer_id=farmer.id,
        category_id=cat.id,
        product_name="Wheat",
        title="Lokwan Wheat",
        initial_quantity=qty,
        available_quantity=qty,
        unit="kg",
        price_per_unit=Decimal("40.00"),
        location_city="Nashik",
        location_state="Maharashtra",
        available_from=date.today(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        status=STATUS_ACTIVE,
    )
    db.add(listing)
    db.flush()
    return listing


# ===========================================================================
# 1. Offer Accept vs Withdraw Concurrent PG Serialization
# ===========================================================================


def test_pg_concurrent_offer_accept_vs_withdraw_race(pg_session: Session) -> None:
    """Two concurrent sessions racing accept_offer vs withdraw_offer serialize cleanly via FOR UPDATE."""
    farmer = _seed_pg_user(pg_session, role="farmer")
    buyer = _seed_pg_user(pg_session, role="buyer")
    listing = _seed_pg_listing(pg_session, farmer, qty=Decimal("40.000"))
    pg_session.commit()

    offer_srv = OfferService(pg_session)
    offer = offer_srv.create_offer(
        buyer,
        OfferCreate(
            recipient_id=farmer.id,
            items=[
                OfferItemCreate(
                    listing_id=listing.id,
                    product_name="Wheat",
                    quantity=Decimal("15.000"),
                    unit="kg",
                    unit_price=Decimal("40.00"),
                )
            ],
        ),
    )
    offer_id = offer.id
    farmer_id = farmer.id
    buyer_id = buyer.id
    listing_id = listing.id

    barrier = threading.Barrier(2, timeout=15)
    outcomes: dict[str, str] = {}

    def _run_accept() -> None:
        with _SessionLocal() as s:
            assert_isolated_pg_database(s)
            actor = s.get(User, farmer_id)
            barrier.wait()
            try:
                OfferService(s).accept_offer(actor, offer_id)
                outcomes["accept"] = "ok"
            except HTTPException as exc:
                s.rollback()
                outcomes["accept"] = f"http:{exc.status_code}"

    def _run_withdraw() -> None:
        with _SessionLocal() as s:
            assert_isolated_pg_database(s)
            actor = s.get(User, buyer_id)
            barrier.wait()
            try:
                OfferService(s).withdraw_offer(actor, offer_id)
                outcomes["withdraw"] = "ok"
            except HTTPException as exc:
                s.rollback()
                outcomes["withdraw"] = f"http:{exc.status_code}"

    t1 = threading.Thread(target=_run_accept)
    t2 = threading.Thread(target=_run_withdraw)
    t1.start()
    t2.start()
    t1.join(timeout=20)
    t2.join(timeout=20)
    assert not t1.is_alive() and not t2.is_alive()

    assert set(outcomes.values()) == {"ok", "http:409"}

    with _SessionLocal() as check:
        db_offer = check.get(Offer, offer_id)
        db_listing = check.get(ProduceListing, listing_id)
        orders = check.query(Order).filter(Order.source_offer_id == offer_id).all()
        assert db_offer is not None and db_listing is not None
        if outcomes["accept"] == "ok":
            assert db_offer.status == OFFER_STATUS_ACCEPTED
            assert len(orders) == 1
            assert db_listing.available_quantity == Decimal("25.000")
        else:
            assert db_offer.status == "withdrawn"
            assert len(orders) == 0
            assert db_listing.available_quantity == Decimal("40.000")


# ===========================================================================
# 2. Transporter In-Transit Update vs Order Cancellation PG Race
# ===========================================================================


def test_pg_concurrent_transport_in_transit_vs_order_cancel_race(
    pg_session: Session,
) -> None:
    """Concurrent transporter coordination vs order cancel never leaves an active transit on cancelled order."""
    farmer = _seed_pg_user(pg_session, role="farmer")
    buyer = _seed_pg_user(pg_session, role="buyer")
    transporter = _seed_pg_user(pg_session, role="transporter")
    listing = _seed_pg_listing(pg_session, farmer, qty=Decimal("20.000"))
    pg_session.commit()

    order_resp = OrderService(pg_session).create_direct_order(
        buyer,
        OrderCreateRequest(
            listing_id=listing.id,
            quantity=Decimal("10.000"),
            delivery_destination_address="Pune Dock",
        ),
    )
    order = pg_session.get(Order, order_resp.id)
    assert order is not None
    order.transporter_id = transporter.id
    order.transport_status = "assigned"
    order.status = ORDER_STATUS_CONFIRMED
    pg_session.commit()

    order_id = order.id
    buyer_id = buyer.id
    transporter_id = transporter.id

    barrier = threading.Barrier(2, timeout=15)
    outcomes: dict[str, str] = {}

    def _run_transit() -> None:
        with _SessionLocal() as s:
            assert_isolated_pg_database(s)
            actor = s.get(User, transporter_id)
            barrier.wait()
            try:
                TransporterService(TransporterRepository(s)).coordinate_order_transport(
                    actor,
                    order_id,
                    OrderTransportCoordinationRequest(transport_status="in_transit"),
                )
                outcomes["transit"] = "ok"
            except HTTPException as exc:
                s.rollback()
                outcomes["transit"] = f"http:{exc.status_code}"

    def _run_cancel() -> None:
        with _SessionLocal() as s:
            assert_isolated_pg_database(s)
            actor = s.get(User, buyer_id)
            barrier.wait()
            try:
                OrderService(s).cancel_order(
                    actor, order_id, OrderCancelRequest(reason="Buyer cancelled")
                )
                outcomes["cancel"] = "ok"
            except HTTPException as exc:
                s.rollback()
                outcomes["cancel"] = f"http:{exc.status_code}"

    t1 = threading.Thread(target=_run_transit)
    t2 = threading.Thread(target=_run_cancel)
    t1.start()
    t2.start()
    t1.join(timeout=20)
    t2.join(timeout=20)
    assert not t1.is_alive() and not t2.is_alive()

    # Cancel always succeeds (ORDER_STATUS_CONFIRMED); transit either loses (409) or occurred before cancel reset
    assert outcomes["cancel"] == "ok"
    assert outcomes["transit"] in {"ok", "http:409"}

    with _SessionLocal() as check:
        db_order = check.get(Order, order_id)
        db_listing = check.get(ProduceListing, listing.id)
        t_actor = check.get(User, transporter_id)
        assert db_order is not None and db_listing is not None and t_actor is not None
        assert db_order.status == ORDER_STATUS_CANCELLED
        assert db_listing.available_quantity == Decimal("20.000")
        if outcomes["transit"] == "ok":
            assert db_order.transport_status == "in_transit"
        else:
            assert db_order.transport_status == "assigned"

        # Any further transport progress after cancellation is strictly blocked (409)
        with pytest.raises(HTTPException) as post_cancel_exc:
            TransporterService(TransporterRepository(check)).coordinate_order_transport(
                t_actor,
                order_id,
                OrderTransportCoordinationRequest(transport_status="delivered"),
            )
        assert post_cancel_exc.value.status_code == 409


# ===========================================================================
# 3. Fulfillment Approval Approve vs Reject Race + Notification Atomicity
# ===========================================================================


def test_pg_concurrent_fulfillment_approve_vs_reject_race(pg_session: Session) -> None:
    """Tier 4->5 FOR UPDATE locking ensures approve vs reject produces single outcome & 1 notification."""
    farmer = _seed_pg_user(pg_session, role="farmer")
    buyer = _seed_pg_user(pg_session, role="buyer")
    req = BuyerRequirement(
        buyer_id=buyer.id,
        product_name="Wheat",
        title="PG Wheat Need",
        required_quantity=Decimal("100.000"),
        remaining_quantity=Decimal("100.000"),
        unit="kg",
        destination_state="Maharashtra",
        destination_city="Pune",
        required_by_date=date.today() + timedelta(days=20),
        status=REQUIREMENT_STATUS_ACTIVE,
    )
    pg_session.add(req)
    pg_session.flush()
    order = Order(
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        buyer_id=buyer.id,
        farmer_id=farmer.id,
        total_amount=Decimal("800.00"),
        status=ORDER_STATUS_CONFIRMED,
        delivery_destination_address="Pune",
    )
    pg_session.add(order)
    pg_session.flush()
    item = OrderItem(
        order_id=order.id,
        buyer_requirement_id=req.id,
        product_name="Wheat",
        quantity=Decimal("25.000"),
        unit="kg",
        unit_price=Decimal("32.00"),
        subtotal=Decimal("800.00"),
    )
    pg_session.add(item)
    pg_session.flush()
    approval = RequirementFulfillmentApproval(
        requirement_id=req.id,
        order_id=order.id,
        order_item_id=item.id,
        proposed_quantity=Decimal("25.000"),
        status=APPROVAL_STATUS_PENDING,
    )
    pg_session.add(approval)
    pg_session.commit()

    approval_id = approval.id
    req_id = req.id
    buyer_id = buyer.id
    farmer_id = farmer.id

    barrier = threading.Barrier(2, timeout=15)
    outcomes: dict[str, str] = {}

    def _run_approve() -> None:
        with _SessionLocal() as s:
            assert_isolated_pg_database(s)
            actor = s.get(User, buyer_id)
            barrier.wait()
            try:
                FulfillmentApprovalService(s).approve_fulfillment(
                    actor,
                    approval_id,
                    ApproveFulfillmentRequest(approved_quantity=Decimal("25.000")),
                )
                outcomes["approve"] = "ok"
            except HTTPException as exc:
                s.rollback()
                outcomes["approve"] = f"http:{exc.status_code}"

    def _run_reject() -> None:
        with _SessionLocal() as s:
            assert_isolated_pg_database(s)
            actor = s.get(User, buyer_id)
            barrier.wait()
            try:
                FulfillmentApprovalService(s).reject_fulfillment(
                    actor,
                    approval_id,
                    RejectFulfillmentRequest(reason="Reject race"),
                )
                outcomes["reject"] = "ok"
            except HTTPException as exc:
                s.rollback()
                outcomes["reject"] = f"http:{exc.status_code}"

    t1 = threading.Thread(target=_run_approve)
    t2 = threading.Thread(target=_run_reject)
    t1.start()
    t2.start()
    t1.join(timeout=20)
    t2.join(timeout=20)
    assert not t1.is_alive() and not t2.is_alive()

    assert set(outcomes.values()) == {"ok", "http:409"}

    with _SessionLocal() as check:
        db_req = check.get(BuyerRequirement, req_id)
        db_appr = check.get(RequirementFulfillmentApproval, approval_id)
        farmer_notifs = check.query(Notification).filter(Notification.user_id == farmer_id).all()
        assert db_req is not None and db_appr is not None
        assert len(farmer_notifs) == 1
        if outcomes["approve"] == "ok":
            assert db_appr.status == APPROVAL_STATUS_APPROVED
            assert db_req.remaining_quantity == Decimal("75.000")
            assert db_req.status == REQUIREMENT_STATUS_PARTIALLY_FULFILLED
            assert farmer_notifs[0].event_type == "requirement_fulfillment_approved"
        else:
            assert db_appr.status == APPROVAL_STATUS_REJECTED
            assert db_req.remaining_quantity == Decimal("100.000")
            assert db_req.status == REQUIREMENT_STATUS_ACTIVE
            assert farmer_notifs[0].event_type == "requirement_fulfillment_rejected"


# ===========================================================================
# 4. PostgreSQL Atomic Rollback When Shared-Transaction Notification Fails
# ===========================================================================


def test_pg_review_notification_failure_rolls_back_review_atomically(
    pg_session: Session,
) -> None:
    """Notification creation failure inside ReviewService rolls back RatingReview cleanly on PG."""
    farmer = _seed_pg_user(pg_session, role="farmer")
    buyer = _seed_pg_user(pg_session, role="buyer")
    order = Order(
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        buyer_id=buyer.id,
        farmer_id=farmer.id,
        total_amount=Decimal("500.00"),
        status=ORDER_STATUS_COMPLETED,
        delivery_destination_address="Pune",
    )
    pg_session.add(order)
    pg_session.commit()

    rev_srv = ReviewService(pg_session)
    with patch.object(
        rev_srv.notification_service,
        "create_notification",
        side_effect=RuntimeError("PG notification failure"),
    ):
        with pytest.raises(RuntimeError):
            rev_srv.submit_review(
                buyer,
                ReviewCreate(order_id=order.id, overall_rating=5, comment="Atomic check"),
            )
        pg_session.rollback()

    assert pg_session.query(RatingReview).filter(RatingReview.order_id == order.id).count() == 0
    assert pg_session.query(Notification).count() == 0
