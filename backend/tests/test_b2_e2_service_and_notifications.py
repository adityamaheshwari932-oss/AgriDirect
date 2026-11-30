"""Phase B2-E2 targeted backend service-layer, repository, and notification tests.

Focuses on uncovered branches and cross-module transaction boundaries identified in B2-D/E1:
- FulfillmentApprovalService (verification/role guards, 404/409/422, transient retry -> 503).
- ChatService (account/verification checks, offer/listing/requirement context edge cases).
- ReviewService (standing checks, admin guard, pagination clamping, 404 anti-enumeration).
- TransporterService (profile/service-area ownership & conflict edge cases).
- AdminCatalogRepository (search, has_reports=False, sort_by, empty list short-circuits).
- NotificationService & lifecycle notification persistence / rollback safety.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import uuid

from fastapi import HTTPException
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.admin.repository import AdminCatalogRepository
from app.chat.service import ChatService
from app.db.base import Base
from app.models.chat import Conversation
from app.models.listing import ProduceCategory, ProduceListing, STATUS_ACTIVE, STATUS_DRAFT
from app.models.notification import Notification
from app.models.offer import OFFER_STATUS_PENDING, Offer
from app.models.order import (
    ORDER_STATUS_COMPLETED,
    ORDER_STATUS_CONFIRMED,
    Order,
    OrderItem,
)
from app.models.report import REPORT_CATEGORY_FRAUD, REPORT_STATUS_OPEN, UserReport
from app.models.requirement import (
    BuyerRequirement,
    REQUIREMENT_STATUS_ACTIVE,
    REQUIREMENT_STATUS_CLOSED,
)
from app.models.requirement_approval import (
    APPROVAL_STATUS_PENDING,
    RequirementFulfillmentApproval,
)
from app.models.user import (
    BuyerProfile,
    FarmerProfile,
    TransporterProfile,
    User,
)
from app.notifications.service import NotificationService
from app.offers.schemas import OfferCreate, OfferItemCreate
from app.offers.service import OfferService
from app.orders.schemas import OrderCreateRequest
from app.orders.service import OrderService
from app.reports.schemas import ReportModerateRequest
from app.reports.service import ReportService
from app.requirements.approval_service import FulfillmentApprovalService
from app.requirements.schemas import (
    ApproveFulfillmentRequest,
    RejectFulfillmentRequest,
)
from app.reviews.schemas import ReviewCreate
from app.reviews.service import ReviewService
from app.transporters.repository import TransporterRepository
from app.transporters.schemas import ServiceAreaCreate, ServiceAreaUpdate
from app.transporters.service import TransporterService


@pytest.fixture
def db_session() -> Session:
    """Provide an isolated in-memory SQLite session with foreign keys enabled."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


def _create_user(
    db: Session,
    *,
    role: str,
    account_status: str = "active",
    verification_status: str = "verified",
) -> User:
    u = User(
        email=f"{role}_{uuid.uuid4().hex[:8]}@b2e2.test",
        phone_number=f"+9195{uuid.uuid4().int % 100000000:08d}",
        password_hash="argon2id$test",
        role=role,
        account_status=account_status,
        verification_status=verification_status,
    )
    db.add(u)
    db.flush()
    if role == "farmer":
        db.add(
            FarmerProfile(
                user_id=u.id,
                full_name="Farmer Name",
                farm_name="Green Farm",
                farm_location_address="Plot 1",
                city="Nashik",
                state="Maharashtra",
                postal_code="422001",
            )
        )
    elif role == "buyer":
        db.add(
            BuyerProfile(
                user_id=u.id,
                contact_person_name="Buyer Name",
                business_name="Agri Corp",
                business_type="wholesaler",
                delivery_receiving_address="Dock 2",
                city="Pune",
                state="Maharashtra",
                postal_code="411001",
            )
        )
    elif role == "transporter":
        db.add(
            TransporterProfile(
                user_id=u.id,
                business_name="Mandi Express",
                contact_name="Driver Singh",
                phone_number=u.phone_number or "+919500000001",
                transport_type="refrigerated",
                vehicle_capacity_kg=Decimal("5000.00"),
                vehicle_registration_number=f"MH12{uuid.uuid4().hex[:6].upper()}",
            )
        )
    db.flush()
    return u


