"""Isolated PostgreSQL concurrency tests for Phase B2 constraints and locking.

Safety Guarantees:
- Operates ONLY on `agridirect_module3_test` via `tests.pg_test_utils`.
- NEVER accesses `agridirect_db`.
"""

from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io
import threading
import uuid

from fastapi import HTTPException, UploadFile
from PIL import Image
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.chat.service import ChatService
from app.core.config import get_settings
from app.listings.service import ListingService
from app.models.chat import ContactShareRequest, Conversation, MessageAttachment
from app.models.listing import ListingImage, ProduceCategory, ProduceListing, STATUS_ACTIVE
from app.models.order import Order, OrderImage
from app.models.payment import PaymentRecord
from app.models.user import BuyerProfile, FarmerProfile, TransporterProfile, User
from app.models.verification import VerificationDocument
from app.orders.schemas import OrderCreateRequest
from app.orders.service import OrderService
from app.payments.schemas import PaymentRecordCreate
from app.payments.service import PaymentService
from app.transporters.repository import TransporterRepository
from app.transporters.schemas import TransportConnectionRequestCreate
from app.transporters.service import TransporterService
from app.verification.service import VerificationService
from tests.pg_test_utils import (
    PG_TEST_DB_URL,
    assert_isolated_pg_database,
    cleanup_pg_test_tables,
    ensure_pg_test_schema_at_head,
)

_pg_engine = create_engine(PG_TEST_DB_URL, pool_size=12, max_overflow=4)
_SessionLocal = sessionmaker(bind=_pg_engine, expire_on_commit=False)


@pytest.fixture(scope="session", autouse=True)
def setup_pg_environment() -> Generator[None, None, None]:
    """Verify isolated PG DB identity, migrate head once, and clean between runs."""
    ensure_pg_test_schema_at_head()
    cleanup_pg_test_tables(_SessionLocal)
    yield
    cleanup_pg_test_tables(_SessionLocal)


@pytest.fixture(autouse=True)
def clean_after_test() -> Generator[None, None, None]:
    """Isolate every concurrency test by cleaning PG test tables."""
    yield
    cleanup_pg_test_tables(_SessionLocal)


@pytest.fixture
def pg_session() -> Generator[Session, None, None]:
    """Yield a verified session connected strictly to agridirect_module3_test."""
    session = _SessionLocal()
    assert_isolated_pg_database(session)
    try:
        yield session
    finally:
        session.close()


def _create_verified_farmer_and_listing(
    db: Session,
    *,
    stock: Decimal = Decimal("50.00"),
) -> tuple[User, ProduceListing]:
    farmer = User(
        email=f"pg_farmer_{uuid.uuid4().hex[:8]}@example.com",
        phone_number=f"+9198{uuid.uuid4().int % 100000000:08d}",
        password_hash="hash",
        role="farmer",
        account_status="active",
        verification_status="verified",
    )
    db.add(farmer)
    db.flush()
    db.add(
        FarmerProfile(
            user_id=farmer.id,
            full_name="PG Farmer",
            farm_name="PG Acres",
            farm_location_address="Plot 10",
            city="Sehore",
            state="Madhya Pradesh",
            postal_code="466001",
        )
    )
    cat = ProduceCategory(
        name=f"Grains-{uuid.uuid4().hex[:6]}",
        slug=f"grains-{uuid.uuid4().hex[:6]}",
    )
    db.add(cat)
    db.flush()
    listing = ProduceListing(
        farmer_id=farmer.id,
        category_id=cat.id,
        title="PG Concurrency Wheat",
        product_name="Wheat",
        description="Graded grain",
        initial_quantity=stock,
        available_quantity=stock,
        unit="kg",
        price_per_unit=Decimal("32.00"),
        location_state="Madhya Pradesh",
        location_city="Sehore",
        available_from=date.today(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=20),
        status=STATUS_ACTIVE,
    )
    db.add(listing)
    db.flush()
    return farmer, listing


def _create_verified_buyer(db: Session) -> User:
    buyer = User(
        email=f"pg_buyer_{uuid.uuid4().hex[:8]}@example.com",
        phone_number=f"+9197{uuid.uuid4().int % 100000000:08d}",
        password_hash="hash",
        role="buyer",
        account_status="active",
        verification_status="verified",
    )
    db.add(buyer)
    db.flush()
    db.add(
        BuyerProfile(
            user_id=buyer.id,
            contact_person_name="PG Buyer",
            business_name="PG Foods",
            business_type="wholesaler",
            delivery_receiving_address="APMC Pune",
            city="Pune",
            state="Maharashtra",
            postal_code="411001",
        )
    )
    db.flush()
    return buyer


