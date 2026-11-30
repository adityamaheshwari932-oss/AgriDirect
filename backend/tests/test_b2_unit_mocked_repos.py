"""Unit tests with mocked repositories covering Phase B2 service fixes."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid

from fastapi import HTTPException
import pytest

from app.models.order import (
    ORDER_STATUS_CONFIRMED,
    InventoryAdjustment,
    OrderItem,
)
from app.models.report import REPORT_STATUS_ACTION_TAKEN, REPORT_STATUS_DISMISSED
from app.orders.schemas import OrderCancelRequest, OrderCreateRequest
from app.orders.service import OrderService
from app.reports.schemas import ReportModerateRequest
from app.reports.service import ReportService
from app.requirements.service import RequirementService
from app.transporters.schemas import (
    OrderTransportCoordinationRequest,
    TransportConnectionRequestCreate,
)
from app.transporters.service import TransporterService
from app.verification.service import VerificationService


def _make_user(
    role: str,
    *,
    account_status: str = "active",
    verification_status: str = "verified",
) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        role=role,
        account_status=account_status,
        verification_status=verification_status,
        email=f"{role}@example.com",
    )


def test_requirement_detail_uses_no_row_lock() -> None:
    """Verify DB-002: read-only requirement detail never acquires FOR UPDATE lock."""
    db_mock = MagicMock()
    service = RequirementService(db_mock)
    repo_mock = MagicMock()
    req_id = uuid.uuid4()
    owner = _make_user("buyer")
    repo_mock.get_requirement_by_id.return_value = SimpleNamespace(
        id=req_id,
        buyer_id=owner.id,
        buyer=owner,
        status="active",
        remaining_quantity=Decimal("100.00"),
        required_by_date=date.today() + timedelta(days=5),
        is_deleted=False,
    )
    service.repository = repo_mock
    service._to_detail_response = MagicMock(return_value=SimpleNamespace(id=req_id))

    result = service.get_requirement_detail(req_id, current_user=owner)

    assert result.id == req_id
    repo_mock.get_requirement_by_id.assert_called_once_with(
        req_id, include_deleted=True, for_update=False
    )


def test_transporter_service_enforces_active_verified_lookup_and_blocks_admin() -> None:
    """Verify SEC-004 & FUNC-008 via mocked TransporterRepository."""
    repo_mock = MagicMock()
    repo_mock.get_profile_by_id.return_value = None
    service = TransporterService(repo_mock)

    profile_id = uuid.uuid4()
    with pytest.raises(HTTPException) as exc:
        service.get_transporter_by_id(profile_id)
    assert exc.value.status_code == 404
    repo_mock.get_profile_by_id.assert_called_once_with(
        profile_id, active_verified_only=True
    )

    admin_user = _make_user("admin")
    payload = TransportConnectionRequestCreate(transporter_user_id=uuid.uuid4())
    with pytest.raises(HTTPException) as admin_exc:
        service.create_connection_request(admin_user, payload)
    assert admin_exc.value.status_code == 403

    order_id = uuid.uuid4()
    buyer = _make_user("buyer")
    repo_mock.lock_order.return_value = SimpleNamespace(
        id=order_id,
        buyer_id=buyer.id,
        farmer_id=uuid.uuid4(),
        transporter_id=uuid.uuid4(),
        order_number="ORD-1001",
        status="confirmed",
    )
    coord_payload = OrderTransportCoordinationRequest(transport_status="in_transit")
    with pytest.raises(HTTPException) as coord_exc:
        service.coordinate_order_transport(buyer, order_id, coord_payload)
    assert coord_exc.value.status_code == 403


def test_verification_service_enforces_document_caps_and_delete_cleanup() -> None:
    """Verify SEC-006 document caps run before storage write and delete removes file."""
    db_mock = MagicMock()
    repo_mock = MagicMock()
    storage_mock = MagicMock()
    notif_mock = MagicMock()
    service = VerificationService(
        db_mock,
        repository=repo_mock,
        storage=storage_mock,
        notification_service=notif_mock,
    )

    farmer = _make_user("farmer", verification_status="pending")
    submission = SimpleNamespace(id=uuid.uuid4(), user_id=farmer.id, status="pending")
    repo_mock.get_active_pending_submission.return_value = submission
    repo_mock.count_documents_for_submission.return_value = 10
    repo_mock.count_documents_for_user.return_value = 10

    fake_upload = MagicMock()
    with pytest.raises(HTTPException) as cap_exc:
        service.upload_document(farmer, fake_upload, "aadhaar")
    assert cap_exc.value.status_code == 422
    storage_mock.save_file.assert_not_called()

    doc_id = uuid.uuid4()
    doc = SimpleNamespace(
        id=doc_id,
        submission_id=submission.id,
        submission=submission,
        file_uri="verifications/test.pdf",
    )
    repo_mock.get_document_by_id.return_value = doc

    service.delete_my_document(farmer, doc_id)
    repo_mock.delete_document.assert_called_once_with(doc)
    storage_mock.delete_file.assert_called_once_with("verifications/test.pdf")
    db_mock.commit.assert_called_once()


def test_report_service_locks_and_blocks_terminal_retransitions() -> None:
    """Verify FUNC-009 locks report row and rejects changes after terminal state."""
    db_mock = MagicMock()
    repo_mock = MagicMock()
    notif_mock = MagicMock()
    service = ReportService(
        db_mock,
        repository=repo_mock,
        notification_service=notif_mock,
    )

    admin = _make_user("admin")
    report_id = uuid.uuid4()
    repo_mock.get_by_id.return_value = SimpleNamespace(
        id=report_id,
        status=REPORT_STATUS_ACTION_TAKEN,
        reporter_id=uuid.uuid4(),
    )

    with pytest.raises(HTTPException) as exc:
        service.admin_moderate_report(
            report_id,
            admin,
            ReportModerateRequest(
                status=REPORT_STATUS_DISMISSED,
                admin_notes="Confirming terminal lock enforcement",
            ),
        )
    assert exc.value.status_code == 409
    repo_mock.get_by_id.assert_called_once_with(report_id, for_update=True)


def test_order_service_idempotency_conflict_and_cancel_restitution_clamp() -> None:
    """Verify SEC-010 idempotency payload mismatch and FUNC-006 clamped stock restore."""
    db_mock = MagicMock()
    service = OrderService(db_mock)
    repo_mock = MagicMock()
    service.repo = repo_mock

    buyer = _make_user("buyer")
    listing_id = uuid.uuid4()
    existing_order = SimpleNamespace(
        id=uuid.uuid4(),
        buyer_id=buyer.id,
        idempotency_key="idem-unit-1",
        delivery_destination_address="Warehouse A",
        delivery_arranged_date=date(2026, 12, 10),
        delivery_notes=None,
        items=[SimpleNamespace(listing_id=listing_id, quantity=Decimal("10.00"))],
    )
    repo_mock.get_by_idempotency_key.return_value = existing_order

    mismatch_payload = OrderCreateRequest(
        listing_id=listing_id,
        quantity=Decimal("20.00"),
        delivery_destination_address="Warehouse A",
        delivery_arranged_date=date(2026, 12, 10),
        idempotency_key="idem-unit-1",
    )
    with pytest.raises(HTTPException) as idem_exc:
        service.create_direct_order(buyer, mismatch_payload)
    assert idem_exc.value.status_code == 409
    repo_mock.get_by_idempotency_key.assert_called_once_with(
        "idem-unit-1", buyer_id=buyer.id
    )

    # Cancel restitution cannot exceed initial_quantity - available_quantity
    order_id = uuid.uuid4()
    order_obj = SimpleNamespace(
        id=order_id,
        order_number="ORD-UNIT-9",
        buyer_id=buyer.id,
        farmer_id=uuid.uuid4(),
        status=ORDER_STATUS_CONFIRMED,
        delivery_status="not_arranged",
        cancellation_reason=None,
        cancelled_at=None,
        items=[
            OrderItem(
                id=uuid.uuid4(),
                order_id=order_id,
                listing_id=listing_id,
                product_name="Wheat",
                quantity=Decimal("50.00"),
                unit="kg",
                unit_price=Decimal("30.00"),
                subtotal=Decimal("1500.00"),
                status="confirmed",
            )
        ],
    )
    listing_obj = SimpleNamespace(
        id=listing_id,
        farmer_id=order_obj.farmer_id,
        title="Sharbati Wheat",
        status="partially_fulfilled",
        initial_quantity=Decimal("100.00"),
        available_quantity=Decimal("80.00"),
        is_deleted=False,
        expires_at=datetime.now(timezone.utc) + timedelta(days=5),
    )
    repo_mock.lock_order.return_value = order_obj
    repo_mock.lock_listings.return_value = {listing_id: listing_obj}
    repo_mock.lock_requirements.return_value = {}
    repo_mock.get_order_inventory_net_impact.return_value = Decimal("-50.000")
    repo_mock.get_effective_quantity_amendments.return_value = []
    repo_mock.list_pending_approvals_for_order = MagicMock(return_value=[])
    service.get_order_detail = MagicMock(return_value=SimpleNamespace(id=order_id))

    service.cancel_order(
        buyer,
        order_id,
        OrderCancelRequest(reason="Schedule changed by buyer"),
    )
    assert listing_obj.available_quantity == Decimal("100.00")
    assert listing_obj.status == "active"
    added_adjustments = [
        call.args[0]
        for call in db_mock.add.call_args_list
        if isinstance(call.args[0], InventoryAdjustment)
    ]
    assert len(added_adjustments) == 1
    assert added_adjustments[0].quantity_delta == Decimal("20.00")