def _create_listing(
    db: Session, farmer: User, *, status_val: str = STATUS_ACTIVE
) -> ProduceListing:
    cat = db.query(ProduceCategory).first()
    if cat is None:
        cat = ProduceCategory(name="Vegetables", slug=f"veg-{uuid.uuid4().hex[:6]}")
        db.add(cat)
        db.flush()
    listing = ProduceListing(
        farmer_id=farmer.id,
        category_id=cat.id,
        product_name="Onion",
        title="Fresh Red Onion",
        initial_quantity=Decimal("100.000"),
        available_quantity=Decimal("100.000"),
        unit="kg",
        price_per_unit=Decimal("30.00"),
        location_city="Nashik",
        location_state="Maharashtra",
        available_from=date.today(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=30),
        status=status_val,
    )
    db.add(listing)
    db.flush()
    return listing


def _create_requirement(
    db: Session, buyer: User, *, status_val: str = REQUIREMENT_STATUS_ACTIVE
) -> BuyerRequirement:
    req = BuyerRequirement(
        buyer_id=buyer.id,
        product_name="Onion",
        title="Bulk Onion Need",
        required_quantity=Decimal("100.000"),
        remaining_quantity=Decimal("100.000"),
        unit="kg",
        destination_state="Maharashtra",
        destination_city="Pune",
        required_by_date=date.today() + timedelta(days=20),
        status=status_val,
    )
    db.add(req)
    db.flush()
    return req


def _create_order_and_pending_approval(
    db: Session,
    farmer: User,
    buyer: User,
    req: BuyerRequirement,
    *,
    order_status: str = ORDER_STATUS_CONFIRMED,
) -> tuple[Order, RequirementFulfillmentApproval]:
    order = Order(
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        buyer_id=buyer.id,
        farmer_id=farmer.id,
        total_amount=Decimal("600.00"),
        status=order_status,
        delivery_destination_address="Pune Yard",
    )
    db.add(order)
    db.flush()
    item = OrderItem(
        order_id=order.id,
        buyer_requirement_id=req.id,
        product_name="Onion",
        quantity=Decimal("20.000"),
        unit="kg",
        unit_price=Decimal("30.00"),
        subtotal=Decimal("600.00"),
    )
    db.add(item)
    db.flush()
    approval = RequirementFulfillmentApproval(
        requirement_id=req.id,
        order_id=order.id,
        order_item_id=item.id,
        proposed_quantity=Decimal("20.000"),
        status=APPROVAL_STATUS_PENDING,
    )
    db.add(approval)
    db.commit()
    return order, approval


# ===========================================================================
# 1. FulfillmentApprovalService Edge Cases
# ===========================================================================


class TestFulfillmentApprovalServiceEdges:
    """Cover role guards, anti-enumeration 404s, status/qty checks, and transient DB retries."""

    def test_buyer_guards_and_anti_enumeration_404s(self, db_session: Session) -> None:
        farmer = _create_user(db_session, role="farmer")
        buyer = _create_user(db_session, role="buyer")
        other_buyer = _create_user(db_session, role="buyer")
        suspended_buyer = _create_user(db_session, role="buyer", account_status="suspended")
        unverified_buyer = _create_user(
            db_session, role="buyer", verification_status="unverified"
        )
        req = _create_requirement(db_session, buyer)
        _, approval = _create_order_and_pending_approval(db_session, farmer, buyer, req)

        service = FulfillmentApprovalService(db_session)

        for actor in (farmer, suspended_buyer, unverified_buyer):
            with pytest.raises(HTTPException) as exc:
                service.get_approval(actor, approval.id)
            assert exc.value.status_code == 403

        # Missing & other buyer both return 404 anti-enumeration
        for tid in (uuid.uuid4(), approval.id):
            actor = buyer if tid != approval.id else other_buyer
            with pytest.raises(HTTPException) as exc_nf:
                service.get_approval(actor, tid)
            assert exc_nf.value.status_code == 404

        with pytest.raises(HTTPException) as exc_rej_nf:
            service.reject_fulfillment(
                other_buyer, approval.id, RejectFulfillmentRequest(reason="Not yours")
            )
        assert exc_rej_nf.value.status_code == 404

    def test_approve_closed_requirement_and_zero_qty_and_retry_exhaustion(
        self, db_session: Session
    ) -> None:
        farmer = _create_user(db_session, role="farmer")
        buyer = _create_user(db_session, role="buyer")
        req_closed = _create_requirement(db_session, buyer, status_val=REQUIREMENT_STATUS_CLOSED)
        _, approval = _create_order_and_pending_approval(db_session, farmer, buyer, req_closed)

        service = FulfillmentApprovalService(db_session)

        with pytest.raises(HTTPException) as exc_closed:
            service.approve_fulfillment(
                buyer, approval.id, ApproveFulfillmentRequest(approved_quantity=Decimal("10.000"))
            )
        assert exc_closed.value.status_code == 409

        # Direct call bypassing schema gt=0 to verify service-layer <=0 defensive guard
        req_active = _create_requirement(db_session, buyer, status_val=REQUIREMENT_STATUS_ACTIVE)
        _, active_approval = _create_order_and_pending_approval(
            db_session, farmer, buyer, req_active
        )
        with pytest.raises(HTTPException) as exc_zero:
            service.approve_fulfillment(
                buyer,
                active_approval.id,
                SimpleNamespace(approved_quantity=Decimal("0.000"), close_requirement=False),
            )
        assert exc_zero.value.status_code == 422

        # Transient PostgreSQL SQLSTATE 40P01 retries cleanly then raises 503 when exhausted
        transient_orig = SimpleNamespace(pgcode="40P01")
        transient_err = DBAPIError("deadlock", {}, transient_orig)
        with (
            patch.object(service.repository, "get_approval_by_id", side_effect=transient_err),
            patch("app.requirements.approval_service.time.sleep"),
        ):
            with pytest.raises(HTTPException) as exc_503:
                service.approve_fulfillment(
                    buyer,
                    active_approval.id,
                    ApproveFulfillmentRequest(approved_quantity=Decimal("5.000")),
                )
            assert exc_503.value.status_code == 503

        # Reject transient error + non-transient DB error -> 503
        with patch.object(service.repository, "get_approval_by_id", side_effect=RuntimeError("boom")):
            with pytest.raises(HTTPException) as exc_rej_503:
                service.reject_fulfillment(
                    buyer, active_approval.id, RejectFulfillmentRequest(reason="Decline")
                )
            assert exc_rej_503.value.status_code == 503


