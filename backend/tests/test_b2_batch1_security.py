"""Phase B2 Batch 1 regression tests: SEC-003, SEC-004, SEC-008, SEC-009, FUNC-008, FUNC-009."""

from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.dependencies import create_access_token
from app.main import app
from app.models.listing import ProduceCategory, ProduceListing, STATUS_ACTIVE
from app.models.order import Order
from app.models.report import UserReport
from app.models.transporter_connection import TransportConnectionRequest
from app.models.user import TransporterProfile, User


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
    """Direct database session."""
    session_factory = sessionmaker(bind=sqlite_engine, expire_on_commit=False)
    with session_factory() as session:
        yield session


@pytest.fixture
def client(sqlite_engine) -> Generator[TestClient, None, None]:
    """TestClient wired to isolated in-memory SQLite database."""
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


def _make_user(
    db: Session,
    *,
    role: str,
    account_status: str = "active",
    verification_status: str = "verified",
) -> User:
    user = User(
        email=f"{role}_{uuid.uuid4().hex[:8]}@b2test.local",
        password_hash="argon2id$stub",
        role=role,
        account_status=account_status,
        verification_status=verification_status,
        phone_number=f"+9199{uuid.uuid4().int % 100000000:08d}",
    )
    db.add(user)
    db.flush()
    return user


def _make_transporter(
    db: Session,
    *,
    account_status: str = "active",
    verification_status: str = "verified",
) -> tuple[User, TransporterProfile]:
    user = _make_user(
        db,
        role="transporter",
        account_status=account_status,
        verification_status=verification_status,
    )
    profile = TransporterProfile(
        user_id=user.id,
        business_name=f"Transit {uuid.uuid4().hex[:6]}",
        contact_name="Ramesh Logistics",
        phone_number=user.phone_number or "+919876543210",
        transport_type="mini_truck",
        vehicle_capacity_kg=Decimal("1500.00"),
        vehicle_registration_number="MH12AB9999",
        is_available=True,
    )
    db.add(profile)
    db.flush()
    return user, profile


def test_sec003_restricted_user_blocked_from_transporter_and_optional_owner_routes(
    client: TestClient, db_session: Session
) -> None:
    """Restricted transporter cannot mutate profile/requests and restricted owner cannot see draft."""
    restricted_transporter, _ = _make_transporter(
        db_session, account_status="restricted", verification_status="verified"
    )
    restricted_farmer = _make_user(
        db_session, role="farmer", account_status="restricted", verification_status="verified"
    )
    cat = ProduceCategory(name=f"Veg-{uuid.uuid4().hex[:6]}", slug=f"veg-{uuid.uuid4().hex[:6]}")
    db_session.add(cat)
    db_session.flush()

    draft_listing = ProduceListing(
        farmer_id=restricted_farmer.id,
        category_id=cat.id,
        product_name="Onions",
        title="Draft Onions",
        initial_quantity=Decimal("100.000"),
        available_quantity=Decimal("100.000"),
        unit="kg",
        price_per_unit=Decimal("25.00"),
        location_state="Maharashtra",
        location_city="Nashik",
        available_from=date.today(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=10),
        status="draft",
    )
    db_session.add(draft_listing)
    db_session.commit()

    # SEC-003: transporter routes reject restricted user
    res_me = client.get("/api/v1/transporters/me", headers=_headers(restricted_transporter))
    assert res_me.status_code == 403

    res_patch = client.patch(
        "/api/v1/transporters/me",
        json={"business_name": "Blocked Update"},
        headers=_headers(restricted_transporter),
    )
    assert res_patch.status_code == 403

    res_list_req = client.get(
        "/api/v1/transporters/connection-requests",
        headers=_headers(restricted_transporter),
    )
    assert res_list_req.status_code == 403

    # SEC-003: restricted user is treated as public/non-owner on optional auth listing detail
    res_detail = client.get(
        f"/api/v1/listings/{draft_listing.id}",
        headers=_headers(restricted_farmer),
    )
    assert res_detail.status_code == 404


