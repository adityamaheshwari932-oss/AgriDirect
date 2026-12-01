# AgriDirect — Phase B2-C1 Implementation & Verification Report

**Branch:** `fix/stabilization-phase-1`  
**HEAD Commit:** `0e1a0a37babc6ca3ee95883a702629b872a6ab17` (uncommitted working-tree changes; nothing staged, committed, or pushed)  
**Isolated PostgreSQL Target Verified:** `agridirect_module3_test` (`agridirect_db` never accessed or modified)

---

## 1. Executive Summary & Classification

This report covers **only** the four scoped **Phase B2-C1** findings (`SEC-005`, `SEC-006`, `SEC-009`, `FUNC-007`). Out-of-scope B2-C2/B2-C3 items, Docker runtime verification, code coverage targets, and pre-existing unrelated modifications (including `tests/test_postgres_module8.py`, `tests/test_postgres_module9.py`, and pre-existing reports) were left untouched.

| Finding ID | Scope | Classification | Primary Evidence |
|---|---|---|---|
| `SEC-005` | KYC/verification Pillow validation (no global `Image.MAX_IMAGE_PIXELS` mutation) & `is_relative_to` storage containment | **PASS** | `backend/app/verification/storage.py`; `tests/test_b2_c1_remediation.py`; `tests/test_verification_api.py`; `tests/test_transporter_verification.py` |
| `SEC-006` | Parent-row `FOR UPDATE` serialization for upload caps on PostgreSQL + missing chat/payment attachment limits | **PASS** (PostgreSQL) | `backend/app/core/config.py`; `verification/`, `listings/`, `orders/`, `chat/`, `payments/` services & repos; `tests/test_postgres_b2_concurrency.py` |
| `SEC-009` | Conversation-party and order-party consistency in `ChatService.send_message` | **PASS** | `backend/app/chat/service.py` (`_validate_order_for_conversation`); `tests/test_b2_c1_remediation.py` |
| `FUNC-007` | Order amendment inventory clamping & cancellation/amendment listing lifecycle guards | **PASS** | `backend/app/orders/service.py` (`_restore_listing_inventory`); `tests/test_b2_c1_remediation.py` |

---

## 2. Finding-by-Finding Remediation Details

### `SEC-005` — Hardened KYC Image Validation & Storage Path Containment
- **Implementation (`backend/app/verification/storage.py`):**
  - Added `PILLOW_FORMAT_BY_EXTENSION`, `MAX_IMAGE_DIMENSION = 8000`, `MAX_IMAGE_PIXELS = 25_000_000`, and `validate_kyc_image_content(file_path, ext)`.
  - Enforces positive dimensions, `width <= 8000`, `height <= 8000`, `width * height <= 25_000_000`, decoded `img.format` matching the claimed extension, `img.verify()`, and full pixel load via reopened `img_check.load()`.
  - Catches `Image.DecompressionBombError`, `UnidentifiedImageError`, `OSError`, and `ValueError` and raises HTTP `422` cleanly (`raise ... from exc`) with temporary file cleanup on failure, **without** mutating global `PIL.Image.MAX_IMAGE_PIXELS`.
  - Replaced `str.startswith` path prefix checks in `DocumentStorageService.save_upload` and `DocumentStorageService.get_file_path` with `Path.is_relative_to(self.upload_dir)`.
- **Test Fixture Alignment:**
  - Updated truncated fake image byte stubs in `backend/tests/test_verification_api.py` (`_valid_image_bytes(fmt)` generating 1x1 Pillow PNG/JPEG/WebP payloads) and `backend/tests/test_transporter_verification.py` (`sample_jpeg_content()` generating a valid 1x1 Pillow JPEG) without weakening assertions.

### `SEC-006` — Concurrency-Safe Upload Caps (PostgreSQL `FOR UPDATE`) & Chat/Payment Limits
- **Configuration (`backend/app/core/config.py`):**
  - Added `max_order_images = 10`, `max_chat_attachments_per_message = 5`, `max_chat_attachments_per_conversation = 50`, `max_chat_attachments_per_user = 200`, `max_payment_proofs_per_order = 20`, and `max_payment_complaints_per_payment = 5`.
