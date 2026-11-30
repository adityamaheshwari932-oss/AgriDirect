"""Phase B2 Batch 3 regression tests: FUNC-003, FUNC-004, FUNC-005, FUNC-006, FUNC-007."""

from collections.abc import Generator
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io
import uuid

from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db
from app.dependencies import create_access_token
from app.main import app
from app.models.chat import Conversation
from app.models.listing import (
    STATUS_ACTIVE,
    STATUS_CLOSED,
    STATUS_DRAFT,
    STATUS_PARTIALLY_FULFILLED,
    ListingImage,
    ProduceCategory,
    ProduceListing,
)
from app.models.offer import OFFER_STATUS_PENDING, Offer, OfferItem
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


def _seed_user(
    db: Session,
    *,
    role: str,
    account_status: str = "active",
    verification_status: str = "verified",
) -> User:
    u = User(
        email=f"{role}_{uuid.uuid4().hex[:8]}@b2batch3.local",
        password_hash="argon2id$stub",
        role=role,
        account_status=account_status,
        verification_status=verification_status,
        phone_number=f"+9196{uuid.uuid4().int % 100000000:08d}",
    )
    db.add(u)
    db.flush()
    if role == "farmer":
        db.add(
            FarmerProfile(
                user_id=u.id,
                full_name="Farmer Test",
                farm_name="Test Farm",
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
                business_name="Buyer Corp",
                business_type="retailer",
                contact_person_name="Buyer Contact",
                delivery_receiving_address="Market 1",
                city="Pune",
                state="Maharashtra",
                postal_code="411001",
            )
        )
    elif role == "transporter":
        db.add(
            TransporterProfile(
                user_id=u.id,
                business_name="Transporter Co",
                contact_name="Driver",
                phone_number=u.phone_number or "+919876543210",
                transport_type="mini_truck",
                vehicle_capacity_kg=Decimal("1000.00"),
                vehicle_registration_number="MH12ZZ1234",
                is_available=True,
            )
        )
    db.flush()
    return u


def _seed_listing(
    db: Session,
    farmer: User,
    *,
    status: str = STATUS_ACTIVE,
    qty: Decimal = Decimal("100.000"),
    initial_qty: Decimal | None = None,
    price: Decimal = Decimal("50.00"),
    expires_delta: timedelta = timedelta(days=10),
    is_deleted: bool = False,
) -> ProduceListing:
    cat = ProduceCategory(name=f"Cat-{uuid.uuid4().hex[:6]}", slug=f"cat-{uuid.uuid4().hex[:6]}")
    db.add(cat)
    db.flush()
    listing = ProduceListing(
        farmer_id=farmer.id,
        category_id=cat.id,
        product_name="Tomatoes",
        title="Fresh Tomatoes",
        initial_quantity=initial_qty if initial_qty is not None else qty,
        available_quantity=qty,
        unit="kg",
        price_per_unit=price,
        location_state="Maharashtra",
        location_city="Nashik",
        available_from=date.today(),
        expires_at=datetime.now(timezone.utc) + expires_delta,
        status=status,
        is_deleted=is_deleted,
    )
    db.add(listing)
    db.flush()
    return listing


def test_func003_partially_fulfilled_listing_remains_visible_orderable_and_transitionable(
    client: TestClient, db_session: Session
) -> None:
    """Listings in partially_fulfilled status stay searchable, detailed, purchasable, and transitionable."""
    farmer = _seed_user(db_session, role="farmer")
    buyer = _seed_user(db_session, role="buyer")
    listing = _seed_listing(
        db_session, farmer, status=STATUS_PARTIALLY_FULFILLED, qty=Decimal("60.000"), initial_qty=Decimal("100.000")
    )
    db_session.commit()

    search_res = client.get("/api/v1/listings?q=Tomatoes")
    assert search_res.status_code == 200
    ids = [item["id"] for item in search_res.json()["items"]]
    assert str(listing.id) in ids

    detail_res = client.get(f"/api/v1/listings/{listing.id}")
    assert detail_res.status_code == 200

    # Buyer can still place direct order against remaining stock
    order_res = client.post(
        "/api/v1/orders",
        headers=_headers(buyer),
        json={"listing_id": str(listing.id), "quantity": "20.000", "delivery_destination_address": "Pune Market"},
    )
    assert order_res.status_code == 201

    # Farmer can transition partially_fulfilled listing -> draft -> active
    pause_res = client.patch(
        f"/api/v1/listings/{listing.id}/status",
        headers=_headers(farmer),
        json={"status": STATUS_DRAFT},
    )
    assert pause_res.status_code == 200
    assert pause_res.json()["status"] == STATUS_DRAFT


