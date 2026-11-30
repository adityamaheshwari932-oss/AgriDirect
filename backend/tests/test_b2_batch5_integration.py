"""Phase B2 Batch 5 regression tests: INT-002, INT-003."""

from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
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
from app.models.order import Order, OrderItem
from app.models.user import BuyerProfile, FarmerProfile, TransporterProfile, User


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


def _seed_user(db: Session, *, role: str, account_status: str = "active") -> User:
    u = User(
        email=f"{role}_{uuid.uuid4().hex[:8]}@b2batch5.local",
        password_hash="argon2id$stub",
        role=role,
        account_status=account_status,
        verification_status="verified",
        phone_number=f"+9194{uuid.uuid4().int % 100000000:08d}",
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
                vehicle_registration_number="MH12DD1234",
                is_available=True,
            )
        )
    db.flush()
    return u


def test_int002_assigned_transporter_sees_orders_read_only(
    client: TestClient, db_session: Session
) -> None:
    """Assigned transporters see their orders via GET /orders and GET /orders/{id} but cannot mutate commerce state."""
    farmer = _seed_user(db_session, role="farmer")
    buyer = _seed_user(db_session, role="buyer")
    t_assigned = _seed_user(db_session, role="transporter")
    t_other = _seed_user(db_session, role="transporter")

    order = Order(
        order_number=f"ORD-{uuid.uuid4().hex[:8].upper()}",
        farmer_id=farmer.id,
        buyer_id=buyer.id,
        transporter_id=t_assigned.id,
        transport_status="assigned",
        total_amount=Decimal("4000.00"),
        status="confirmed",
    )
    db_session.add(order)
    db_session.flush()
    db_session.add(
        OrderItem(
            order_id=order.id,
            product_name="Onions",
            quantity=Decimal("100.000"),
            unit="kg",
            unit_price=Decimal("40.00"),
            subtotal=Decimal("4000.00"),
            status="confirmed",
        )
    )
    db_session.commit()

    # Assigned transporter sees the order in GET /orders with transport metadata
    res_list = client.get("/api/v1/orders", headers=_headers(t_assigned))
    assert res_list.status_code == 200
    assert res_list.json()["total"] == 1
    assert res_list.json()["items"][0]["id"] == str(order.id)
    assert res_list.json()["items"][0]["transporter_id"] == str(t_assigned.id)
    assert res_list.json()["items"][0]["transport_status"] == "assigned"

    # Assigned transporter sees detail
    res_detail = client.get(f"/api/v1/orders/{order.id}", headers=_headers(t_assigned))
    assert res_detail.status_code == 200
    assert res_detail.json()["transporter_id"] == str(t_assigned.id)

    # Assigned transporter cannot cancel commercial order (404 anti-enumeration / denied)
    res_cancel = client.post(
        f"/api/v1/orders/{order.id}/cancel",
        headers=_headers(t_assigned),
        json={"reason": "Not a commercial buyer or farmer"},
    )
    assert res_cancel.status_code in (403, 404)

    # Unassigned transporter sees empty list and 404 detail
    assert client.get("/api/v1/orders", headers=_headers(t_other)).json()["total"] == 0
    assert client.get(f"/api/v1/orders/{order.id}", headers=_headers(t_other)).status_code == 404


def test_int003_listings_location_params_and_restricted_notifications(
    client: TestClient, db_session: Session
) -> None:
    """Listings support location_state/location_city and restricted users can read notifications without 403."""
    farmer_mh = _seed_user(db_session, role="farmer")
    farmer_pb = _seed_user(db_session, role="farmer")
    restricted_user = _seed_user(db_session, role="buyer", account_status="restricted")
    suspended_user = _seed_user(db_session, role="buyer", account_status="suspended")

    cat = ProduceCategory(name=f"C-{uuid.uuid4().hex[:6]}", slug=f"c-{uuid.uuid4().hex[:6]}")
    db_session.add(cat)
    db_session.flush()
    db_session.add_all(
        [
            ProduceListing(
                farmer_id=farmer_mh.id,
                category_id=cat.id,
                product_name="Onions",
                title="Nashik Onions",
                initial_quantity=Decimal("100.000"),
                available_quantity=Decimal("100.000"),
                unit="kg",
                price_per_unit=Decimal("25.00"),
                location_state="Maharashtra",
                location_city="Nashik",
                available_from=date.today(),
                expires_at=datetime.now(timezone.utc) + timedelta(days=10),
                status=STATUS_ACTIVE,
            ),
            ProduceListing(
                farmer_id=farmer_pb.id,
                category_id=cat.id,
                product_name="Onions",
                title="Amritsar Onions",
                initial_quantity=Decimal("100.000"),
                available_quantity=Decimal("100.000"),
                unit="kg",
                price_per_unit=Decimal("26.00"),
                location_state="Punjab",
                location_city="Amritsar",
                available_from=date.today(),
                expires_at=datetime.now(timezone.utc) + timedelta(days=10),
                status=STATUS_ACTIVE,
            ),
        ]
    )
    db_session.add(
        Notification(
            user_id=restricted_user.id,
            event_type="account_restricted",
            title="Account Restricted",
            body="Your account was temporarily restricted pending audit.",
            is_read=False,
        )
    )
    db_session.commit()

    res_loc = client.get("/api/v1/listings?location_state=Maharashtra&location_city=Nashik")
    assert res_loc.status_code == 200
    assert res_loc.json()["total"] == 1
    assert res_loc.json()["items"][0]["location_state"] == "Maharashtra"

    res_unread = client.get("/api/v1/notifications/unread-count", headers=_headers(restricted_user))
    assert res_unread.status_code == 200
    assert res_unread.json()["unread_count"] == 1

    res_inbox = client.get("/api/v1/notifications", headers=_headers(restricted_user))
    assert res_inbox.status_code == 200
    assert len(res_inbox.json()["items"]) == 1

    assert client.get("/api/v1/notifications/unread-count", headers=_headers(suspended_user)).status_code == 403