- **Canonical Lock Ordering & Parent Row Locking:**
  - **Verification (`backend/app/verification/repository.py`, `backend/app/verification/service.py`):** Added `lock_user` (`with_for_update(of=User)`) and `for_update: bool = False` on `get_pending_submission_by_user`. Enforced canonical `User -> VerificationSubmission` lock order across `submit_application`, `upload_document`, `delete_my_document`, `admin_approve_submission`, and `admin_reject_submission`, re-checking `verification_status` and document caps under lock before writing files.
  - **Listings (`backend/app/listings/service.py`):** Enabled `for_update=True` in `_get_owned_listing(...)` (Tier 3 `ProduceListing` lock) on `upload_listing_image`, `upload_listing_images`, `delete_listing_image`, and `set_primary_image`.
  - **Orders (`backend/app/orders/service.py`):** Acquired `Order` `FOR UPDATE` lock via `self.repo.get_by_id(order_id, for_update=True)` in `upload_order_images` prior to enforcing `max_order_images`.
  - **Chat (`backend/app/chat/repository.py`, `backend/app/chat/service.py`):** Added `lock_user`, `for_update` on `get_conversation_by_id` and `get_message_by_id`, plus `count_attachments_for_message`, `count_attachments_for_conversation`, and `count_attachments_for_user`. Enforced canonical `User -> Conversation -> Message` `FOR UPDATE` locks and pre-write `_enforce_attachment_limits` in `upload_attachment_for_message` and `send_message_with_attachment`.
  - **Payments (`backend/app/payments/repository.py`, `backend/app/payments/service.py`):** Added `count_proofs_for_order` and `count_complaints_for_payment`. Enforced `max_payment_proofs_per_order` under the `Order` (Tier 2) `FOR UPDATE` lock in `record_payment` and `max_payment_complaints_per_payment` under `Order -> PaymentRecord` locks in `file_payment_complaint` before disk persistence.

### `SEC-009` — Conversation & Order Party Consistency in `ChatService`
- **Implementation (`backend/app/chat/service.py`):**
  - Extracted `_validate_order_for_conversation(order_id, conv, current_user)` enforcing `{order.farmer_id, order.buyer_id} == {conv.farmer_id, conv.buyer_id}` consistently across both `send_message` and `send_message_with_attachment` (returning HTTP `404` when an `order_id` belongs to different counterparties).

### `FUNC-007` — Order Amendment Inventory Restoration & Listing Lifecycle Guards
- **Implementation (`backend/app/orders/service.py`):**
  - Extracted shared `_restore_listing_inventory(...)` across `cancel_order` and `accept_amendment` (quantity decrease).
  - Clamps restored inventory to `max(0, listing.initial_quantity - listing.available_quantity)` and records the exact clamped delta in `InventoryAdjustment`.
  - Prevents unintended reactivation of `is_deleted`, expired (`_ensure_tz_aware(listing.expires_at) <= now_utc`), `STATUS_DRAFT`, or `STATUS_EXPIRED` listings during both cancellation and amendment quantity reductions.

---

## 3. Verification Results

All checks below were executed after the final code edit:

1. **Ruff Lint (`--select F,E9,B` on clean B2-C1 modules & tests):**
   - Command: `.venv\Scripts\python.exe -m ruff check --select F,E9,B app/verification/storage.py app/verification/repository.py app/verification/service.py app/core/config.py tests/test_b2_c1_remediation.py tests/test_postgres_b2_concurrency.py`
   - Result: `All checks passed!` (exit code `0`)
2. **Python Bytecode Compilation:**
   - Command: `.venv\Scripts\python.exe -m compileall -q app tests`
   - Result: Exit code `0`
3. **Alembic Configuration Tests:**
   - Command: `.venv\Scripts\python.exe -m pytest tests/test_alembic_config.py --tb=short`
   - Result: **9 passed in 1.32s** (exit code `0`)
4. **Full Backend SQLite / API Test Suite:**
   - Command: `.venv\Scripts\python.exe -m pytest --ignore=tests/test_alembic_config.py --ignore-glob=tests/test_postgres_*.py --tb=short`
   - Result: **930 passed, 1 warning in 95.03s** (exit code `0`)
   - Note on warning: `tests/test_product_images_api.py::TestImageContentValidationAndSecurity::test_val_08_decompression_bomb_protection` emitted Pillow `DecompressionBombWarning` (`30000000 pixels exceeds limit of 25000000 pixels`) from pre-existing `app/listings/storage.py`.