# ===========================================================================
# 2. ChatService Context & Standing Edge Cases
# ===========================================================================


class TestChatServiceContextEdgeCases:
    """Cover inactive/unverified guards and offer/listing/requirement context edge cases."""

    def test_conversation_context_validation_and_role_guards(self, db_session: Session) -> None:
        farmer1 = _create_user(db_session, role="farmer")
        farmer2 = _create_user(db_session, role="farmer")
        buyer1 = _create_user(db_session, role="buyer")
        buyer2 = _create_user(db_session, role="buyer")
        suspended = _create_user(db_session, role="buyer", account_status="suspended")
        unverified = _create_user(db_session, role="buyer", verification_status="unverified")
        listing_active = _create_listing(db_session, farmer1, status_val=STATUS_ACTIVE)
        listing_draft = _create_listing(db_session, farmer1, status_val=STATUS_DRAFT)
        req_active = _create_requirement(db_session, buyer1, status_val=REQUIREMENT_STATUS_ACTIVE)
        req_closed = _create_requirement(db_session, buyer1, status_val=REQUIREMENT_STATUS_CLOSED)

        # Create pending offer (farmer1 -> buyer1)
        conv = Conversation(farmer_id=farmer1.id, buyer_id=buyer1.id)
        db_session.add(conv)
        db_session.flush()
        offer = Offer(
            offer_number=f"OFF-{uuid.uuid4().hex[:8].upper()}",
            conversation_id=conv.id,
            sender_id=farmer1.id,
            recipient_id=buyer1.id,
            total_amount=Decimal("300.00"),
            status=OFFER_STATUS_PENDING,
            expires_at=datetime.now(timezone.utc) + timedelta(days=5),
        )
        db_session.add(offer)
        db_session.commit()

        chat = ChatService(db_session)

        for bad_actor in (suspended, unverified):
            with pytest.raises(HTTPException) as exc:
                chat.create_or_get_conversation(bad_actor, target_user_id=farmer1.id)
            assert exc.value.status_code == 403

        # Offer context: missing, non-participant, and valid creation
        with pytest.raises(HTTPException) as exc_off_404:
            chat.create_or_get_conversation(buyer1, offer_id=uuid.uuid4())
        assert exc_off_404.value.status_code == 404

        with pytest.raises(HTTPException) as exc_off_outsider:
            chat.create_or_get_conversation(buyer2, offer_id=offer.id)
        assert exc_off_outsider.value.status_code == 404

        conv_off, created_off = chat.create_or_get_conversation(buyer1, offer_id=offer.id)
        assert created_off is False
        assert conv_off.id == conv.id
        assert conv_off.farmer_id == farmer1.id
        assert conv_off.buyer_id == buyer1.id

        # Listing context: draft blocked, other farmer blocked, missing target buyer blocked, valid farmer->buyer2
        with pytest.raises(HTTPException) as exc_ldraft:
            chat.create_or_get_conversation(buyer1, listing_id=listing_draft.id)
        assert exc_ldraft.value.status_code == 400

        with pytest.raises(HTTPException) as exc_other_f:
            chat.create_or_get_conversation(farmer2, listing_id=listing_active.id)
        assert exc_other_f.value.status_code == 403

        with pytest.raises(HTTPException) as exc_no_target_b:
            chat.create_or_get_conversation(farmer1, listing_id=listing_active.id)
        assert exc_no_target_b.value.status_code == 400

        conv_list, _ = chat.create_or_get_conversation(
            farmer1, listing_id=listing_active.id, target_user_id=buyer2.id
        )
        assert conv_list.buyer_id == buyer2.id

        # Requirement context: closed blocked, other buyer blocked, missing target farmer blocked, valid buyer->farmer2
        with pytest.raises(HTTPException) as exc_rclosed:
            chat.create_or_get_conversation(farmer1, requirement_id=req_closed.id)
        assert exc_rclosed.value.status_code == 400

        with pytest.raises(HTTPException) as exc_other_b:
            chat.create_or_get_conversation(buyer2, requirement_id=req_active.id)
        assert exc_other_b.value.status_code == 403

        with pytest.raises(HTTPException) as exc_no_target_f:
            chat.create_or_get_conversation(buyer1, requirement_id=req_active.id)
        assert exc_no_target_f.value.status_code == 400

        conv_req, _ = chat.create_or_get_conversation(
            buyer1, requirement_id=req_active.id, target_user_id=farmer2.id
        )
        assert conv_req.farmer_id == farmer2.id


