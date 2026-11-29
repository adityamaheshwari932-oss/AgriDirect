"""Disposable isolated backend launcher for Playwright E2E smoke tests.

Safety guarantees:
- Creates an isolated temporary SQLite database and upload directory.
- NEVER accesses, reads, or modifies ``agridirect_db`` or persistent upload paths.
- Generates an ephemeral runtime ``SECRET_KEY`` in memory for test isolation.
"""

from __future__ import annotations

import os
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

# Create an isolated ephemeral workspace for E2E database and uploads
_E2E_TEMP_DIR = Path(tempfile.mkdtemp(prefix="agridirect_e2e_"))
_SQLITE_DB_PATH = _E2E_TEMP_DIR / "e2e_test.sqlite3"
_UPLOAD_DIR = _E2E_TEMP_DIR / "uploads"

for _subdir in ("verification", "listings", "products", "orders"):
    (_UPLOAD_DIR / _subdir).mkdir(parents=True, exist_ok=True)

# Isolate working directory so Settings() never loads root/frontend/backend .env
os.chdir(_E2E_TEMP_DIR)

# Configure environment before importing backend app/settings
os.environ["APP_ENV"] = "testing"
os.environ["DEBUG"] = "false"
os.environ["SECRET_KEY"] = secrets.token_hex(32)
os.environ["DATABASE_URL"] = f"sqlite:///{_SQLITE_DB_PATH.as_posix()}"
os.environ["CORS_ALLOWED_ORIGINS"] = "http://127.0.0.1:5174,http://localhost:5174"
os.environ["UPLOAD_DIR"] = str(_UPLOAD_DIR / "verification")
os.environ["LISTING_IMAGES_DIR"] = str(_UPLOAD_DIR / "listings")
os.environ["PRODUCT_IMAGES_DIR"] = str(_UPLOAD_DIR / "products")
os.environ["ORDER_IMAGES_DIR"] = str(_UPLOAD_DIR / "orders")
os.environ["AUTH_RATE_LIMIT_MAX_ATTEMPTS"] = "200"

# Ensure backend package is importable regardless of working directory
_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from sqlalchemy import create_engine, event  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
import uvicorn  # noqa: E402

import app.models  # noqa: F401, E402
from app.core.security import hash_password  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import init_db  # noqa: E402
from app.models.listing import ProduceCategory  # noqa: E402
from app.models.user import (  # noqa: E402
    BuyerProfile,
    FarmerProfile,
    TransporterProfile,
    User,
)
from app.models.verification import VerificationSubmission  # noqa: E402


def _create_isolated_engine():
    engine = create_engine(
        os.environ["DATABASE_URL"],
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    return engine


def _seed_e2e_data(engine) -> None:
    session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    with session_factory() as db:
        category = ProduceCategory(
            name="Grains & Cereals",
            slug="grains-cereals",
            is_active=True,
        )
        db.add(category)

        farmer = User(
            email="farmer@example.com",
            phone_number="+919800000001",
            password_hash=hash_password("FarmerPass123!"),
            role="farmer",
            verification_status="verified",
            account_status="active",
        )
        farmer.farmer_profile = FarmerProfile(
            full_name="Ramesh Verma",
            farm_name="Verma Organic Farms",
            farm_location_address="Plot 12, Sehore Mandi Road",
            city="Sehore",
            state="Madhya Pradesh",
            postal_code="466001",
            primary_crops="Sharbati Wheat",
        )
        db.add(farmer)

        buyer = User(
            email="buyer@example.com",
            phone_number="+919800000002",
            password_hash=hash_password("BuyerPass123!"),
            role="buyer",
            verification_status="verified",
            account_status="active",
        )
        buyer.buyer_profile = BuyerProfile(
            contact_person_name="Ananya Nair",
            business_name="Deccan Wholesale Foods",
            business_type="wholesaler",
            delivery_receiving_address="Plot 45, APMC Market Yard, Vashi",
            city="Navi Mumbai",
            state="Maharashtra",
            postal_code="400703",
        )
        db.add(buyer)

        transporter = User(
            email="transporter@example.com",
            phone_number="+919800000003",
            password_hash=hash_password("TransporterPass123!"),
            role="transporter",
            verification_status="verified",
            account_status="active",
        )
        transporter.transporter_profile = TransporterProfile(
            business_name="Highway Agri Logistics",
            contact_name="Suresh Rathore",
            phone_number="+919800000003",
            transport_type="covered_truck",
            vehicle_capacity_kg=10000,
            vehicle_registration_number="MH12AB1234",
            is_available=True,
            experience_years=5,
            operating_states="Madhya Pradesh, Maharashtra",
        )
        db.add(transporter)

        pending_farmer = User(
            email="pending.farmer@example.com",
            phone_number="+919800000004",
            password_hash=hash_password("PendingPass123!"),
            role="farmer",
            verification_status="pending",
            account_status="active",
        )
        pending_farmer.farmer_profile = FarmerProfile(
            full_name="Mahesh Patidar",
            farm_name="Patidar Grain Collective",
            farm_location_address="Village Pipariya",
            city="Hoshangabad",
            state="Madhya Pradesh",
            postal_code="461775",
        )
        db.add(pending_farmer)
        db.flush()

        db.add(
            VerificationSubmission(
                user_id=pending_farmer.id,
                status="pending",
                submission_notes="E2E verification review submission",
            )
        )

        admin = User(
            email="admin@example.com",
            phone_number="+919800000099",
            password_hash=hash_password("AdminPass123!"),
            role="admin",
            verification_status="verified",
            account_status="active",
        )
        db.add(admin)
        db.commit()


def main() -> None:
    engine = _create_isolated_engine()
    _seed_e2e_data(engine)
    init_db(engine=engine)

    from app.main import app  # noqa: E402

    try:
        uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
    finally:
        engine.dispose()
        shutil.rmtree(_E2E_TEMP_DIR, ignore_errors=True)


if __name__ == "__main__":
    main()
