"""httpx.AsyncClient ASGI integration tests for Phase B2 API routes."""

from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import uuid

import httpx
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.dependencies import create_access_token
from app.main import app
from app.models.listing import ProduceCategory, ProduceListing, STATUS_ACTIVE
from app.models.notification import Notification
from app.models.user import BuyerProfile, FarmerProfile, TransporterProfile, User


@pytest.fixture
def anyio_backend() -> str:
    """Use asyncio backend for ASGI httpx integration tests."""
    return "asyncio"


@pytest.fixture
def async_test_session() -> Generator[Session, None, None]:
    """Provide an isolated SQLite test session wired into FastAPI get_db."""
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
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = session_factory()

    def _override_get_db() -> Generator[Session, None, None]:
        yield session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield session
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def _auth_header(user: User) -> dict[str, str]:
    token = create_access_token(data={"sub": str(user.id), "role": user.role})
    return {"Authorization": f"Bearer {token}"}


def _seed_user(
    db: Session,
    *,
    role: str,
    email: str,
    phone: str,
    account_status: str = "active",
    verification_status: str = "verified",
) -> User:
    user = User(
        email=email,
        phone_number=phone,
        password_hash="not_used_in_token_test",
        role=role,
        account_status=account_status,
        verification_status=verification_status,
    )
    db.add(user)
    db.flush()
    if role == "farmer":
        db.add(
            FarmerProfile(
                user_id=user.id,
                full_name="Farmer Name",
                farm_name="Green Farm",
                farm_location_address="Village Road",
                city="Sehore",
                state="Madhya Pradesh",
                postal_code="466001",
            )
        )
    elif role == "buyer":
        db.add(
            BuyerProfile(
                user_id=user.id,
                contact_person_name="Buyer Name",
                business_name="Wholesale Corp",
                business_type="wholesaler",
                delivery_receiving_address="APMC Yard",
                city="Pune",
                state="Maharashtra",
                postal_code="411001",
            )
        )
    elif role == "transporter":
        db.add(
            TransporterProfile(
                user_id=user.id,
                business_name="Reliable Freight",
                contact_name="Suresh Kumar",
                phone_number=phone,
                transport_type="covered_truck",
                vehicle_capacity_kg=8000,
                vehicle_registration_number="MH12XY9090",
                is_available=True,
                experience_years=4,
                operating_states="Maharashtra",
            )
        )
    db.flush()
    return user


@pytest.mark.anyio
async def test_async_client_transporter_chat_and_notifications_security(
    async_test_session: Session,
) -> None:
    """Verify SEC-003, SEC-004, SEC-008, and INT-003 via httpx.AsyncClient."""
    restricted_transporter = _seed_user(
        async_test_session,
        role="transporter",
        email="r.trans@example.com",
        phone="+919800001001",
        account_status="restricted",
        verification_status="verified",
    )
    unverified_transporter = _seed_user(
        async_test_session,
        role="transporter",
        email="u.trans@example.com",
        phone="+919800001002",
        account_status="active",
        verification_status="pending",
    )
    active_buyer = _seed_user(
        async_test_session,
        role="buyer",
        email="buyer.async@example.com",
        phone="+919800001003",
        account_status="active",
        verification_status="verified",
    )
    unverified_buyer = _seed_user(
        async_test_session,
        role="buyer",
        email="ubuyer.async@example.com",
        phone="+919800001004",
        account_status="active",
        verification_status="pending",
    )
    async_test_session.add(
        Notification(
            user_id=restricted_transporter.id,
            event_type="account_restricted",
            title="Account Restricted",
            body="Notice for restricted user",
            is_read=False,
        )
    )
    async_test_session.commit()

    unverified_profile_id = unverified_transporter.transporter_profile.id
    restricted_profile_id = restricted_transporter.transporter_profile.id

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        # SEC-003: restricted transporter cannot access operational transporter routes
        me_resp = await client.get(
            "/api/v1/transporters/me",
            headers=_auth_header(restricted_transporter),
        )
        assert me_resp.status_code == 403

        # SEC-004: public detail blocks unverified and non-active transporters
        pub_unverified = await client.get(
            f"/api/v1/transporters/{unverified_profile_id}"
        )
        assert pub_unverified.status_code == 404
        pub_restricted = await client.get(
            f"/api/v1/transporters/{restricted_profile_id}"
        )
        assert pub_restricted.status_code == 404

        # SEC-008: unverified user is rejected on chat routes
        chat_resp = await client.get(
            "/api/v1/conversations",
            headers=_auth_header(unverified_buyer),
        )
        assert chat_resp.status_code == 403

        # INT-003: restricted user can still read notifications & unread count
        notif_resp = await client.get(
            "/api/v1/notifications",
            headers=_auth_header(restricted_transporter),
        )
        assert notif_resp.status_code == 200
        assert notif_resp.json()["unread_count"] == 1

        unread_resp = await client.get(
            "/api/v1/notifications/unread-count",
            headers=_auth_header(restricted_transporter),
        )
        assert unread_resp.status_code == 200
        assert unread_resp.json()["unread_count"] == 1

        # Sanity check active buyer notifications also work
        buyer_notif = await client.get(
            "/api/v1/notifications/unread-count",
            headers=_auth_header(active_buyer),
        )
        assert buyer_notif.status_code == 200