def _create_verified_transporter(db: Session) -> User:
    transporter = User(
        email=f"pg_trans_{uuid.uuid4().hex[:8]}@example.com",
        phone_number=f"+9196{uuid.uuid4().int % 100000000:08d}",
        password_hash="hash",
        role="transporter",
        account_status="active",
        verification_status="verified",
    )
    db.add(transporter)
    db.flush()
    db.add(
        TransporterProfile(
            user_id=transporter.id,
            business_name="PG Fleet",
            contact_name="Ramesh",
            phone_number=transporter.phone_number,
            transport_type="covered_truck",
            vehicle_capacity_kg=10000,
            vehicle_registration_number=f"MH12{uuid.uuid4().hex[:6].upper()}",
            is_available=True,
            experience_years=6,
            operating_states="Maharashtra",
        )
    )
    db.flush()
    return transporter


def test_pg_concurrent_same_buyer_idempotency_and_cross_buyer_isolation(
    pg_session: Session,
) -> None:
    """Verify SEC-010 concurrent same-buyer replay & cross-buyer same-key creation."""
    _, listing = _create_verified_farmer_and_listing(pg_session, stock=Decimal("100.00"))
    buyer_a = _create_verified_buyer(pg_session)
    buyer_b = _create_verified_buyer(pg_session)
    pg_session.commit()

    shared_key = f"pg-idem-{uuid.uuid4()}"
    barrier = threading.Barrier(2)
    results: list[tuple[str, uuid.UUID | int]] = []
    lock = threading.Lock()

    def _run_order(buyer_id: uuid.UUID, qty: Decimal) -> None:
        with _SessionLocal() as thread_db:
            assert_isolated_pg_database(thread_db)
            user_row = thread_db.get(User, buyer_id)
            barrier.wait(timeout=10)
            try:
                resp = OrderService(thread_db).create_direct_order(
                    user_row,
                    OrderCreateRequest(
                        listing_id=listing.id,
                        quantity=qty,
                        delivery_destination_address="Gate 4",
                        idempotency_key=shared_key,
                    ),
                )
                with lock:
                    results.append(("ok", resp.id))
            except HTTPException as exc:
                with lock:
                    results.append(("err", exc.status_code))

    t1 = threading.Thread(target=_run_order, args=(buyer_a.id, Decimal("20.00")))
    t2 = threading.Thread(target=_run_order, args=(buyer_a.id, Decimal("20.00")))
    t1.start()
    t2.start()
    t1.join(timeout=15)
    t2.join(timeout=15)

    assert len(results) == 2
    assert all(kind == "ok" for kind, _ in results)
    assert len({val for _, val in results}) == 1

    # Different buyer reusing the same idempotency_key concurrently creates distinct orders
    buyer_b_resp = OrderService(pg_session).create_direct_order(
        buyer_b,
        OrderCreateRequest(
            listing_id=listing.id,
            quantity=Decimal("15.00"),
            delivery_destination_address="Gate 9",
            idempotency_key=shared_key,
        ),
    )
    assert buyer_b_resp.id != results[0][1]
    orders = pg_session.scalars(
        select(Order).where(Order.idempotency_key == shared_key)
    ).all()
    assert len(orders) == 2


