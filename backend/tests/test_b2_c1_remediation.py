"""Targeted regression tests for Phase B2-C1: SEC-005, SEC-006, SEC-009, FUNC-007."""

from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io
import json
from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid

from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.chat.service import ChatService
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
from app.dependencies import create_access_token
from app.listings.service import ListingService
from app.main import app
from app.models.chat import Conversation
from app.models.listing import (
    STATUS_ACTIVE,
    STATUS_CLOSED,
    STATUS_DRAFT,
    ProduceCategory,
    ProduceListing,
)
from app.models.order import (
    AMENDMENT_STATUS_PROPOSED,
    AMENDMENT_TYPE_QUANTITY,
    ORDER_STATUS_CONFIRMED,
    InventoryAdjustment,
    Order,
    OrderAmendment,
    OrderItem,
)
from app.models.payment import PAYMENT_COMPLAINT_STATUS_RESOLVED, PaymentComplaint
from app.models.user import BuyerProfile, FarmerProfile, User
from app.orders.schemas import OrderCancelRequest
from app.orders.service import OrderService
from app.payments.schemas import PaymentRecordCreate
from app.payments.service import PaymentService
from app.verification import storage as verification_storage
from app.verification.service import VerificationService
from app.verification.storage import DocumentStorageService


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


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by the isolated SQLite session."""

    def _override_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _headers(user: User) -> dict[str, str]:
    token = create_access_token(data={"sub": str(user.id), "role": user.role})
    return {"Authorization": f"Bearer {token}"}


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (2, 2), color=(0, 128, 0)).save(buf, format="PNG")
    return buf.getvalue()


def _upload_file(filename: str, data: bytes, content_type: str) -> UploadFile:
    return UploadFile(
        filename=filename,
        file=io.BytesIO(data),
        headers={"content-type": content_type},
    )


def _seed_user(
    db: Session,
    *,
    role: str,
    verification_status: str = "verified",
) -> User:
    u = User(
        email=f"{role}_{uuid.uuid4().hex[:8]}@b2c1.test",
        phone_number=f"+9194{uuid.uuid4().int % 100000000:08d}",
        password_hash="argon2id$stub",
        role=role,
        account_status="active",
        verification_status=verification_status,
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
    db.flush()
    return u


def _seed_listing_and_order(
    db: Session,
    *,
    farmer: User,
    buyer: User,
    initial_qty: Decimal = Decimal("100.000"),
    avail_qty: Decimal = Decimal("40.000"),
    order_qty: Decimal = Decimal("60.000"),
    listing_status: str = STATUS_ACTIVE,
    is_deleted: bool = False,
    expires_at: datetime | None = None,
) -> tuple[ProduceListing, Order, OrderItem]:
    cat = ProduceCategory(
        name=f"Cat-{uuid.uuid4().hex[:6]}",
        slug=f"cat-{uuid.uuid4().hex[:6]}",
    )
    db.add(cat)
    db.flush()
    listing = ProduceListing(
        farmer_id=farmer.id,
        category_id=cat.id,
        product_name="Wheat",
        title="Wheat Lot",
        initial_quantity=initial_qty,
        available_quantity=avail_qty,
        unit="kg",
        price_per_unit=Decimal("30.00"),
        location_state="Madhya Pradesh",
        location_city="Sehore",
        available_from=date.today(),
        expires_at=expires_at or (datetime.now(timezone.utc) + timedelta(days=10)),
        status=listing_status,
        is_deleted=is_deleted,
    )
    db.add(listing)
    db.flush()

    order = Order(
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        farmer_id=farmer.id,
        buyer_id=buyer.id,
        total_amount=order_qty * Decimal("30.00"),
        status=ORDER_STATUS_CONFIRMED,
        transport_status="none",
    )
    db.add(order)
    db.flush()

    item = OrderItem(
        order_id=order.id,
        listing_id=listing.id,
        product_name="Wheat",
        quantity=order_qty,
        unit="kg",
        unit_price=Decimal("30.00"),
        subtotal=order_qty * Decimal("30.00"),
        status="confirmed",
    )
    db.add(item)
    db.flush()
    return listing, order, item


def test_sec005_kyc_image_pillow_validation_path_safety_and_no_global_mutation(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify KYC storage decodes images, enforces pixel bounds without global mutation, and blocks traversal."""
    prev_global_pixels = Image.MAX_IMAGE_PIXELS
    storage = DocumentStorageService(upload_dir=str(tmp_path / "kyc"))

    # Corrupted PNG header (fails Pillow decode cleanly and cleans up disk)
    corrupt_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    with pytest.raises(HTTPException) as exc_corrupt:
        storage.save_upload(_upload_file("bad.png", corrupt_png, "image/png"))
    assert exc_corrupt.value.status_code == 422
    assert list((tmp_path / "kyc").iterdir()) == []

    # Format mismatch: valid PNG bytes labeled as .jpg with image/jpeg
    with pytest.raises(HTTPException) as exc_mismatch:
        storage.save_upload(_upload_file("fake.jpg", _png_bytes(), "image/jpeg"))
    assert exc_mismatch.value.status_code == 422

    # Pixel / dimension limit triggers cleanly using local constants without mutating Image.MAX_IMAGE_PIXELS
    monkeypatch.setattr(verification_storage, "MAX_IMAGE_PIXELS", 2)
    with pytest.raises(HTTPException) as exc_pixels:
        storage.save_upload(_upload_file("ok.png", _png_bytes(), "image/png"))
    assert exc_pixels.value.status_code == 422
    assert Image.MAX_IMAGE_PIXELS == prev_global_pixels

    # Path traversal containment rejects '..' paths via is_relative_to
    with pytest.raises(HTTPException) as exc_trav:
        storage.get_file_path("verification/../../secrets.txt")
    assert exc_trav.value.status_code == 400


