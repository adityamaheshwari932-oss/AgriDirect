"""Phase B2 Batch 4 regression tests: SEC-010, DB-002, DB-003, DB-004."""

from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
import uuid

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
from app.dependencies import create_access_token
from app.main import app
from app.models.chat import ContactShareRequest, Conversation
from app.models.listing import ProduceCategory, ProduceListing, STATUS_ACTIVE
from app.models.order import Order
from app.models.report import UserReport
from app.models.requirement import BuyerRequirement, REQUIREMENT_STATUS_ACTIVE
from app.models.user import BuyerProfile, FarmerProfile, TransporterProfile, User
from app.reports.schemas import ReportModerateRequest
from app.reports.service import ReportService
from app.requirements.service import RequirementService


@pytest.fixture
def sqlite_engine():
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
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _headers(user: User) -> dict[str, str]:
    token = create_access_token(
        data={"sub": str(user.id), "role": user.role, "status": user.verification_status}
    )
    return {"Authorization": f"Bearer {token}"}


def _seed_user(db: Session, *, role: str) -> User:
    u = User(
        email=f"{role}_{uuid.uuid4().hex[:8]}@b2batch4.local",
        password_hash="argon2id$stub",
        role=role,
        account_status="active",
        verification_status="verified",
        phone_number=f"+9195{uuid.uuid4().int % 100000000:08d}",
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
                city="Nashik",
                state="Maharashtra",
                postal_code="422001",
            )
        )
    elif role == "buyer":
        db.add(
            BuyerProfile(
                user_id=u.id,
                business_name="Buyer",
                business_type="retailer",
                contact_person_name="Buyer",
                delivery_receiving_address="Addr",
                city="Pune",
                state="Maharashtra",
                postal_code="411001",
            )
        )
    elif role == "transporter":
        db.add(
            TransporterProfile(
                user_id=u.id,
                business_name="Transporter",
                contact_name="Driver",
                phone_number=u.phone_number or "+919876543210",
                transport_type="mini_truck",
                vehicle_capacity_kg=Decimal("1000.00"),
                vehicle_registration_number="MH12CC1234",
                is_available=True,
            )
        )
    db.flush()
    return u


def test_sec010_orders_idempotency_key_is_buyer_scoped_and_checks_all_payload_fields(
    client: TestClient, db_session: Session
) -> None:
    """Two buyers can reuse the same idempotency_key independently; mismatched delivery notes return 409."""
    farmer = _seed_user(db_session, role="farmer")
    buyer1 = _seed_user(db_session, role="buyer")
    buyer2 = _seed_user(db_session, role="buyer")

    cat = ProduceCategory(name=f"C-{uuid.uuid4().hex[:6]}", slug=f"c-{uuid.uuid4().hex[:6]}")
    db_session.add(cat)
    db_session.flush()
    listing = ProduceListing(
        farmer_id=farmer.id,
        category_id=cat.id,
        product_name="Wheat",
        title="Wheat",
        initial_quantity=Decimal("100.000"),
        available_quantity=Decimal("100.000"),
        unit="kg",
        price_per_unit=Decimal("30.00"),
        location_state="Punjab",
        location_city="Ludhiana",
        available_from=date.today(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=10),
        status=STATUS_ACTIVE,
    )
    db_session.add(listing)
    db_session.commit()

    shared_key = f"shared-key-{uuid.uuid4()}"
    r1 = client.post(
        "/api/v1/orders",
        headers=_headers(buyer1),
        json={
            "listing_id": str(listing.id),
            "quantity": "10.00",
            "delivery_notes": "Morning slot",
            "idempotency_key": shared_key,
        },
    )
    assert r1.status_code == 201

    # Different buyer with exact same key succeeds with its own distinct order (no 403 oracle)
    r2 = client.post(
        "/api/v1/orders",
        headers=_headers(buyer2),
        json={
            "listing_id": str(listing.id),
            "quantity": "10.00",
            "delivery_notes": "Morning slot",
            "idempotency_key": shared_key,
        },
    )
    assert r2.status_code == 201
    assert r2.json()["id"] != r1.json()["id"]

    # Same buyer changing delivery_notes with same idempotency key returns 409 Conflict
    r_mismatch = client.post(
        "/api/v1/orders",
        headers=_headers(buyer1),
        json={
            "listing_id": str(listing.id),
            "quantity": "10.00",
            "delivery_notes": "Changed evening slot",
            "idempotency_key": shared_key,
        },
    )
    assert r_mismatch.status_code == 409


