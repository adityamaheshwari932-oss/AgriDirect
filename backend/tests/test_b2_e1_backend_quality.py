"""Phase B2-E1 targeted backend test quality improvements.

Covers remaining quantitative and behavioral gaps identified in B2-D:
- AuthRepository persistence, lookup edge cases, SQLite IntegrityError translation,
  and clean transaction rollback recovery.
- UserService service-layer authorization, admin profile rules, phone conflicts,
  missing-user queries, and exception translation.
- Storage security, streaming size limits, disk write failures, Pillow error cleanup,
  path traversal rejection, missing files, and deletion error tolerance across all
  five storage services using isolated tmp_path directories only.
"""

from decimal import Decimal
import io
from pathlib import Path
from types import SimpleNamespace
import uuid

from fastapi import HTTPException, UploadFile
from PIL import Image
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.datastructures import Headers

from app.auth.repository import AuthRepository, DuplicateEntityException
from app.chat.storage import ChatStorageService
from app.db.base import Base
from app.listings.storage import ListingImageStorageService
from app.models.user import (
    BuyerProfile,
    FarmerProfile,
    ServiceArea,
    TransporterProfile,
    User,
)
from app.orders.storage import OrderImageStorageService
from app.payments.storage import PaymentStorageService
from app.users.repository import DuplicatePhoneException, UserRepository
from app.users.schemas import BuyerProfileUpdate, FarmerProfileUpdate, UserProfileUpdate
from app.users.service import UserService
from app.verification.storage import DocumentStorageService


def _build_image_bytes(fmt: str = "PNG", size: tuple[int, int] = (2, 2)) -> bytes:
    """Create minimal valid raster image bytes in memory for isolated upload tests."""
    buf = io.BytesIO()
    Image.new("RGB", size, color=(34, 139, 34)).save(buf, format=fmt)
    return buf.getvalue()


def _make_upload(filename: str, content_type: str, data: bytes) -> UploadFile:
    """Build an isolated FastAPI UploadFile backed by BytesIO."""
    headers = Headers({"content-type": content_type})
    return UploadFile(filename=filename, file=io.BytesIO(data), headers=headers)


class _FailingWriteFile:
    """Simulate a mid-stream disk/read I/O error after returning an initial header chunk."""

    def __init__(self, first_chunk: bytes) -> None:
        self._first = first_chunk
        self._calls = 0

    def read(self, size: int = -1) -> bytes:
        self._calls += 1
        if self._calls == 1:
            return self._first
        raise OSError("Simulated disk or stream I/O failure")

    def seek(self, pos: int) -> int:
        self._calls = 0
        return pos


class _MultiChunkStream:
    """Emit multiple valid chunks that exceed max_size_bytes during streaming."""

    def __init__(self, header: bytes, extra_chunk: bytes, repeat: int = 3) -> None:
        self._chunks = [header] + [extra_chunk] * repeat
        self._idx = 0

    def read(self, size: int = -1) -> bytes:
        if self._idx >= len(self._chunks):
            return b""
        chunk = self._chunks[self._idx]
        self._idx += 1
        return chunk

    def seek(self, pos: int) -> int:
        self._idx = 0
        return pos


