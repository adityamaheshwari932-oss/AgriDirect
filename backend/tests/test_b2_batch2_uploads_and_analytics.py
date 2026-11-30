"""Phase B2 Batch 2 regression tests: SEC-005, SEC-006, SEC-007."""

from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io
import uuid

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.datastructures import Headers, UploadFile

from app.analytics.dependencies import get_read_only_db
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
from app.dependencies import create_access_token
from app.main import app
from app.models.listing import ProduceCategory, ProduceListing, STATUS_ACTIVE
from app.models.requirement import (
    PRICE_CONDITION_EXACT,
    REQUIREMENT_STATUS_ACTIVE,
    REQUIREMENT_STATUS_CLOSED,
    BuyerRequirement,
)
from app.models.user import User
from app.chat.storage import ChatStorageService
from app.payments.storage import PaymentStorageService
from app.verification.storage import DocumentStorageService


@pytest.fixture
def sqlite_engine():
    """Isolated in-memory SQLite engine with foreign key enforcement."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(sqlite_engine) -> Generator[Session, None, None]:
    session_factory = sessionmaker(bind=sqlite_engine, expire_on_commit=False)
    with session_factory() as session:
        yield session


@pytest.fixture
def client(sqlite_engine) -> Generator[TestClient, None, None]:
    session_factory = sessionmaker(bind=sqlite_engine, expire_on_commit=False)

    def override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_read_only_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _headers(user: User) -> dict[str, str]:
    token = create_access_token(
        data={"sub": str(user.id), "role": user.role, "status": user.verification_status}
    )
    return {"Authorization": f"Bearer {token}"}


def _make_user(
    db: Session,
    *,
    role: str,
    verification_status: str = "verified",
) -> User:
    user = User(
        email=f"{role}_{uuid.uuid4().hex[:8]}@b2batch2.local",
        password_hash="argon2id$stub",
        role=role,
        account_status="active",
        verification_status=verification_status,
        phone_number=f"+9197{uuid.uuid4().int % 100000000:08d}",
    )
    db.add(user)
    db.flush()
    return user


def _make_upload(filename: str, content: bytes, content_type: str) -> UploadFile:
    return UploadFile(
        filename=filename,
        file=io.BytesIO(content),
        headers=Headers({"content-type": content_type}),
    )


def _valid_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color=(10, 200, 30)).save(buf, format="PNG")
    return buf.getvalue()


def test_sec005_upload_rejects_ext_mime_mismatch_and_corrupted_images(tmp_path) -> None:
    """Verification, payment, and chat storages enforce canonical ext/MIME tuples and Pillow check."""
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
    fake_png_header = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    valid_png = _valid_png_bytes()

    verif_store = DocumentStorageService(upload_dir=str(tmp_path / "verif"))
    pay_store = PaymentStorageService(upload_dir=str(tmp_path / "pay"))
    chat_store = ChatStorageService(upload_dir=str(tmp_path / "chat"))

    # 1. Extension / MIME mismatch rejected across all three storage services (no `or` bypass)
    for store, code in ((verif_store, 422), (pay_store, 400), (chat_store, 422)):
        uploader = store.save_proof if isinstance(store, PaymentStorageService) else store.save_upload
        with pytest.raises(HTTPException) as exc:
            uploader(_make_upload("spoof.jpg", pdf_bytes, "application/pdf"))
        assert exc.value.status_code == code

        with pytest.raises(HTTPException) as exc2:
            uploader(_make_upload("spoof.pdf", valid_png, "image/png"))
        assert exc2.value.status_code == code

    # 2. Truncated/fake magic bytes without real image structure fail Pillow verification
    with pytest.raises(HTTPException) as pay_exc:
        pay_store.save_proof(_make_upload("corrupt.png", fake_png_header, "image/png"))
    assert pay_exc.value.status_code == 400

    with pytest.raises(HTTPException) as chat_exc:
        chat_store.save_upload(_make_upload("corrupt.png", fake_png_header, "image/png"))
    assert chat_exc.value.status_code == 422

    # 3. Real PNG image succeeds cleanly in payment and chat storage
    p_uri, _, _ = pay_store.save_proof(_make_upload("ok.png", valid_png, "image/png"))
    assert pay_store.get_file_path(p_uri).is_file()
    c_uri, _, _, att_type = chat_store.save_upload(_make_upload("ok.png", valid_png, "image/png"))
    assert att_type == "image"
    assert chat_store.get_file_path(c_uri).is_file()


def test_sec006_verification_document_cap_and_delete_cleanup(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    """Per-submission verification document cap blocks disk exhaustion and delete cleans disk."""
    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "verif_caps"))
    monkeypatch.setattr(settings, "max_verification_documents_per_submission", 2)

    farmer = _make_user(db_session, role="farmer", verification_status="unverified")
    db_session.commit()

    pdf_bytes = b"%PDF-1.4\n1 0 obj\n%%EOF"
    doc_ids: list[str] = []
    for idx in range(2):
        res = client.post(
            "/api/v1/users/me/verification/documents",
            headers=_headers(farmer),
            data={"document_type": "government_id"},
            files={"file": (f"id_{idx}.pdf", pdf_bytes, "application/pdf")},
        )
        assert res.status_code == 201
        doc_ids.append(res.json()["id"])

    # 3rd document hits cap
    res_over = client.post(
        "/api/v1/users/me/verification/documents",
        headers=_headers(farmer),
        data={"document_type": "land_ownership"},
        files={"file": ("extra.pdf", pdf_bytes, "application/pdf")},
    )
    assert res_over.status_code == 422
    assert "limit" in res_over.json()["detail"].lower()

    # Delete first document and verify disk file cleanup + re-upload works
    del_res = client.delete(
        f"/api/v1/users/me/verification/documents/{doc_ids[0]}",
        headers=_headers(farmer),
    )
    assert del_res.status_code == 204
    assert len(list((tmp_path / "verif_caps").glob("*.pdf"))) == 1

    res_retry = client.post(
        "/api/v1/users/me/verification/documents",
        headers=_headers(farmer),
        data={"document_type": "land_ownership"},
        files={"file": ("replacement.pdf", pdf_bytes, "application/pdf")},
    )
    assert res_retry.status_code == 201


def test_sec007_analytics_suppresses_dominated_supply_and_single_buyer_demand(
    client: TestClient, db_session: Session
) -> None:
    """Public analytics suppresses dominated/extrema supply prices and single-buyer demand."""
    cat = ProduceCategory(name=f"Pulse-{uuid.uuid4().hex[:6]}", slug=f"pulse-{uuid.uuid4().hex[:6]}")
    db_session.add(cat)
    db_session.flush()

    f1 = _make_user(db_session, role="farmer")
    f2 = _make_user(db_session, role="farmer")
    f3 = _make_user(db_session, role="farmer")
    b1 = _make_user(db_session, role="buyer")
    b2 = _make_user(db_session, role="buyer")
    b3 = _make_user(db_session, role="buyer")

    # f1 holds > 50% volume (800 vs 100 + 100) and < 5 farmers -> asking prices/extrema suppressed
    for farmer, qty, price in ((f1, "800.000", "90.00"), (f2, "100.000", "40.00"), (f3, "100.000", "50.00")):
        db_session.add(
            ProduceListing(
                farmer_id=farmer.id,
                category_id=cat.id,
                product_name="Tur Dal",
                title="Tur Dal Supply",
                initial_quantity=Decimal(qty),
                available_quantity=Decimal(qty),
                unit="kg",
                price_per_unit=Decimal(price),
                location_state="Maharashtra",
                location_city="Latur",
                available_from=date.today(),
                expires_at=datetime.now(timezone.utc) + timedelta(days=10),
                status=STATUS_ACTIVE,
            )
        )

    # 3 distinct buyers post requirements, ONLY 1 sets target_price_per_unit; 1 buyer closed
    db_session.add_all(
        [
            BuyerRequirement(
                buyer_id=b1.id,
                product_name="Tur Dal",
                title="Req 1",
                required_quantity=Decimal("100.000"),
                remaining_quantity=Decimal("100.000"),
                unit="kg",
                target_price_per_unit=Decimal("77.00"),
                price_condition=PRICE_CONDITION_EXACT,
                destination_state="Maharashtra",
                destination_city="Latur",
                required_by_date=date.today() + timedelta(days=10),
                status=REQUIREMENT_STATUS_ACTIVE,
            ),
            BuyerRequirement(
                buyer_id=b2.id,
                product_name="Tur Dal",
                title="Req 2",
                required_quantity=Decimal("100.000"),
                remaining_quantity=Decimal("100.000"),
                unit="kg",
                target_price_per_unit=None,
                destination_state="Maharashtra",
                destination_city="Latur",
                required_by_date=date.today() + timedelta(days=10),
                status=REQUIREMENT_STATUS_ACTIVE,
            ),
            BuyerRequirement(
                buyer_id=b3.id,
                product_name="Tur Dal",
                title="Req 3",
                required_quantity=Decimal("100.000"),
                remaining_quantity=Decimal("100.000"),
                unit="kg",
                target_price_per_unit=None,
                destination_state="Maharashtra",
                destination_city="Latur",
                required_by_date=date.today() + timedelta(days=10),
                status=REQUIREMENT_STATUS_ACTIVE,
            ),
            BuyerRequirement(
                buyer_id=b1.id,
                product_name="Tur Dal",
                title="Closed Single Buyer",
                required_quantity=Decimal("150.000"),
                remaining_quantity=Decimal("45.000"),
                unit="kg",
                destination_state="Maharashtra",
                destination_city="Latur",
                required_by_date=date.today() - timedelta(days=1),
                status=REQUIREMENT_STATUS_CLOSED,
            ),
        ]
    )
    db_session.commit()

    mkt = client.get("/api/v1/analytics/market-summary?product_name=Tur Dal")
    assert mkt.status_code == 200
    supply = mkt.json()["listed_supply"]
    assert supply["average_asking_price"] is None
    assert supply["min_asking_price"] is None
    assert supply["max_asking_price"] is None
    assert supply["privacy"]["arithmetic_mean_suppressed"] is True
    assert supply["privacy"]["min_price_suppressed"] is True
    assert supply["privacy"]["max_price_suppressed"] is True

    dem = client.get("/api/v1/analytics/demand-summary?product_name=Tur Dal")
    assert dem.status_code == 200
    dem_json = dem.json()
    assert dem_json["active_demand"]["average_target_price"] is None
    assert dem_json["active_demand"]["privacy"]["arithmetic_mean_suppressed"] is True
    assert dem_json["concluded_demand_audit"]["is_suppressed"] is True
    assert dem_json["concluded_demand_audit"]["audited_approved_fulfillment_quantity"] is None
    assert dem_json["concluded_demand_audit"]["approved_fulfillments_count"] is None
    assert dem_json["concluded_demand_audit"]["closed_residual_unfulfilled_quantity"] is None