def test_sec004_public_transporter_profile_hides_unverified_and_inactive_accounts(
    client: TestClient, db_session: Session
) -> None:
    """GET /transporters/{profile_id} only exposes active + verified transporters."""
    _, unverified_prof = _make_transporter(
        db_session, account_status="active", verification_status="unverified"
    )
    _, suspended_prof = _make_transporter(
        db_session, account_status="suspended", verification_status="verified"
    )
    _, verified_prof = _make_transporter(
        db_session, account_status="active", verification_status="verified"
    )
    db_session.commit()

    assert client.get(f"/api/v1/transporters/{unverified_prof.id}").status_code == 404
    assert client.get(f"/api/v1/transporters/{suspended_prof.id}").status_code == 404
    res_ok = client.get(f"/api/v1/transporters/{verified_prof.id}")
    assert res_ok.status_code == 200
    assert res_ok.json()["id"] == str(verified_prof.id)


def test_sec008_chat_requires_verified_initiator_and_counterparty(
    client: TestClient, db_session: Session
) -> None:
    """Unverified buyers/farmers cannot initiate or access chat routes or target unverified users."""
    unverified_buyer = _make_user(
        db_session, role="buyer", account_status="active", verification_status="unverified"
    )
    verified_farmer = _make_user(
        db_session, role="farmer", account_status="active", verification_status="verified"
    )
    unverified_farmer = _make_user(
        db_session, role="farmer", account_status="active", verification_status="unverified"
    )
    verified_buyer = _make_user(
        db_session, role="buyer", account_status="active", verification_status="verified"
    )
    cat = ProduceCategory(name=f"Grain-{uuid.uuid4().hex[:6]}", slug=f"grain-{uuid.uuid4().hex[:6]}")
    db_session.add(cat)
    db_session.flush()
    listing_ok = ProduceListing(
        farmer_id=verified_farmer.id,
        category_id=cat.id,
        product_name="Wheat",
        title="Wheat Lot",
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
    listing_unv = ProduceListing(
        farmer_id=unverified_farmer.id,
        category_id=cat.id,
        product_name="Wheat",
        title="Unverified Wheat",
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
    db_session.add_all([listing_ok, listing_unv])
    db_session.commit()

    res_create_unv = client.post(
        "/api/v1/conversations",
        headers=_headers(unverified_buyer),
        json={"listing_id": str(listing_ok.id)},
    )
    assert res_create_unv.status_code == 403

    res_list_unv = client.get("/api/v1/conversations", headers=_headers(unverified_buyer))
    assert res_list_unv.status_code == 403

    res_target_unv = client.post(
        "/api/v1/conversations",
        headers=_headers(verified_buyer),
        json={"listing_id": str(listing_unv.id)},
    )
    assert res_target_unv.status_code == 403


def test_sec009_attachment_message_validates_order_participation_and_content_length(
    client: TestClient, db_session: Session
) -> None:
    """send_message_with_attachment rejects foreign/nonexistent order_id and oversized content."""
    farmer1 = _make_user(db_session, role="farmer")
    buyer1 = _make_user(db_session, role="buyer")
    farmer2 = _make_user(db_session, role="farmer")
    buyer2 = _make_user(db_session, role="buyer")

    cat = ProduceCategory(name=f"Fruit-{uuid.uuid4().hex[:6]}", slug=f"fruit-{uuid.uuid4().hex[:6]}")
    db_session.add(cat)
    db_session.flush()
    listing = ProduceListing(
        farmer_id=farmer1.id,
        category_id=cat.id,
        product_name="Mangoes",
        title="Mango Box",
        initial_quantity=Decimal("100.000"),
        available_quantity=Decimal("100.000"),
        unit="kg",
        price_per_unit=Decimal("80.00"),
        location_state="Maharashtra",
        location_city="Ratnagiri",
        available_from=date.today(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=10),
        status=STATUS_ACTIVE,
    )
    foreign_order = Order(
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        farmer_id=farmer2.id,
        buyer_id=buyer2.id,
        total_amount=Decimal("800.00"),
        status="confirmed",
    )
    db_session.add_all([listing, foreign_order])
    db_session.commit()

    conv_resp = client.post(
        "/api/v1/conversations",
        headers=_headers(buyer1),
        json={"listing_id": str(listing.id)},
    )
    assert conv_resp.status_code == 201
    conv_id = conv_resp.json()["id"]

    from PIL import Image as _Image

    _buf = io.BytesIO()
    _Image.new("RGB", (4, 4), color=(50, 150, 50)).save(_buf, format="PNG")
    png_bytes = _buf.getvalue()
    res_foreign_order = client.post(
        f"/api/v1/conversations/{conv_id}/messages/with-attachment",
        headers=_headers(buyer1),
        data={"content": "Receipt", "order_id": str(foreign_order.id)},
        files={"file": ("proof.png", io.BytesIO(png_bytes), "image/png")},
    )
    assert res_foreign_order.status_code == 404

    res_too_long = client.post(
        f"/api/v1/conversations/{conv_id}/messages/with-attachment",
        headers=_headers(buyer1),
        data={"content": "x" * 5001},
        files={"file": ("proof.png", io.BytesIO(png_bytes), "image/png")},
    )
    assert res_too_long.status_code == 422


def test_func008_admin_cannot_impersonate_transporter_or_commercial_parties(
    client: TestClient, db_session: Session
) -> None:
    """Admins cannot create/accept/decline/cancel transport requests or coordinate order transport."""
    admin = _make_user(db_session, role="admin")
    farmer = _make_user(db_session, role="farmer")
    buyer = _make_user(db_session, role="buyer")
    transporter, _ = _make_transporter(db_session, verification_status="verified")

    order = Order(
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        farmer_id=farmer.id,
        buyer_id=buyer.id,
        total_amount=Decimal("2000.00"),
        status="confirmed",
        transport_status="none",
    )
    db_session.add(order)
    db_session.flush()

    req = TransportConnectionRequest(
        requester_id=buyer.id,
        transporter_id=transporter.id,
        order_id=order.id,
        status="pending",
    )
    db_session.add(req)
    db_session.commit()

    # Admin cannot create connection requests on behalf of parties
    res_create = client.post(
        "/api/v1/transporters/connection-requests",
        headers=_headers(admin),
        json={"transporter_user_id": str(transporter.id), "order_id": str(order.id)},
    )
    assert res_create.status_code == 403

    # Admin cannot accept/decline/cancel connection requests
    res_accept = client.post(
        f"/api/v1/transporters/connection-requests/{req.id}/accept",
        headers=_headers(admin),
        json={},
    )
    assert res_accept.status_code == 403

    res_decline = client.post(
        f"/api/v1/transporters/connection-requests/{req.id}/decline",
        headers=_headers(admin),
        json={},
    )
    assert res_decline.status_code == 403

    res_cancel = client.post(
        f"/api/v1/transporters/connection-requests/{req.id}/cancel",
        headers=_headers(admin),
    )
    assert res_cancel.status_code == 403

    # Admin cannot mutate delivery notes or transport status via transport-coordination
    res_coord = client.post(
        f"/api/v1/orders/{order.id}/transport-coordination",
        headers=_headers(admin),
        json={"delivery_notes": "Admin override"},
    )
    assert res_coord.status_code == 403


def test_func009_terminal_report_cannot_be_reopened_or_flipped(
    client: TestClient, db_session: Session
) -> None:
    """Once moderated to action_taken or dismissed, a report cannot transition to under_review."""
    admin = _make_user(db_session, role="admin")
    reporter = _make_user(db_session, role="farmer")
    reported = _make_user(db_session, role="buyer")

    report = UserReport(
        reporter_id=reporter.id,
        reported_user_id=reported.id,
        category="fraud",
        description="Suspicious off-platform payment demand in thread.",
        status="open",
    )
    db_session.add(report)
    db_session.commit()

    res_close = client.post(
        f"/api/v1/admin/reports/{report.id}/moderate",
        headers=_headers(admin),
        json={"status": "dismissed", "admin_notes": "Verified legitimate trade record."},
    )
    assert res_close.status_code == 200
    assert res_close.json()["status"] == "dismissed"

    for next_status in ("under_review", "action_taken", "dismissed"):
        res_reopen = client.post(
            f"/api/v1/admin/reports/{report.id}/moderate",
            headers=_headers(admin),
            json={"status": next_status, "admin_notes": "Attempting post-terminal change."},
        )
        assert res_reopen.status_code == 409