def test_sec006_chat_and_payment_limits_enforced_before_disk_write(
    db_session: Session, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify SEC-006 attachment limits on chat messages/conversations/users and payment proofs/complaints."""
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "max_chat_attachments_per_message", 1)
    monkeypatch.setattr(settings, "max_chat_attachments_per_conversation", 2)
    monkeypatch.setattr(settings, "max_chat_attachments_per_user", 2)
    monkeypatch.setattr(settings, "max_payment_proofs_per_order", 1)
    monkeypatch.setattr(settings, "max_payment_complaints_per_payment", 2)

    farmer = _seed_user(db_session, role="farmer")
    buyer = _seed_user(db_session, role="buyer")
    _, order, _ = _seed_listing_and_order(db_session, farmer=farmer, buyer=buyer)
    conv = Conversation(farmer_id=farmer.id, buyer_id=buyer.id)
    db_session.add(conv)
    db_session.commit()

    chat_svc = ChatService(db_session)
    msg1, _ = chat_svc.send_message_with_attachment(
        conv.id,
        buyer,
        "First file",
        _upload_file("f1.png", _png_bytes(), "image/png"),
    )

    # Exceeds max_chat_attachments_per_message (1)
    with pytest.raises(HTTPException) as msg_cap:
        chat_svc.upload_attachment_for_message(
            conv.id, msg1.id, buyer, _upload_file("f2.png", _png_bytes(), "image/png")
        )
    assert msg_cap.value.status_code == 422

    # Second message with attachment succeeds (conv count reaches 2)
    chat_svc.send_message_with_attachment(
        conv.id,
        buyer,
        "Second file",
        _upload_file("f3.png", _png_bytes(), "image/png"),
    )

    # Third attachment hits max_chat_attachments_per_conversation / per_user (2)
    with pytest.raises(HTTPException) as conv_cap:
        chat_svc.send_message_with_attachment(
            conv.id,
            buyer,
            "Third file",
            _upload_file("f4.png", _png_bytes(), "image/png"),
        )
    assert conv_cap.value.status_code == 422

    # Payment proof cap (1 proof permitted per order)
    pay_svc = PaymentService(db_session)
    pay1 = pay_svc.record_payment(
        order.id,
        buyer,
        PaymentRecordCreate(
            amount=Decimal("100.00"),
            payment_method="upi",
            payment_date=date.today(),
            reference_number="REF-1",
        ),
        proof_file=_upload_file("p1.png", _png_bytes(), "image/png"),
    )
    with pytest.raises(HTTPException) as proof_cap:
        pay_svc.record_payment(
            order.id,
            buyer,
            PaymentRecordCreate(
                amount=Decimal("100.00"),
                payment_method="upi",
                payment_date=date.today(),
                reference_number="REF-2",
            ),
            proof_file=_upload_file("p2.png", _png_bytes(), "image/png"),
        )
    assert proof_cap.value.status_code == 400

    # Payment complaint cap (2 total complaints permitted per payment record even if prior resolved)
    c1 = PaymentComplaint(
        payment_record_id=pay1.id,
        complainant_user_id=farmer.id,
        complaint_reason="First issue already resolved cleanly.",
        status=PAYMENT_COMPLAINT_STATUS_RESOLVED,
    )
    c2 = PaymentComplaint(
        payment_record_id=pay1.id,
        complainant_user_id=farmer.id,
        complaint_reason="Second issue already resolved cleanly.",
        status=PAYMENT_COMPLAINT_STATUS_RESOLVED,
    )
    db_session.add_all([c1, c2])
    db_session.commit()

    with pytest.raises(HTTPException) as complaint_cap:
        pay_svc.file_payment_complaint(
            pay1.id,
            farmer,
            "Third complaint attempting extra evidence upload",
            evidence_file=_upload_file("e1.png", _png_bytes(), "image/png"),
        )
    assert complaint_cap.value.status_code == 400


def test_sec006_upload_paths_acquire_parent_locks_in_unit_services() -> None:
    """Verify verification, listing, and order upload methods acquire FOR UPDATE parent locks."""
    farmer = SimpleNamespace(
        id=uuid.uuid4(),
        role="farmer",
        account_status="active",
        verification_status="pending",
    )

    # Verification upload acquires User -> VerificationSubmission locks
    v_repo = MagicMock()
    v_sub = SimpleNamespace(id=uuid.uuid4(), user_id=farmer.id, status="pending")
    v_repo.lock_user.return_value = farmer
    v_repo.get_pending_submission_by_user.return_value = v_sub
    v_repo.count_documents_for_user.return_value = 0
    v_repo.count_documents_for_submission.return_value = 10
    v_svc = VerificationService(
        MagicMock(),
        repository=v_repo,
        storage=MagicMock(),
        notification_service=MagicMock(),
    )
    with pytest.raises(HTTPException) as exc_v:
        v_svc.upload_document(
            farmer, _upload_file("doc.png", _png_bytes(), "image/png"), "government_id"
        )
    assert exc_v.value.status_code == 422
    v_repo.lock_user.assert_called_once_with(farmer.id)
    v_repo.get_pending_submission_by_user.assert_called_once_with(
        farmer.id, for_update=True
    )

    # Listing upload acquires FOR UPDATE listing lock
    verified_farmer = SimpleNamespace(
        id=farmer.id,
        role="farmer",
        account_status="active",
        verification_status="verified",
    )
    l_svc = ListingService(MagicMock())
    l_repo = MagicMock()
    listing_id = uuid.uuid4()
    l_repo.lock_listing.return_value = SimpleNamespace(
        id=listing_id, farmer_id=verified_farmer.id, is_deleted=False
    )
    l_repo.count_listing_images.return_value = 10
    l_svc.repository = l_repo
    with pytest.raises(HTTPException) as exc_l:
        l_svc.upload_listing_image(
            listing_id, verified_farmer, _upload_file("a.png", _png_bytes(), "image/png")
        )
    assert exc_l.value.status_code == 400
    l_repo.lock_listing.assert_called_once_with(listing_id, include_deleted=True)

    # Order image upload acquires FOR UPDATE order lock
    o_svc = OrderService(MagicMock())
    o_repo = MagicMock()
    order_id = uuid.uuid4()
    o_repo.get_by_id.return_value = SimpleNamespace(
        id=order_id, buyer_id=uuid.uuid4(), farmer_id=verified_farmer.id
    )
    o_repo.get_order_images.return_value = [object()] * 10
    o_svc.repo = o_repo
    with pytest.raises(HTTPException) as exc_o:
        o_svc.upload_order_images(
            verified_farmer, order_id, [_upload_file("o.png", _png_bytes(), "image/png")]
        )
    assert exc_o.value.status_code == 400
    o_repo.get_by_id.assert_called_once_with(order_id, for_update=True)


def test_sec009_send_message_enforces_order_counterparties_match_conversation(
    client: TestClient, db_session: Session
) -> None:
    """Verify send_message rejects an order_id between farmer and a different buyer."""
    farmer = _seed_user(db_session, role="farmer")
    buyer1 = _seed_user(db_session, role="buyer")
    buyer2 = _seed_user(db_session, role="buyer")

    _, order1, _ = _seed_listing_and_order(db_session, farmer=farmer, buyer=buyer1)
    _, foreign_order, _ = _seed_listing_and_order(db_session, farmer=farmer, buyer=buyer2)

    conv = Conversation(farmer_id=farmer.id, buyer_id=buyer1.id)
    db_session.add(conv)
    db_session.commit()

    bad_resp = client.post(
        f"/api/v1/conversations/{conv.id}/messages",
        headers=_headers(farmer),
        json={"content": "Wrong order reference", "order_id": str(foreign_order.id)},
    )
    assert bad_resp.status_code == 404

    ok_resp = client.post(
        f"/api/v1/conversations/{conv.id}/messages",
        headers=_headers(farmer),
        json={"content": "Valid order reference", "order_id": str(order1.id)},
    )
    assert ok_resp.status_code == 201
    assert ok_resp.json()["order_id"] == str(order1.id)


def test_func007_amendment_clamping_non_revival_and_cancel_draft_protection(
    db_session: Session,
) -> None:
    """Verify accept_amendment clamps stock & ignores deleted/expired/draft revival; cancel preserves draft."""
    farmer = _seed_user(db_session, role="farmer")
    buyer = _seed_user(db_session, role="buyer")

    # Case 1: accept_amendment clamps restitution when initial_quantity was lowered & keeps soft-deleted CLOSED
    listing1, order1, item1 = _seed_listing_and_order(
        db_session,
        farmer=farmer,
        buyer=buyer,
        initial_qty=Decimal("50.000"),
        avail_qty=Decimal("40.000"),
        order_qty=Decimal("40.000"),
        listing_status=STATUS_CLOSED,
        is_deleted=True,
    )
    am1 = OrderAmendment(
        order_id=order1.id,
        proposed_by_user_id=buyer.id,
        amendment_type=AMENDMENT_TYPE_QUANTITY,
        old_value="40.000",
        new_value=json.dumps({"order_item_id": str(item1.id), "quantity": "10.000"}),
        justification="Need smaller lot",
        buyer_confirmed=True,
        farmer_confirmed=False,
        status=AMENDMENT_STATUS_PROPOSED,
    )
    db_session.add(am1)
    db_session.commit()

    OrderService(db_session).accept_amendment(farmer, order1.id, am1.id)
    db_session.refresh(listing1)
    assert listing1.available_quantity == Decimal("50.000")
    assert listing1.status == STATUS_CLOSED

    # Case 2: accept_amendment on expired CLOSED listing does not revive it
    listing2, order2, item2 = _seed_listing_and_order(
        db_session,
        farmer=farmer,
        buyer=buyer,
        initial_qty=Decimal("100.000"),
        avail_qty=Decimal("0.000"),
        order_qty=Decimal("40.000"),
        listing_status=STATUS_CLOSED,
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    am2 = OrderAmendment(
        order_id=order2.id,
        proposed_by_user_id=buyer.id,
        amendment_type=AMENDMENT_TYPE_QUANTITY,
        old_value="40.000",
        new_value=json.dumps({"order_item_id": str(item2.id), "quantity": "20.000"}),
        justification="Reduce qty after expiry",
        buyer_confirmed=True,
        farmer_confirmed=False,
        status=AMENDMENT_STATUS_PROPOSED,
    )
    db_session.add(am2)
    db_session.commit()

    OrderService(db_session).accept_amendment(farmer, order2.id, am2.id)
    db_session.refresh(listing2)
    assert listing2.available_quantity == Decimal("20.000")
    assert listing2.status == STATUS_CLOSED

    # Case 3: cancel_order restores stock onto a DRAFT listing without flipping status to ACTIVE
    listing3, order3, _ = _seed_listing_and_order(
        db_session,
        farmer=farmer,
        buyer=buyer,
        initial_qty=Decimal("100.000"),
        avail_qty=Decimal("60.000"),
        order_qty=Decimal("40.000"),
        listing_status=STATUS_DRAFT,
    )
    db_session.add(
        InventoryAdjustment(
            listing_id=listing3.id,
            order_id=order3.id,
            change_type="order_fulfillment",
            quantity_delta=Decimal("-40.000"),
            recorded_by_user_id=buyer.id,
            notes="Initial order deduction",
        )
    )
    db_session.commit()

    OrderService(db_session).cancel_order(
        buyer, order3.id, OrderCancelRequest(reason="Buyer cancelled draft-parent order")
    )
    db_session.refresh(listing3)
    assert listing3.available_quantity == Decimal("100.000")
    assert listing3.status == STATUS_DRAFT