# ===========================================================================
# 3. ReviewService & TransporterService & AdminCatalogRepository Edge Cases
# ===========================================================================


class TestReviewTransporterAndAdminRepositoryEdges:
    """Cover standing guards, pagination clamping, 404s, and admin query filters."""

    def test_review_service_edge_guards_and_queries(self, db_session: Session) -> None:
        farmer = _create_user(db_session, role="farmer")
        buyer = _create_user(db_session, role="buyer")
        outsider = _create_user(db_session, role="buyer")
        admin = _create_user(db_session, role="admin")
        suspended = _create_user(db_session, role="buyer", account_status="suspended")
        unverified = _create_user(db_session, role="buyer", verification_status="unverified")

        order = Order(
            order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
            buyer_id=buyer.id,
            farmer_id=farmer.id,
            total_amount=Decimal("500.00"),
            status=ORDER_STATUS_COMPLETED,
            delivery_destination_address="Pune",
        )
        db_session.add(order)
        db_session.commit()

        rev_srv = ReviewService(db_session)
        payload = ReviewCreate(order_id=order.id, overall_rating=5, comment="Great quality")

        for actor in (suspended, unverified, admin):
            with pytest.raises(HTTPException) as exc:
                rev_srv.submit_review(actor, payload)
            assert exc.value.status_code == 403

        with pytest.raises(HTTPException) as exc_miss:
            rev_srv.submit_review(
                buyer, ReviewCreate(order_id=uuid.uuid4(), overall_rating=4, comment="Missing")
            )
        assert exc_miss.value.status_code == 404

        created = rev_srv.submit_review(buyer, payload)
        assert rev_srv.get_review(created.id).id == created.id

        with pytest.raises(HTTPException) as exc_r404:
            rev_srv.get_review(uuid.uuid4())
        assert exc_r404.value.status_code == 404

        clamped = rev_srv.list_user_reviews(farmer.id, page=0, page_size=500)
        assert clamped.page == 1
        assert clamped.page_size == 100
        assert clamped.total == 1

        clamped_neg = rev_srv.list_user_reviews(farmer.id, page=-1, page_size=0)
        assert clamped_neg.page_size == 20

        with pytest.raises(HTTPException) as exc_ord_miss:
            rev_srv.get_order_reviews(uuid.uuid4(), buyer)
        assert exc_ord_miss.value.status_code == 404

        with pytest.raises(HTTPException) as exc_ord_out:
            rev_srv.get_order_reviews(order.id, outsider)
        assert exc_ord_out.value.status_code == 404

        assert len(rev_srv.get_order_reviews(order.id, admin)) == 1

        with pytest.raises(HTTPException) as exc_rep_404:
            rev_srv.get_user_reputation(uuid.uuid4())
        assert exc_rep_404.value.status_code == 404

    def test_transporter_service_area_ownership_and_missing_profile_guards(
        self, db_session: Session
    ) -> None:
        farmer = _create_user(db_session, role="farmer")
        t1 = _create_user(db_session, role="transporter")
        t2 = _create_user(db_session, role="transporter")
        # User with transporter role but deleted/missing profile row
        orphan_t = User(
            email="orphan_t@b2e2.test",
            phone_number="+919500099999",
            password_hash="argon2id$test",
            role="transporter",
            account_status="active",
            verification_status="verified",
        )
        db_session.add(orphan_t)
        db_session.commit()

        srv = TransporterService(TransporterRepository(db_session))

        with pytest.raises(HTTPException) as exc_role:
            srv.get_my_profile(farmer)
        assert exc_role.value.status_code == 403

        with pytest.raises(HTTPException) as exc_prof:
            srv.get_my_profile(orphan_t)
        assert exc_prof.value.status_code == 404

        area_both = srv.add_service_area(
            t1,
            ServiceAreaCreate(state="Maharashtra", district="Nashik", coverage_type="both"),
        )
        srv.add_service_area(
            t1,
            ServiceAreaCreate(
                state="Maharashtra", district="Nashik", coverage_type="pickup_only"
            ),
        )

        # Updating area to existing coverage_type in same district raises 409
        with pytest.raises(HTTPException) as exc_dup:
            srv.update_service_area(
                t1, area_both.id, ServiceAreaUpdate(coverage_type="pickup_only")
            )
        assert exc_dup.value.status_code == 409

        # Non-owner update/delete -> 403, nonexistent -> 404
        with pytest.raises(HTTPException) as exc_other_u:
            srv.update_service_area(t2, area_both.id, ServiceAreaUpdate(is_active=False))
        assert exc_other_u.value.status_code == 403

        with pytest.raises(HTTPException) as exc_miss_u:
            srv.update_service_area(t1, uuid.uuid4(), ServiceAreaUpdate(is_active=False))
        assert exc_miss_u.value.status_code == 404

        with pytest.raises(HTTPException) as exc_other_d:
            srv.delete_service_area(t2, area_both.id)
        assert exc_other_d.value.status_code == 403

        with pytest.raises(HTTPException) as exc_miss_d:
            srv.delete_service_area(t1, uuid.uuid4())
        assert exc_miss_d.value.status_code == 404

    def test_admin_catalog_repository_filters_and_sorting(self, db_session: Session) -> None:
        farmer = _create_user(db_session, role="farmer")
        buyer = _create_user(db_session, role="buyer")
        listing = _create_listing(db_session, farmer, status_val=STATUS_ACTIVE)
        req = _create_requirement(db_session, buyer, status_val=REQUIREMENT_STATUS_ACTIVE)
        db_session.commit()

        admin_repo = AdminCatalogRepository(db_session)
        for sort_col in ("product_name", "price", "status"):
            rows = admin_repo.list_listings(
                search="Onion",
                status=STATUS_ACTIVE,
                category_id=listing.category_id,
                farmer_id=farmer.id,
                is_deleted=False,
                has_reports=False,
                sort_by=sort_col,
                sort_order="asc",
            )
            assert len(rows) == 1
            assert rows[0][0].id == listing.id

        # Empty result early return & count query
        assert admin_repo.list_listings(search="NonexistentCropXYZ") == []
        assert admin_repo.count_listings(search="Onion", has_reports=False) == 1

        for sort_col in ("product_name", "required_by_date", "status"):
            req_rows = admin_repo.list_requirements(
                search="Onion",
                status=REQUIREMENT_STATUS_ACTIVE,
                buyer_id=buyer.id,
                is_deleted=False,
                has_reports=False,
                sort_by=sort_col,
                sort_order="asc",
            )
            assert len(req_rows) == 1
            assert req_rows[0][0].id == req.id