@pytest.fixture
def isolated_db() -> Session:
    """Provide a fresh isolated in-memory SQLite session with foreign keys enabled."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_conn, _record) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


def _new_user(
    *,
    email: str,
    phone: str | None,
    role: str = "farmer",
) -> User:
    return User(
        email=email,
        phone_number=phone,
        password_hash="argon2id$test_hash",
        role=role,
        account_status="active",
        verification_status="verified",
    )


def _new_farmer_profile(full_name: str = "Ravi Patel") -> FarmerProfile:
    return FarmerProfile(
        full_name=full_name,
        farm_name="Patel Farms",
        farm_location_address="Plot 10",
        city="Nashik",
        state="Maharashtra",
        postal_code="422001",
    )


def _new_buyer_profile(contact_name: str = "Anita Shah") -> BuyerProfile:
    return BuyerProfile(
        contact_person_name=contact_name,
        business_name="Shah Agro Mart",
        business_type="wholesaler",
        delivery_receiving_address="APMC Yard 5",
        city="Pune",
        state="Maharashtra",
        postal_code="411001",
    )


def _new_transporter_profile(contact_name: str = "Vikram Rao") -> TransporterProfile:
    return TransporterProfile(
        business_name="Rao Cold Chain",
        contact_name=contact_name,
        phone_number="+919900000011",
        transport_type="refrigerated",
        vehicle_capacity_kg=Decimal("4000.00"),
        vehicle_registration_number="MH12XY9999",
    )


# ===========================================================================
# 1. AuthRepository Tests
# ===========================================================================


class TestAuthRepositoryPersistenceAndErrors:
    """Verify AuthRepository CRUD, constraint translation, and rollback recovery."""

    def test_create_roles_and_lookups_succeed(self, isolated_db: Session) -> None:
        repo = AuthRepository(isolated_db)

        farmer = repo.create_farmer(
            _new_user(email="FarmerOne@Example.com", phone="+919800000001", role="farmer"),
            _new_farmer_profile(),
        )
        buyer = repo.create_buyer(
            _new_user(email="buyerone@example.com", phone="+919800000002", role="buyer"),
            _new_buyer_profile(),
        )
        transporter = repo.create_transporter(
            _new_user(
                email="transporterone@example.com",
                phone="+919800000003",
                role="transporter",
            ),
            _new_transporter_profile(),
            service_areas=[
                ServiceArea(
                    state="Maharashtra",
                    district="Pune",
                    coverage_type="both",
                )
            ],
        )

        assert repo.get_user_by_email("  farmerone@example.com ") == farmer
        assert repo.get_user_by_phone(" +919800000002 ") == buyer
        assert repo.get_user_by_phone("") is None
        assert repo.get_user_by_id(transporter.id) == transporter
        assert repo.get_user_by_id(uuid.uuid4()) is None
        assert len(transporter.transporter_profile.service_areas) == 1

    @pytest.mark.parametrize("role_method", ["farmer", "buyer", "transporter"])
    def test_duplicate_email_triggers_integrity_error_translation_and_rollback(
        self, isolated_db: Session, role_method: str
    ) -> None:
        repo = AuthRepository(isolated_db)
        repo.create_farmer(
            _new_user(email="dup@example.com", phone="+919811111111", role="farmer"),
            _new_farmer_profile(),
        )

        dup_user = _new_user(email="dup@example.com", phone="+919822222222", role=role_method)
        with pytest.raises(DuplicateEntityException) as exc_info:
            if role_method == "farmer":
                repo.create_farmer(dup_user, _new_farmer_profile())
            elif role_method == "buyer":
                repo.create_buyer(dup_user, _new_buyer_profile())
            else:
                repo.create_transporter(dup_user, _new_transporter_profile())

        assert exc_info.value.field == "email"
        # Session must remain clean and usable after repository rollback
        assert repo.get_user_by_email("dup@example.com") is not None

    @pytest.mark.parametrize("role_method", ["farmer", "buyer", "transporter"])
    def test_duplicate_phone_triggers_integrity_error_translation_and_rollback(
        self, isolated_db: Session, role_method: str
    ) -> None:
        repo = AuthRepository(isolated_db)
        repo.create_farmer(
            _new_user(email="first@example.com", phone="+919833333333", role="farmer"),
            _new_farmer_profile(),
        )

        dup_user = _new_user(email="unique@example.com", phone="+919833333333", role=role_method)
        with pytest.raises(DuplicateEntityException) as exc_info:
            if role_method == "farmer":
                repo.create_farmer(dup_user, _new_farmer_profile())
            elif role_method == "buyer":
                repo.create_buyer(dup_user, _new_buyer_profile())
            else:
                repo.create_transporter(dup_user, _new_transporter_profile())

        assert exc_info.value.field == "phone_number"
        assert repo.get_user_by_email("unique@example.com") is None

    @pytest.mark.parametrize("role_method", ["farmer", "buyer", "transporter"])
    def test_non_unique_integrity_error_translates_to_unknown_field_and_rolls_back(
        self, isolated_db: Session, role_method: str
    ) -> None:
        repo = AuthRepository(isolated_db)
        bad_user = _new_user(email=f"{role_method}_null@example.com", phone=None, role=role_method)
        bad_user.password_hash = None  # Triggers NOT NULL IntegrityError cleanly in SQLite

        with pytest.raises(DuplicateEntityException) as exc_info:
            if role_method == "farmer":
                repo.create_farmer(bad_user, _new_farmer_profile())
            elif role_method == "buyer":
                repo.create_buyer(bad_user, _new_buyer_profile())
            else:
                repo.create_transporter(bad_user, _new_transporter_profile())

        assert exc_info.value.field == "unknown"
        assert repo.get_user_by_email(f"{role_method}_null@example.com") is None


# ===========================================================================
# 2. UserService Tests
# ===========================================================================


class TestUserServiceAuthorizationAndPaths:
    """Verify service-layer authorization, admin rules, missing users, and exceptions."""

    def test_get_profile_and_missing_user_repository_queries(
        self, isolated_db: Session
    ) -> None:
        auth_repo = AuthRepository(isolated_db)
        user_repo = UserRepository(isolated_db)
        service = UserService(user_repo)

        admin = _new_user(email="admin@example.com", phone="+919844444444", role="admin")
        isolated_db.add(admin)
        isolated_db.commit()
        isolated_db.refresh(admin)

        assert service.get_profile(admin).id == admin.id
        assert user_repo.get_user_by_id(admin.id) == admin
        assert user_repo.get_user_by_id(uuid.uuid4()) is None
        assert user_repo.get_user_by_phone("") is None
        assert user_repo.get_user_by_phone("+919844444444") == admin
        assert auth_repo.get_user_by_email("missing@example.com") is None

    def test_admin_update_profile_rules_and_empty_noop(self, isolated_db: Session) -> None:
        admin = _new_user(email="admin2@example.com", phone="+919855555555", role="admin")
        other = _new_user(email="other@example.com", phone="+919866666666", role="buyer")
        isolated_db.add_all([admin, other])
        isolated_db.commit()
        isolated_db.refresh(admin)

        service = UserService(UserRepository(isolated_db))

        # Empty payload returns immediately without DB mutations
        unchanged = service.update_profile(admin, UserProfileUpdate())
        assert unchanged.phone_number == "+919855555555"

        # Commercial fields rejected for admin role at service layer
        with pytest.raises(HTTPException) as exc_comm:
            service.update_profile(admin, UserProfileUpdate(city="Mumbai"))
        assert exc_comm.value.status_code == 400

        # Duplicate phone rejected at service layer
        with pytest.raises(HTTPException) as exc_dup:
            service.update_profile(admin, UserProfileUpdate(phone_number="+919866666666"))
        assert exc_dup.value.status_code == 409

        # Admin phone update succeeds cleanly
        updated = service.update_profile(admin, UserProfileUpdate(phone_number=" +919877777777 "))
        assert updated.phone_number == "+919877777777"

    def test_service_layer_rejects_wrong_roles_on_dedicated_profile_methods(
        self, isolated_db: Session
    ) -> None:
        auth_repo = AuthRepository(isolated_db)
        farmer = auth_repo.create_farmer(
            _new_user(email="f_srv@example.com", phone="+919810000001", role="farmer"),
            _new_farmer_profile(),
        )
        buyer = auth_repo.create_buyer(
            _new_user(email="b_srv@example.com", phone="+919810000002", role="buyer"),
            _new_buyer_profile(),
        )
        admin = _new_user(email="a_srv@example.com", phone="+919810000003", role="admin")
        isolated_db.add(admin)
        isolated_db.commit()

        service = UserService(UserRepository(isolated_db))

        for non_farmer in (buyer, admin):
            with pytest.raises(HTTPException) as exc_f:
                service.update_farmer_profile(non_farmer, FarmerProfileUpdate(city="Solapur"))
            assert exc_f.value.status_code == 403

        for non_buyer in (farmer, admin):
            with pytest.raises(HTTPException) as exc_b:
                service.update_buyer_profile(non_buyer, BuyerProfileUpdate(city="Nagpur"))
            assert exc_b.value.status_code == 403

    def test_duplicate_phone_exception_translation_in_user_service(
        self, isolated_db: Session
    ) -> None:
        auth_repo = AuthRepository(isolated_db)
        farmer = auth_repo.create_farmer(
            _new_user(email="f_dup@example.com", phone="+919810000011", role="farmer"),
            _new_farmer_profile(),
        )
        buyer = auth_repo.create_buyer(
            _new_user(email="b_dup@example.com", phone="+919810000012", role="buyer"),
            _new_buyer_profile(),
        )

        class _RaceRepo(UserRepository):
            def update_farmer_profile(self, user, profile_data, phone_number=None):
                raise DuplicatePhoneException("Race duplicate farmer phone")

            def update_buyer_profile(self, user, profile_data, phone_number=None):
                raise DuplicatePhoneException("Race duplicate buyer phone")

        service = UserService(_RaceRepo(isolated_db))

        with pytest.raises(HTTPException) as exc1:
            service.update_profile(farmer, UserProfileUpdate(city="Nashik"))
        assert exc1.value.status_code == 409

        with pytest.raises(HTTPException) as exc2:
            service.update_profile(buyer, UserProfileUpdate(city="Pune"))
        assert exc2.value.status_code == 409

        with pytest.raises(HTTPException) as exc3:
            service.update_farmer_profile(farmer, FarmerProfileUpdate(city="Nashik"))
        assert exc3.value.status_code == 409

        with pytest.raises(HTTPException) as exc4:
            service.update_buyer_profile(buyer, BuyerProfileUpdate(city="Pune"))
        assert exc4.value.status_code == 409

    def test_valid_dedicated_updates_and_blank_phone_check(
        self, isolated_db: Session
    ) -> None:
        auth_repo = AuthRepository(isolated_db)
        farmer = auth_repo.create_farmer(
            _new_user(email="f_ok@example.com", phone="+919810000021", role="farmer"),
            _new_farmer_profile(),
        )
        buyer = auth_repo.create_buyer(
            _new_user(email="b_ok@example.com", phone="+919810000022", role="buyer"),
            _new_buyer_profile(),
        )

        service = UserService(UserRepository(isolated_db))
        upd_farmer = service.update_farmer_profile(
            farmer,
            FarmerProfileUpdate(city="Satara", phone_number=" +919810000099 "),
        )
        assert upd_farmer.farmer_profile.city == "Satara"
        assert upd_farmer.phone_number == "+919810000099"

        # Whitespace phone should not falsely conflict
        upd_buyer = service.update_buyer_profile(
            buyer,
            BuyerProfileUpdate(city="Kolhapur", phone_number="   "),
        )
        assert upd_buyer.buyer_profile.city == "Kolhapur"


# ===========================================================================
# 3. File Storage Security, Streaming & Error Cleanup Tests (tmp_path only)
# ===========================================================================


class TestStorageSecurityAndErrorHandling:
    """Verify error paths, cleanup, size limits, and path traversal across all 5 storage services."""

    def test_chat_storage_formats_limits_cleanup_and_traversal(
        self, tmp_path: Path
    ) -> None:
        storage = ChatStorageService(upload_dir=str(tmp_path / "chat"))
        storage.max_size_bytes = 256

        # Valid document types (.txt, .pdf, .docx, .doc) and image (.webp)
        uri_txt, _, _, kind_txt = storage.save_upload(
            _make_upload("notes.txt", "text/plain", b"Hello Mandi")
        )
        assert kind_txt == "document"
        assert storage.get_file_path(uri_txt).is_file()

        uri_docx, _, _, _ = storage.save_upload(
            _make_upload(
                "contract.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                b"PK\x03\x04dummy-docx-zip",
            )
        )
        assert storage.get_file_path(uri_docx).is_file()

        uri_doc, _, _, _ = storage.save_upload(
            _make_upload("legacy.doc", "application/msword", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1abc")
        )
        assert storage.get_file_path(uri_doc).is_file()

        uri_webp, _, _, kind_img = storage.save_upload(
            _make_upload("lot.webp", "image/webp", _build_image_bytes("WEBP"))
        )
        assert kind_img == "image"
        assert storage.get_file_path(uri_webp).is_file()

        # Invalid text null-byte and invalid office signatures rejected (422)
        for bad_up in (
            _make_upload("bad.txt", "text/plain", b"abc\x00def"),
            _make_upload(
                "bad.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                b"NOT_PK_ZIP",
            ),
            _make_upload("bad.doc", "application/msword", b"NOT_OLE"),
            _make_upload("bad.webp", "image/webp", b"RIFF0000XXXX"),
            _make_upload("bad.exe", "application/octet-stream", b"MZ"),
        ):
            with pytest.raises(HTTPException) as exc:
                storage.save_upload(bad_up)
            assert exc.value.status_code == 422

        # Streaming size overflow (> 256 bytes across multiple chunks) deletes orphan file
        before_files = set(storage.upload_dir.iterdir())
        oversize = UploadFile(
            filename="big.txt",
            file=_MultiChunkStream(b"HEAD", b"X" * 150, repeat=3),
            headers=Headers({"content-type": "text/plain"}),
        )
        with pytest.raises(HTTPException) as exc_big:
            storage.save_upload(oversize)
        assert exc_big.value.status_code == 413
        assert set(storage.upload_dir.iterdir()) == before_files

        # Mid-stream OS read/write failure cleans up partial file cleanly
        failing = UploadFile(
            filename="iofail.txt",
            file=_FailingWriteFile(b"VALID_TEXT_HEADER"),
            headers=Headers({"content-type": "text/plain"}),
        )
        with pytest.raises(OSError):
            storage.save_upload(failing)
        assert set(storage.upload_dir.iterdir()) == before_files

        # Corrupt PNG fails Pillow verify and removes partial disk file
        with pytest.raises(HTTPException) as exc_corrupt:
            storage.save_upload(_make_upload("corrupt.png", "image/png", b"\x89PNG\r\n\x1a\nbad"))
        assert exc_corrupt.value.status_code == 422
        assert set(storage.upload_dir.iterdir()) == before_files

        # Path traversal & missing lookup checks
        with pytest.raises(HTTPException) as exc_trav:
            storage.get_file_path("chat/../../secret.txt")
        assert exc_trav.value.status_code == 400

        with pytest.raises(HTTPException) as exc_miss:
            storage.get_file_path("chat/does_not_exist.txt")
        assert exc_miss.value.status_code == 404

        # Safe deletion removes target file and tolerates traversal/missing URIs
        storage.delete_file(uri_txt)
        assert not (storage.upload_dir / Path(uri_txt).name).exists()
        storage.delete_file("chat/../../outside.txt")
        storage.delete_file("chat/missing.txt")

    def test_payment_storage_limits_cleanup_and_traversal(self, tmp_path: Path) -> None:
        storage = PaymentStorageService(upload_dir=str(tmp_path / "payments"))
        storage.max_size_bytes = 256

        # Empty upload and invalid ext/mime rejected with 400
        for bad_up in (
            _make_upload("empty.png", "image/png", b""),
            _make_upload("bad.txt", "text/plain", b"hello"),
            _make_upload("bad.png", "application/x-bad", b"\x89PNG\r\n\x1a\n123"),
            _make_upload("bad.pdf", "application/pdf", b"NOTPDF"),
        ):
            with pytest.raises(HTTPException) as exc:
                storage.save_proof(bad_up)
            assert exc.value.status_code == 400

        before_proofs = set(storage.proofs_dir.iterdir())
        oversize = UploadFile(
            filename="big.pdf",
            file=_MultiChunkStream(b"%PDF-1.4\n", b"A" * 150, repeat=3),
            headers=Headers({"content-type": "application/pdf"}),
        )
        with pytest.raises(HTTPException) as exc_big:
            storage.save_proof(oversize)
        assert exc_big.value.status_code == 413
        assert set(storage.proofs_dir.iterdir()) == before_proofs

        # Corrupt JPEG rejected by Pillow & cleaned up
        with pytest.raises(HTTPException) as exc_img:
            storage.save_evidence(_make_upload("bad.jpg", "image/jpeg", b"\xff\xd8\xffcorrupt"))
        assert exc_img.value.status_code == 400
        assert set(storage.evidence_dir.iterdir()) == set()

        # Valid save_evidence + traversal/missing + safe delete_file
        uri_ev, _, _ = storage.save_evidence(
            _make_upload("ev.png", "image/png", _build_image_bytes("PNG"))
        )
        assert storage.get_file_path(uri_ev).is_file()

        with pytest.raises(HTTPException) as exc_trav:
            storage.get_file_path("payments/../../escape.png")
        assert exc_trav.value.status_code == 400

        with pytest.raises(HTTPException) as exc_miss:
            storage.get_file_path("payments/evidence/nonexistent.png")
        assert exc_miss.value.status_code == 404

        storage.delete_file(uri_ev)
        assert not (storage.evidence_dir / Path(uri_ev).name).exists()
        storage.delete_file("payments/../../escape.png")

    def test_order_image_storage_limits_cleanup_and_traversal(self, tmp_path: Path) -> None:
        storage = OrderImageStorageService(upload_dir=str(tmp_path / "orders"))
        storage.max_size_bytes = 256

        for bad_up in (
            _make_upload("noext", "image/png", _build_image_bytes("PNG")),
            _make_upload("bad.gif", "image/png", _build_image_bytes("PNG")),
            _make_upload("bad.png", "text/plain", _build_image_bytes("PNG")),
            _make_upload("bad.webp", "image/webp", b"RIFF0000BAD!123456"),
        ):
            with pytest.raises(HTTPException) as exc:
                storage.save_image(bad_up)
            assert exc.value.status_code == 422

        oversize = UploadFile(
            filename="big.png",
            file=_MultiChunkStream(b"\x89PNG\r\n\x1a\n12345678", b"Z" * 160, repeat=3),
            headers=Headers({"content-type": "image/png"}),
        )
        with pytest.raises(HTTPException) as exc_big:
            storage.save_image(oversize)
        assert exc_big.value.status_code == 413
        assert list(storage.upload_dir.iterdir()) == []

        # OSError mid-stream cleans partial file cleanly
        failing = UploadFile(
            filename="iofail.png",
            file=_FailingWriteFile(b"\x89PNG\r\n\x1a\n12345678"),
            headers=Headers({"content-type": "image/png"}),
        )
        with pytest.raises(OSError):
            storage.save_image(failing)
        assert list(storage.upload_dir.iterdir()) == []

        storage.max_size_bytes = 4096
        uri, _, _ = storage.save_image(
            _make_upload("ok.jpg", "image/jpeg", _build_image_bytes("JPEG"))
        )
        assert storage.resolve_image_path(uri).is_file()

        with pytest.raises(HTTPException) as exc_trav:
            storage.resolve_image_path("orders/../../secret.jpg")
        assert exc_trav.value.status_code == 400

        with pytest.raises(HTTPException) as exc_miss:
            storage.resolve_image_path("orders/missing.jpg")
        assert exc_miss.value.status_code == 404

        storage.delete_image_file(uri)
        assert not (storage.upload_dir / Path(uri).name).exists()
        storage.delete_image_file("orders/../../secret.jpg")

    def test_listing_image_storage_fallback_cleanup_and_errors(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        primary_dir = tmp_path / "products"
        fallback_dir = tmp_path / "listings"
        fallback_dir.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(
            "app.listings.storage.get_settings",
            lambda: SimpleNamespace(
                product_images_dir=str(primary_dir),
                listing_images_dir=str(fallback_dir),
                max_product_image_size_bytes=256,
            ),
        )
        storage = ListingImageStorageService(upload_dir=str(primary_dir))

        for bad_up in (
            _make_upload("noext", "image/png", _build_image_bytes("PNG")),
            _make_upload("bad.bmp", "image/png", _build_image_bytes("PNG")),
            _make_upload("bad.png", "text/plain", _build_image_bytes("PNG")),
        ):
            with pytest.raises(HTTPException) as exc:
                storage.save_image(bad_up)
            assert exc.value.status_code == 422

        # 0-byte upload must clean up temporary 0-byte file and return 400
        with pytest.raises(HTTPException) as exc_empty:
            storage.save_image(_make_upload("empty.png", "image/png", b""))
        assert exc_empty.value.status_code == 400
        assert list(storage.upload_dir.iterdir()) == []

        # Streaming overflow (> 256 bytes) cleans up partial file
        oversize = UploadFile(
            filename="big.png",
            file=_MultiChunkStream(b"\x89PNG\r\n\x1a\n12345678", b"Z" * 160, repeat=3),
            headers=Headers({"content-type": "image/png"}),
        )
        with pytest.raises(HTTPException) as exc_big:
            storage.save_image(oversize)
        assert exc_big.value.status_code == 413
        assert list(storage.upload_dir.iterdir()) == []

        # Primary storage resolve & delete + fallback directory resolve & delete
        uri, _, _ = storage.save_image(
            _make_upload("crop.png", "image/png", _build_image_bytes("PNG"))
        )
        assert storage.resolve_path(uri).is_file()
        storage.delete_image_file(uri)
        assert not (primary_dir / Path(uri).name).exists()

        fb_file = fallback_dir / "legacy_lot.png"
        fb_file.write_bytes(_build_image_bytes("PNG"))
        assert storage.resolve_path("uploads/listings/legacy_lot.png") == fb_file.resolve()
        storage.delete_image_file("uploads/listings/legacy_lot.png")
        assert not fb_file.exists()

        with pytest.raises(HTTPException) as exc_miss:
            storage.resolve_path("uploads/listings/missing.png")
        assert exc_miss.value.status_code == 404

    def test_verification_storage_limits_signatures_and_cleanup(
        self, tmp_path: Path
    ) -> None:
        storage = DocumentStorageService(upload_dir=str(tmp_path / "verification"))
        storage.max_size_bytes = 256

        # Truncated (<4 bytes), bad PDF, bad PNG, bad WebP signatures -> 422
        for bad_up in (
            _make_upload("tiny.pdf", "application/pdf", b"%PD"),
            _make_upload("bad.pdf", "application/pdf", b"NOTPDF"),
            _make_upload("bad.png", "image/png", b"NOTPNG"),
            _make_upload("bad.webp", "image/webp", b"RIFF0000XXXX1234"),
        ):
            with pytest.raises(HTTPException) as exc:
                storage.save_upload(bad_up)
            assert exc.value.status_code == 422

        # Streaming overflow across multiple chunks removes partial disk file
        oversize = UploadFile(
            filename="big.pdf",
            file=_MultiChunkStream(b"%PDF-1.4\n", b"B" * 160, repeat=3),
            headers=Headers({"content-type": "application/pdf"}),
        )
        with pytest.raises(HTTPException) as exc_big:
            storage.save_upload(oversize)
        assert exc_big.value.status_code == 413
        assert list(storage.upload_dir.iterdir()) == []

        # OSError mid-stream removes partial file cleanly
        failing = UploadFile(
            filename="iofail.pdf",
            file=_FailingWriteFile(b"%PDF-1.4\n"),
            headers=Headers({"content-type": "application/pdf"}),
        )
        with pytest.raises(OSError):
            storage.save_upload(failing)
        assert list(storage.upload_dir.iterdir()) == []

        # Valid upload, missing lookup, traversal check, and safe delete
        uri, _, _ = storage.save_upload(
            _make_upload("id_card.webp", "image/webp", _build_image_bytes("WEBP"))
        )
        assert storage.get_file_path(uri).is_file()

        with pytest.raises(HTTPException) as exc_trav:
            storage.get_file_path("verification/../../etc/passwd")
        assert exc_trav.value.status_code == 400

        with pytest.raises(HTTPException) as exc_miss:
            storage.get_file_path("verification/missing.pdf")
        assert exc_miss.value.status_code == 404

        storage.delete_file("verification/../../outside.pdf")
        storage.delete_file(uri)
        assert not (storage.upload_dir / Path(uri).name).exists()

    def test_chat_storage_utf8_and_latin1_null_byte_rejection_returns_422(
        self, tmp_path: Path
    ) -> None:
        """Regression test: null bytes in UTF-8 or Latin-1 text uploads must raise 422, not 500."""
        storage = ChatStorageService(upload_dir=str(tmp_path / "chat_text"))

        # Valid latin-1 CSV text is permitted
        uri, _, _, kind = storage.save_upload(
            _make_upload("ledger.csv", "text/csv", "caf\xe9,100\n".encode("latin-1"))
        )
        assert kind == "document"
        assert storage.get_file_path(uri).is_file()

        # Both UTF-8 and non-UTF8 payloads containing NUL bytes must fail cleanly with HTTP 422
        for payload in (b"valid prefix\x00binary", b"\xff\xfe\x00\x00utf16bom"):
            with pytest.raises(HTTPException) as exc:
                storage.save_upload(_make_upload("bad.txt", "text/plain", payload))
            assert exc.value.status_code == 422
            assert "binary data" in exc.value.detail.lower()