def test_pg_concurrent_contact_share_approve_vs_reject(pg_session: Session) -> None:
    """Verify DB-003 row-locking serializes contact share approval vs rejection."""
    farmer, _ = _create_verified_farmer_and_listing(pg_session)
    buyer = _create_verified_buyer(pg_session)
    conv = Conversation(
        farmer_id=farmer.id,
        buyer_id=buyer.id,
    )
    pg_session.add(conv)
    pg_session.flush()
    req = ContactShareRequest(
        conversation_id=conv.id,
        requester_id=buyer.id,
        recipient_id=farmer.id,
        status="pending",
    )
    pg_session.add(req)
    pg_session.commit()

    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, object]] = []
    lock = threading.Lock()

    def _respond(approve: bool) -> None:
        with _SessionLocal() as thread_db:
            assert_isolated_pg_database(thread_db)
            farmer_row = thread_db.get(User, farmer.id)
            barrier.wait(timeout=10)
            try:
                res = ChatService(thread_db).respond_to_contact_sharing(
                    req.id, farmer_row, approve=approve
                )
                with lock:
                    outcomes.append(("ok", res.status))
            except HTTPException as exc:
                with lock:
                    outcomes.append(("err", exc.status_code))

    t_approve = threading.Thread(target=_respond, args=(True,))
    t_reject = threading.Thread(target=_respond, args=(False,))
    t_approve.start()
    t_reject.start()
    t_approve.join(timeout=15)
    t_reject.join(timeout=15)

    ok_outcomes = [val for kind, val in outcomes if kind == "ok"]
    err_outcomes = [val for kind, val in outcomes if kind == "err"]
    assert len(ok_outcomes) == 1
    assert ok_outcomes[0] in ("approved", "rejected")
    assert err_outcomes == [400]


def test_pg_concurrent_overlapping_order_transport_requests(pg_session: Session) -> None:
    """Verify DB-003 locks & partial unique index allow only one active order request."""
    _, listing = _create_verified_farmer_and_listing(pg_session, stock=Decimal("80.00"))
    buyer = _create_verified_buyer(pg_session)
    transporter = _create_verified_transporter(pg_session)
    pg_session.commit()

    order = OrderService(pg_session).create_direct_order(
        buyer,
        OrderCreateRequest(
            listing_id=listing.id,
            quantity=Decimal("20.00"),
            delivery_destination_address="Nagpur Yard",
        ),
    )

    farmer_id = listing.farmer_id
    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, object]] = []
    lock = threading.Lock()

    def _request_transport(requester_id: uuid.UUID) -> None:
        with _SessionLocal() as thread_db:
            assert_isolated_pg_database(thread_db)
            user_row = thread_db.get(User, requester_id)
            service = TransporterService(TransporterRepository(thread_db))
            barrier.wait(timeout=10)
            try:
                created = service.create_connection_request(
                    user_row,
                    TransportConnectionRequestCreate(
                        transporter_user_id=transporter.id,
                        order_id=order.id,
                    ),
                )
                with lock:
                    outcomes.append(("ok", created.id))
            except HTTPException as exc:
                with lock:
                    outcomes.append(("err", exc.status_code))

    t_buyer = threading.Thread(target=_request_transport, args=(buyer.id,))
    t_farmer = threading.Thread(target=_request_transport, args=(farmer_id,))
    t_buyer.start()
    t_farmer.start()
    t_buyer.join(timeout=15)
    t_farmer.join(timeout=15)

    ok_outcomes = [val for kind, val in outcomes if kind == "ok"]
    err_outcomes = [val for kind, val in outcomes if kind == "err"]
    assert len(ok_outcomes) == 1
    assert err_outcomes == [409]


def _pg_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (2, 2), color=(16, 128, 32)).save(buf, format="PNG")
    return buf.getvalue()


def _pg_upload(name: str) -> UploadFile:
    return UploadFile(
        filename=name,
        file=io.BytesIO(_pg_png_bytes()),
        headers={"content-type": "image/png"},
    )