@pytest.mark.anyio
async def test_async_client_scoped_order_idempotency_across_buyers(
    async_test_session: Session,
) -> None:
    """Verify SEC-010 via httpx.AsyncClient: buyers can reuse key without 403 oracle."""
    farmer = _seed_user(
        async_test_session,
        role="farmer",
        email="farmer.idem@example.com",
        phone="+919800001010",
    )
    buyer_a = _seed_user(
        async_test_session,
        role="buyer",
        email="buyera.idem@example.com",
        phone="+919800001011",
    )
    buyer_b = _seed_user(
        async_test_session,
        role="buyer",
        email="buyerb.idem@example.com",
        phone="+919800001012",
    )
    category = ProduceCategory(name="Cereals Async", slug="cereals-async")
    async_test_session.add(category)
    async_test_session.flush()

    listing = ProduceListing(
        farmer_id=farmer.id,
        category_id=category.id,
        title="Async Idempotency Lot",
        product_name="Wheat",
        description="Clean graded wheat lot",
        initial_quantity=Decimal("200.00"),
        available_quantity=Decimal("200.00"),
        unit="kg",
        price_per_unit=Decimal("30.00"),
        location_state="Madhya Pradesh",
        location_city="Sehore",
        available_from=date.today(),
        expires_at=datetime.now(timezone.utc) + timedelta(days=15),
        status=STATUS_ACTIVE,
    )
    async_test_session.add(listing)
    async_test_session.commit()

    shared_key = f"client-key-{uuid.uuid4()}"
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp_a1 = await client.post(
            "/api/v1/orders",
            headers=_auth_header(buyer_a),
            json={
                "listing_id": str(listing.id),
                "quantity": "20.00",
                "delivery_destination_address": "Warehouse A",
                "idempotency_key": shared_key,
            },
        )
        assert resp_a1.status_code == 201

        # Exact replay by buyer_a returns same order ID
        resp_a2 = await client.post(
            "/api/v1/orders",
            headers=_auth_header(buyer_a),
            json={
                "listing_id": str(listing.id),
                "quantity": "20.00",
                "delivery_destination_address": "Warehouse A",
                "idempotency_key": shared_key,
            },
        )
        assert resp_a2.status_code == 201
        assert resp_a2.json()["id"] == resp_a1.json()["id"]

        # Same idempotency key used by buyer_b succeeds as independent order
        resp_b = await client.post(
            "/api/v1/orders",
            headers=_auth_header(buyer_b),
            json={
                "listing_id": str(listing.id),
                "quantity": "15.00",
                "delivery_destination_address": "Warehouse B",
                "idempotency_key": shared_key,
            },
        )
        assert resp_b.status_code == 201
        assert resp_b.json()["id"] != resp_a1.json()["id"]