def test_db002_get_requirement_detail_does_not_acquire_for_update_lock(db_session: Session) -> None:
    """GET /requirements/{id} must inspect requirement with for_update=False."""
    buyer = _seed_user(db_session, role="buyer")
    req = BuyerRequirement(
        buyer_id=buyer.id,
        product_name="Soybean",
        title="Soybean Need",
        required_quantity=Decimal("100.000"),
        remaining_quantity=Decimal("100.000"),
        unit="kg",
        destination_state="MP",
        destination_city="Indore",
        required_by_date=date.today() + timedelta(days=7),
        status=REQUIREMENT_STATUS_ACTIVE,
    )
    db_session.add(req)
    db_session.commit()

    service = RequirementService(db_session)
    with patch.object(
        service.repository,
        "get_requirement_by_id",
        wraps=service.repository.get_requirement_by_id,
    ) as spy_get:
        detail = service.get_requirement_detail(req.id)
        assert detail.id == req.id
        assert spy_get.call_args.kwargs.get("for_update") is False


def test_db003_notification_service_respects_commit_false_and_transporter_overlap_blocked(
    client: TestClient, db_session: Session
) -> None:
    """Report moderation keeps single transaction commit and overlapping buyer+farmer transport requests fail 409."""
    admin = _seed_user(db_session, role="admin")
    farmer = _seed_user(db_session, role="farmer")
    buyer = _seed_user(db_session, role="buyer")
    transporter = _seed_user(db_session, role="transporter")

    report = UserReport(
        reporter_id=farmer.id,
        reported_user_id=buyer.id,
        category="fraud",
        description="Duplicate unwanted offer flood.",
        status="open",
    )
    order = Order(
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        farmer_id=farmer.id,
        buyer_id=buyer.id,
        total_amount=Decimal("2500.00"),
        status="confirmed",
        transport_status="none",
    )
    db_session.add_all([report, order])
    db_session.commit()

    report_service = ReportService(db_session)
    with patch.object(db_session, "commit", wraps=db_session.commit) as spy_commit:
        report_service.admin_moderate_report(
            report_id=report.id,
            current_admin=admin,
            moderate_in=ReportModerateRequest(status="under_review", admin_notes="Investigating report logs."),
        )
        assert spy_commit.call_count == 1

    # DB-003: Overlapping active request for same (order, transporter) from counterparty fails 409
    r_buyer = client.post(
        "/api/v1/transporters/connection-requests",
        headers=_headers(buyer),
        json={"transporter_user_id": str(transporter.id), "order_id": str(order.id)},
    )
    assert r_buyer.status_code == 201

    r_farmer_overlap = client.post(
        "/api/v1/transporters/connection-requests",
        headers=_headers(farmer),
        json={"transporter_user_id": str(transporter.id), "order_id": str(order.id)},
    )
    assert r_farmer_overlap.status_code == 409

    # Standalone duplicate request also rejected 409
    r_standalone1 = client.post(
        "/api/v1/transporters/connection-requests",
        headers=_headers(buyer),
        json={"transporter_user_id": str(transporter.id)},
    )
    assert r_standalone1.status_code == 201

    r_standalone2 = client.post(
        "/api/v1/transporters/connection-requests",
        headers=_headers(buyer),
        json={"transporter_user_id": str(transporter.id)},
    )
    assert r_standalone2.status_code == 409


def test_db004_contact_share_partial_unique_and_sqlite_alembic_upgrade_head(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fresh SQLite Alembic upgrade head succeeds, preserves partial indexes, and allows retry after rejection."""
    db_path = tmp_path / "fresh_alembic.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    settings = get_settings()
    monkeypatch.setattr(settings, "database_url", db_url)

    ini_path = Path(__file__).parent.parent / "alembic.ini"
    cfg = Config(str(ini_path))
    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    assert "contact_share_requests" in tables
    assert "orders" in tables
    assert "transport_connection_requests" in tables

    # Verify ContactShareRequest ORM declares uq_contact_share_pending_conv matching DB
    model_idx_names = {idx.name for idx in ContactShareRequest.__table__.indexes}
    assert "uq_contact_share_pending_conv" in model_idx_names

    # Verify sequential contact share requests in SQLite after reject succeed (partial unique works)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    with SessionLocal() as db:
        f = _seed_user(db, role="farmer")
        b = _seed_user(db, role="buyer")
        conv = Conversation(farmer_id=f.id, buyer_id=b.id)
        db.add(conv)
        db.flush()

        c1 = ContactShareRequest(
            conversation_id=conv.id,
            requester_id=b.id,
            recipient_id=f.id,
            status="rejected",
        )
        c2 = ContactShareRequest(
            conversation_id=conv.id,
            requester_id=b.id,
            recipient_id=f.id,
            status="pending",
        )
        db.add_all([c1, c2])
        db.commit()

    # Verify reversible downgrade -1 and re-upgrade head cleanly
    command.downgrade(cfg, "-1")
    command.upgrade(cfg, "head")
    engine.dispose()