def test_pg_concurrent_verification_document_cap_serialization(
    pg_session: Session, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify User->Submission FOR UPDATE locks serialize concurrent KYC uploads at cap=2."""
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "kyc"))
    monkeypatch.setattr(settings, "max_verification_documents_per_submission", 2)
    monkeypatch.setattr(settings, "max_verification_documents_per_user", 10)

    applicant = User(
        email=f"pg_kyc_{uuid.uuid4().hex[:8]}@example.com",
        phone_number=f"+9195{uuid.uuid4().int % 100000000:08d}",
        password_hash="hash",
        role="farmer",
        account_status="active",
        verification_status="pending",
    )
    pg_session.add(applicant)
    pg_session.commit()

    VerificationService(pg_session).upload_document(
        applicant, _pg_upload("doc1.png"), "government_id"
    )

    barrier = threading.Barrier(2)
    outcomes: list[tuple[str, object]] = []
    lock = threading.Lock()

    def _upload(idx: int) -> None:
        with _SessionLocal() as thread_db:
            assert_isolated_pg_database(thread_db)
            user_row = thread_db.get(User, applicant.id)
            barrier.wait(timeout=10)
            try:
                doc = VerificationService(thread_db).upload_document(
                    user_row, _pg_upload(f"race_{idx}.png"), "land_ownership"
                )
                with lock:
                    outcomes.append(("ok", doc.id))
            except HTTPException as exc:
                with lock:
                    outcomes.append(("err", exc.status_code))

    t1 = threading.Thread(target=_upload, args=(1,))
    t2 = threading.Thread(target=_upload, args=(2,))
    t1.start()
    t2.start()
    t1.join(timeout=15)
    t2.join(timeout=15)

    assert sorted(kind for kind, _ in outcomes) == ["err", "ok"]
    assert [val for kind, val in outcomes if kind == "err"] == [422]
    pg_session.expire_all()
    assert len(pg_session.scalars(select(VerificationDocument)).all()) == 2


def test_pg_concurrent_listing_and_order_image_caps_serialization(
    pg_session: Session, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify ProduceListing and Order FOR UPDATE locks serialize concurrent image uploads at cap=2."""
    settings = get_settings()
    monkeypatch.setattr(settings, "product_images_dir", str(tmp_path / "prod"))
    monkeypatch.setattr(settings, "listing_images_dir", str(tmp_path / "list"))
    monkeypatch.setattr(settings, "max_product_images_per_listing", 2)
    monkeypatch.setattr(settings, "max_order_images", 2)

    farmer, listing = _create_verified_farmer_and_listing(pg_session, stock=Decimal("50.00"))
    buyer = _create_verified_buyer(pg_session)
    pg_session.commit()

    order = OrderService(pg_session).create_direct_order(
        buyer,
        OrderCreateRequest(
            listing_id=listing.id,
            quantity=Decimal("10.00"),
            delivery_destination_address="Yard 1",
        ),
    )

    ListingService(pg_session).upload_listing_image(
        listing.id, farmer, _pg_upload("l1.png")
    )
    OrderService(pg_session).upload_order_images(buyer, order.id, [_pg_upload("o1.png")])

    # Concurrent listing image uploads
    barrier_l = threading.Barrier(2)
    res_l: list[tuple[str, object]] = []
    lock_l = threading.Lock()

    def _upload_listing(idx: int) -> None:
        with _SessionLocal() as thread_db:
            assert_isolated_pg_database(thread_db)
            farmer_row = thread_db.get(User, farmer.id)
            barrier_l.wait(timeout=10)
            try:
                img = ListingService(thread_db).upload_listing_image(
                    listing.id, farmer_row, _pg_upload(f"l_race_{idx}.png")
                )
                with lock_l:
                    res_l.append(("ok", img.id))
            except HTTPException as exc:
                with lock_l:
                    res_l.append(("err", exc.status_code))

    t1 = threading.Thread(target=_upload_listing, args=(1,))
    t2 = threading.Thread(target=_upload_listing, args=(2,))
    t1.start()
    t2.start()
    t1.join(timeout=15)
    t2.join(timeout=15)
    assert [v for k, v in res_l if k == "err"] == [400]
    assert len([k for k, _ in res_l if k == "ok"]) == 1
    assert len(pg_session.scalars(select(ListingImage)).all()) == 2

    # Concurrent order image uploads
    barrier_o = threading.Barrier(2)
    res_o: list[tuple[str, object]] = []
    lock_o = threading.Lock()

    def _upload_order(actor_id: uuid.UUID, tag: str) -> None:
        with _SessionLocal() as thread_db:
            assert_isolated_pg_database(thread_db)
            actor_row = thread_db.get(User, actor_id)
            barrier_o.wait(timeout=10)
            try:
                imgs = OrderService(thread_db).upload_order_images(
                    actor_row, order.id, [_pg_upload(f"o_race_{tag}.png")]
                )
                with lock_o:
                    res_o.append(("ok", len(imgs)))
            except HTTPException as exc:
                with lock_o:
                    res_o.append(("err", exc.status_code))

    to1 = threading.Thread(target=_upload_order, args=(buyer.id, "b"))
    to2 = threading.Thread(target=_upload_order, args=(farmer.id, "f"))
    to1.start()
    to2.start()
    to1.join(timeout=15)
    to2.join(timeout=15)
    assert [v for k, v in res_o if k == "err"] == [400]
    assert len([k for k, _ in res_o if k == "ok"]) == 1
    assert len(pg_session.scalars(select(OrderImage)).all()) == 2


def test_pg_concurrent_chat_and_payment_attachment_caps_serialization(
    pg_session: Session, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify User->Conversation and Order FOR UPDATE locks serialize chat and payment caps at cap=2."""
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "max_chat_attachments_per_conversation", 2)
    monkeypatch.setattr(settings, "max_chat_attachments_per_user", 10)
    monkeypatch.setattr(settings, "max_payment_proofs_per_order", 2)

    farmer, listing = _create_verified_farmer_and_listing(pg_session, stock=Decimal("50.00"))
    buyer = _create_verified_buyer(pg_session)
    conv = Conversation(farmer_id=farmer.id, buyer_id=buyer.id)
    pg_session.add(conv)
    pg_session.commit()

    order = OrderService(pg_session).create_direct_order(
        buyer,
        OrderCreateRequest(
            listing_id=listing.id,
            quantity=Decimal("10.00"),
            delivery_destination_address="Yard 2",
        ),
    )

    ChatService(pg_session).send_message_with_attachment(
        conv.id, buyer, "seed", _pg_upload("c1.png")
    )
    PaymentService(pg_session).record_payment(
        order.id,
        buyer,
        PaymentRecordCreate(
            amount=Decimal("20.00"),
            payment_method="upi",
            payment_date=date.today(),
            reference_number="SEED-1",
        ),
        proof_file=_pg_upload("p1.png"),
    )

    barrier_c = threading.Barrier(2)
    res_c: list[tuple[str, object]] = []
    lock_c = threading.Lock()

    def _chat_attach(actor_id: uuid.UUID, tag: str) -> None:
        with _SessionLocal() as thread_db:
            assert_isolated_pg_database(thread_db)
            actor_row = thread_db.get(User, actor_id)
            barrier_c.wait(timeout=10)
            try:
                _, att = ChatService(thread_db).send_message_with_attachment(
                    conv.id, actor_row, f"msg-{tag}", _pg_upload(f"c_{tag}.png")
                )
                with lock_c:
                    res_c.append(("ok", att.id))
            except HTTPException as exc:
                with lock_c:
                    res_c.append(("err", exc.status_code))

    tc1 = threading.Thread(target=_chat_attach, args=(farmer.id, "f"))
    tc2 = threading.Thread(target=_chat_attach, args=(buyer.id, "b"))
    tc1.start()
    tc2.start()
    tc1.join(timeout=15)
    tc2.join(timeout=15)
    assert [v for k, v in res_c if k == "err"] == [422]
    assert len([k for k, _ in res_c if k == "ok"]) == 1
    assert len(pg_session.scalars(select(MessageAttachment)).all()) == 2

    barrier_p = threading.Barrier(2)
    res_p: list[tuple[str, object]] = []
    lock_p = threading.Lock()

    def _pay_proof(idx: int) -> None:
        with _SessionLocal() as thread_db:
            assert_isolated_pg_database(thread_db)
            buyer_row = thread_db.get(User, buyer.id)
            barrier_p.wait(timeout=10)
            try:
                rec = PaymentService(thread_db).record_payment(
                    order.id,
                    buyer_row,
                    PaymentRecordCreate(
                        amount=Decimal("20.00"),
                        payment_method="upi",
                        payment_date=date.today(),
                        reference_number=f"RACE-{idx}",
                    ),
                    proof_file=_pg_upload(f"p_{idx}.png"),
                )
                with lock_p:
                    res_p.append(("ok", rec.id))
            except HTTPException as exc:
                with lock_p:
                    res_p.append(("err", exc.status_code))

    tp1 = threading.Thread(target=_pay_proof, args=(1,))
    tp2 = threading.Thread(target=_pay_proof, args=(2,))
    tp1.start()
    tp2.start()
    tp1.join(timeout=15)
    tp2.join(timeout=15)
    assert [v for k, v in res_p if k == "err"] == [400]
    assert len([k for k, _ in res_p if k == "ok"]) == 1
    proofs = [
        r for r in pg_session.scalars(select(PaymentRecord)).all() if r.proof_file_uri
    ]
    assert len(proofs) == 2