5. **Isolated PostgreSQL Concurrency Suite (`agridirect_module3_test`):**
   - Verified `PG_TEST_DB_URL` -> `VERIFIED_PG_DB=agridirect_module3_test`
   - Command: `.venv\Scripts\python.exe -m pytest tests/test_postgres_b2_concurrency.py --tb=short`
   - Result: **6 passed in 12.18s** (exit code `0`), including:
     - `test_pg_concurrent_verification_document_cap_serialization`
     - `test_pg_concurrent_listing_and_order_image_caps_serialization`
     - `test_pg_concurrent_chat_and_payment_attachment_caps_serialization`
6. **Full Isolated PostgreSQL Test Suite (`tests/test_postgres_*.py` on `agridirect_module3_test`):**
   - Verified `PG_TEST_DB_URL` -> `VERIFIED_PG_DB=agridirect_module3_test`
   - Result: **87 passed, 1 failed in 84.79s** (exit code `1`)
   - Exact failure: `tests/test_postgres_module9.py::test_postgres_demand_summary_permanent_fulfillment` (line 407, `Decimal(str(concluded["audited_approved_fulfillment_quantity"]))` — pre-existing `SEC-007` single-buyer suppression test conflict preserved untouched per B2-C1 preservation rules).
7. **Targeted B2-C1 Regression Run:**
   - Command: `.venv\Scripts\python.exe -m pytest tests/test_b2_c1_remediation.py tests/test_verification_api.py tests/test_transporter_verification.py tests/test_postgres_b2_concurrency.py --tb=short`
   - Result: **56 passed in 14.69s** (exit code `0`)

---

## 4. Files Modified or Added in B2-C1

### Production Code
- `backend/app/core/config.py`
- `backend/app/verification/storage.py`
- `backend/app/verification/repository.py`
- `backend/app/verification/service.py`
- `backend/app/listings/service.py`
- `backend/app/orders/service.py`
- `backend/app/chat/repository.py`
- `backend/app/chat/service.py`
- `backend/app/payments/repository.py`
- `backend/app/payments/service.py`

### Test Code & Report
- `backend/tests/test_b2_c1_remediation.py` (new)
- `backend/tests/test_postgres_b2_concurrency.py` (extended with 3 multi-threaded PG upload cap concurrency tests)
- `backend/tests/test_verification_api.py` (replaced fake stub image bytes with 1x1 Pillow image bytes)
- `backend/tests/test_transporter_verification.py` (replaced truncated JPEG stub in `sample_jpeg_content()` with 1x1 Pillow JPEG bytes)
- `AGRIDIRECT_PHASE_B2_C1_IMPLEMENTATION_REPORT.md` (new)

---

## 5. Git State & Remaining Limitations

- **Git State:** On `fix/stabilization-phase-1` (`0e1a0a37babc6ca3ee95883a702629b872a6ab17`). `git diff --cached --stat` is empty (zero files staged, committed, or pushed). Pre-existing modifications in `tests/test_postgres_module8.py`, `tests/test_postgres_module9.py`, and pre-existing reports/files remain preserved.
- **SQLite Concurrency Limitation:** SQLite ignores `SELECT ... FOR UPDATE` (`with_for_update`), only acquiring database write locks when DML executes. Row-level serialization of pre-write upload counts strictly prevents concurrent cap races on PostgreSQL, not SQLite.
- **Out-of-Scope Global `Image.MAX_IMAGE_PIXELS` Usage:** While `SEC-005` KYC validation in `backend/app/verification/storage.py` does not mutate global `Image.MAX_IMAGE_PIXELS`, pre-existing modules outside `SEC-005` (`app/listings/storage.py:38`, `app/chat/storage.py:275`, `app/payments/storage.py:203`) still assign global `Image.MAX_IMAGE_PIXELS` and were left untouched as out of B2-C1 scope.
- **Out-of-Scope Pre-Existing Issues Preserved:** Pre-existing untouched unused imports/B904 warnings in older lines of `chat/service.py`, `listings/service.py`, `orders/service.py`, `payments/repository.py`, and `payments/service.py` were not modified; `test_postgres_module9.py::test_postgres_demand_summary_permanent_fulfillment` (`SEC-007` conflict), frontend `OrderDetailModal.tsx`, `DB-003`/`DB-004`, Docker, and quantitative coverage checks remain outside B2-C1.