# ===========================================================================
# 4. Notification Workflow & Transaction Non-Corruption Tests
# ===========================================================================


class TestNotificationWorkflowAndRollbackSafety:
    """Verify full notification workflow, recipient accuracy, and rollback safety."""

    def test_notification_listing_bounds_ownership_and_bulk_read(
        self, db_session: Session
    ) -> None:
        u1 = _create_user(db_session, role="buyer")
        u2 = _create_user(db_session, role="farmer")
        db_session.commit()

        ns = NotificationService(db_session)
        n1 = ns.create_notification(u1.id, "ev1", "First", "Body 1")
        n2 = ns.create_notification(u1.id, "ev2", "Second", "Body 2")

        res = ns.list_user_notifications(u1.id, page=0, page_size=500)
        assert res.page == 1
        assert res.page_size == 100
        assert res.unread_count == 2

        res_small = ns.list_user_notifications(u1.id, page=1, page_size=0)
        assert res_small.page_size == 20

        assert ns.get_notification(n1.id, u1.id).id == n1.id

        with pytest.raises(HTTPException) as exc_403:
            ns.get_notification(n1.id, u2.id)
        assert exc_403.value.status_code == 403

        with pytest.raises(HTTPException) as exc_404:
            ns.get_notification(uuid.uuid4(), u1.id)
        assert exc_404.value.status_code == 404

        marked = ns.mark_all_as_read(u1.id)
        assert marked == 2
        assert ns.get_unread_count(u1.id) == 0
        db_session.refresh(n2)
        assert n2.is_read is True

        # Mocked non-Session branch commits and dispatches post-commit email cleanly
        mock_db = MagicMock()
        mock_db.query.return_value.filter.return_value.first.return_value = u1
        mock_repo = MagicMock()
        mock_repo.create.return_value = n1
        mock_ns = NotificationService(mock_db, repository=mock_repo)
        with patch.object(NotificationService, "_dispatch_email_queue") as mock_disp:
            mock_ns.create_notification(u1.id, "ev_mock", "Title", "Body", commit=True)
            mock_db.commit.assert_called_once()
            mock_disp.assert_called_once()

    def test_offer_and_direct_order_create_expected_notifications(
        self, db_session: Session
    ) -> None:
        farmer = _create_user(db_session, role="farmer")
        buyer = _create_user(db_session, role="buyer")
        listing = _create_listing(db_session, farmer, status_val=STATUS_ACTIVE)
        db_session.commit()

        # OfferService notifies recipient (farmer)
        offer_srv = OfferService(db_session)
        offer = offer_srv.create_offer(
            buyer,
            OfferCreate(
                recipient_id=farmer.id,
                items=[
                    OfferItemCreate(
                        listing_id=listing.id,
                        product_name="Onion",
                        quantity=Decimal("10.000"),
                        unit="kg",
                        unit_price=Decimal("30.00"),
                    )
                ],
            ),
        )
        notifs_farmer = (
            db_session.query(Notification)
            .filter(Notification.user_id == farmer.id, Notification.reference_id == offer.id)
            .all()
        )
        assert len(notifs_farmer) == 1

        # Direct order creation notifies farmer
        order_srv = OrderService(db_session)
        order = order_srv.create_direct_order(
            buyer,
            OrderCreateRequest(
                listing_id=listing.id,
                quantity=Decimal("5.000"),
                delivery_destination_address="Pune Yard",
            ),
        )
        order_notifs = (
            db_session.query(Notification)
            .filter(Notification.user_id == farmer.id, Notification.reference_id == order.id)
            .all()
        )
        assert len(order_notifs) == 1

    def test_shared_transaction_notification_failure_rolls_back_without_partial_state(
        self, db_session: Session
    ) -> None:
        admin = _create_user(db_session, role="admin")
        reporter = _create_user(db_session, role="buyer")
        reported = _create_user(db_session, role="farmer")
        report = UserReport(
            reporter_id=reporter.id,
            reported_user_id=reported.id,
            category=REPORT_CATEGORY_FRAUD,
            description="Suspected weight discrepancy",
            status=REPORT_STATUS_OPEN,
        )
        db_session.add(report)
        db_session.commit()

        report_srv = ReportService(db_session)
        with patch.object(
            report_srv.notification_service,
            "create_notification",
            side_effect=RuntimeError("Simulated notification failure"),
        ):
            with pytest.raises(RuntimeError):
                report_srv.admin_moderate_report(
                    report.id,
                    admin,
                    ReportModerateRequest(
                        status="under_review",
                        admin_notes="Investigating report details carefully",
                    ),
                )
            db_session.rollback()

        db_session.expire_all()
        reloaded = db_session.get(UserReport, report.id)
        assert reloaded is not None
        assert reloaded.status == REPORT_STATUS_OPEN
        assert db_session.query(Notification).count() == 0