def test_func004_listing_detail_and_images_enforce_public_visibility_and_active_owner(
    client: TestClient, db_session: Session, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Public listing detail hides expired/zero-stock/inactive-farmer listings; suspended owner blocked from drafts."""
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "listing_images_dir", str(tmp_path / "limgs"))
    monkeypatch.setattr(settings, "product_images_dir", str(tmp_path / "limgs"))
    (tmp_path / "limgs").mkdir(parents=True, exist_ok=True)

    active_farmer = _seed_user(db_session, role="farmer", account_status="active", verification_status="verified")
    suspended_farmer = _seed_user(db_session, role="farmer", account_status="suspended", verification_status="verified")
    unverified_farmer = _seed_user(db_session, role="farmer", account_status="active", verification_status="unverified")

    expired = _seed_listing(db_session, active_farmer, expires_delta=timedelta(days=-1))
    zero_qty = _seed_listing(db_session, active_farmer, qty=Decimal("0.000"), initial_qty=Decimal("10.000"))
    unv_listing = _seed_listing(db_session, unverified_farmer)
    susp_draft = _seed_listing(db_session, suspended_farmer, status=STATUS_DRAFT)

    buf = io.BytesIO()
    Image.new("RGB", (2, 2), color=(10, 10, 10)).save(buf, format="PNG")
    img_path = tmp_path / "limgs" / "priv.png"
    img_path.write_bytes(buf.getvalue())
    db_session.add(
        ListingImage(
            listing_id=susp_draft.id,
            image_uri="uploads/listings/priv.png",
            is_primary=True,
            display_order=0,
        )
    )
    db_session.commit()

    assert client.get(f"/api/v1/listings/{expired.id}").status_code == 404
    assert client.get(f"/api/v1/listings/{zero_qty.id}").status_code == 404
    assert client.get(f"/api/v1/listings/{unv_listing.id}").status_code == 404

    # Suspended owner token treated as non-owner on detail and private draft images
    assert client.get(f"/api/v1/listings/{susp_draft.id}", headers=_headers(suspended_farmer)).status_code == 404
    assert client.get(f"/api/v1/listings/{susp_draft.id}/images", headers=_headers(suspended_farmer)).status_code == 404


def test_func005_offers_enforce_farmer_buyer_pair_and_sender_standing_at_accept(
    client: TestClient, db_session: Session
) -> None:
    """Offers strictly forbid non-farmer/buyer recipients and reject accept if sender lost standing."""
    farmer = _seed_user(db_session, role="farmer")
    buyer = _seed_user(db_session, role="buyer")
    transporter = _seed_user(db_session, role="transporter")
    listing = _seed_listing(db_session, farmer)

    conv = Conversation(farmer_id=farmer.id, buyer_id=buyer.id)
    db_session.add(conv)
    db_session.flush()
    offer = Offer(
        offer_number=f"OFF-{uuid.uuid4().hex[:8].upper()}",
        conversation_id=conv.id,
        sender_id=buyer.id,
        recipient_id=farmer.id,
        total_amount=Decimal("500.00"),
        status=OFFER_STATUS_PENDING,
        expires_at=datetime.now(timezone.utc) + timedelta(days=2),
    )
    db_session.add(offer)
    db_session.flush()
    db_session.add(
        OfferItem(
            offer_id=offer.id,
            listing_id=listing.id,
            product_name=listing.product_name,
            quantity=Decimal("10.000"),
            unit="kg",
            unit_price=Decimal("50.00"),
            subtotal=Decimal("500.00"),
        )
    )
    db_session.commit()

    # Farmer cannot send offer to a transporter
    bad_offer = client.post(
        "/api/v1/offers",
        headers=_headers(farmer),
        json={
            "recipient_id": str(transporter.id),
            "items": [
                {
                    "listing_id": str(listing.id),
                    "product_name": listing.product_name,
                    "quantity": "10.000",
                    "unit": "kg",
                    "unit_price": "50.00",
                }
            ],
        },
    )
    assert bad_offer.status_code == 400

    # Suspend offer sender before acceptance
    buyer.account_status = "suspended"
    db_session.commit()

    accept_res = client.post(
        f"/api/v1/offers/{offer.id}/accept",
        headers=_headers(farmer),
        json={},
    )
    assert accept_res.status_code == 409


def test_func006_and_func007_direct_orders_and_cancel_restitution_safeguards(
    client: TestClient, db_session: Session
) -> None:
    """Admins blocked from direct orders; expired/micro-total orders rejected; cancel clamps stock & avoids revival."""
    admin = _seed_user(db_session, role="admin")
    farmer = _seed_user(db_session, role="farmer")
    buyer = _seed_user(db_session, role="buyer")

    live_listing = _seed_listing(db_session, farmer, qty=Decimal("10.000"), price=Decimal("0.01"))
    expired_listing = _seed_listing(db_session, farmer, expires_delta=timedelta(days=-1))
    cancel_listing = _seed_listing(db_session, farmer, qty=Decimal("50.000"), initial_qty=Decimal("50.000"))
    db_session.commit()

    # FUNC-006: admin cannot place commercial direct order
    admin_order = client.post(
        "/api/v1/orders",
        headers=_headers(admin),
        json={"listing_id": str(live_listing.id), "quantity": "1.000"},
    )
    assert admin_order.status_code == 403

    # FUNC-006: expired listing rejected
    exp_order = client.post(
        "/api/v1/orders",
        headers=_headers(buyer),
        json={"listing_id": str(expired_listing.id), "quantity": "1.000"},
    )
    assert exp_order.status_code == 400

    # FUNC-006: micro quantity rounding to 0.00 rejected with 422 instead of PG 500
    zero_total = client.post(
        "/api/v1/orders",
        headers=_headers(buyer),
        json={"listing_id": str(live_listing.id), "quantity": "0.001"},
    )
    assert zero_total.status_code == 422

    # FUNC-007: create order on cancel_listing (deducts 20 -> 30 avail), lower initial_quantity to 40 and expire listing
    ok_order = client.post(
        "/api/v1/orders",
        headers=_headers(buyer),
        json={"listing_id": str(cancel_listing.id), "quantity": "20.000"},
    )
    assert ok_order.status_code == 201
    oid = ok_order.json()["id"]

    db_session.refresh(cancel_listing)
    cancel_listing.initial_quantity = Decimal("40.000")
    cancel_listing.status = STATUS_CLOSED
    cancel_listing.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()

    cancel_res = client.post(
        f"/api/v1/orders/{oid}/cancel",
        headers=_headers(buyer),
        json={"reason": "No longer needed"},
    )
    assert cancel_res.status_code == 200
    db_session.refresh(cancel_listing)
    # Restored quantity clamped to initial_quantity (40.000) and expired listing stays closed
    assert cancel_listing.available_quantity == Decimal("40.000")
    assert cancel_listing.status == STATUS_CLOSED
