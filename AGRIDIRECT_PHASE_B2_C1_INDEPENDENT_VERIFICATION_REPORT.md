# AgriDirect — Phase B2-C1 Independent Verification Report

**Audit Mode:** Strictly Read-Only Independent Verification  
**Scope:** ONLY `SEC-005`, `SEC-006`, `SEC-009`, `FUNC-007` (Phase B2-C2, B2-C3, Docker, and coverage excluded)  
**Branch / HEAD:** `fix/stabilization-phase-1` @ `0e1a0a37babc6ca3ee95883a702629b872a6ab17`  
**Effective PostgreSQL Test URL Verified:** `postgresql+psycopg://agridirect_app:***@localhost:5432/agridirect_module3_test` (`VERIFIED_PG_DB=agridirect_module3_test`)  
**Development Database (`agridirect_db`):** **NEVER ACCESSED**

---

## 1. Executive Verdict

**Overall B2-C1 Verdict: `PASS`**

All four scoped **Phase B2-C1** findings (`SEC-005`, `SEC-006`, `SEC-009`, `FUNC-007`) are **`VERIFIED RESOLVED`** by independent inspection of source code, Git diffs, regression test suites, and isolated test execution across SQLite/ASGI (`255 passed`) and real PostgreSQL (`25 passed` across multi-threaded concurrency and Module 4 order lifecycle tests on `agridirect_module3_test`).

*(Note: This `PASS` applies strictly to the scoped B2-C1 remediation; previously reported B2-C2/B2-C3 items such as `DB-003`, `DB-004`, `INT-002`, `TEST-001`, `INFRA-002`, and the preserved pre-existing `tests/test_postgres_module9.py:407` contract conflict remain outside B2-C1 scope.)*

| Finding ID | Scope | Independent Verdict | Key Verification Evidence |
|---|---|---|---|
| `SEC-005` | KYC image validation & storage-path security | **VERIFIED RESOLVED** | `backend/app/verification/storage.py:37-141,196-292`; `tests/test_b2_c1_remediation.py:217-247`; `tests/test_verification_api.py`; `tests/test_transporter_verification.py` |
| `SEC-006` | Race-safe upload count limits & chat/payment attachment limits | **VERIFIED RESOLVED** | `backend/app/core/config.py`; `verification/`, `listings/`, `orders/`, `chat/`, `payments/` repos & services; `tests/test_postgres_b2_concurrency.py:368-620` |
| `SEC-009` | Conversation/order participant authorization | **VERIFIED RESOLVED** | `backend/app/chat/service.py:400-415,474,593`; `tests/test_b2_c1_remediation.py:425-454`; `tests/test_chat_api.py` |
| `FUNC-007` | Amendment inventory restoration & cancellation/listing lifecycle | **VERIFIED RESOLVED** | `backend/app/orders/service.py:715-762,879-887,1273-1282`; `tests/test_b2_c1_remediation.py:456-550`; `tests/test_postgres_module4.py` |

---

## 2. Independent Finding Verification

### `SEC-005` — KYC Image Validation & Storage-Path Security
- **Verdict:** **`VERIFIED RESOLVED`**
- **Code & Diff Evidence:**
  - `backend/app/verification/storage.py`:
    - Lines 30–96 (`FORMAT_MIME_BY_EXTENSION`, `validate_file_signature`): enforces strict `(extension, Content-Type, binary magic bytes)` agreement for `.pdf`, `.jpg`/`.jpeg`, `.png`, and `.webp`.
    - Lines 37–44 & 98–141 (`validate_kyc_image_content`): checks `img.width > 0 and img.height > 0`, `img.width <= MAX_IMAGE_DIMENSION (8000)`, `img.height <= MAX_IMAGE_DIMENSION (8000)`, `(img.width * img.height) <= MAX_IMAGE_PIXELS (25_000_000)`, `(img.format or "").upper() == expected_fmt`, `img.verify()`, and full pixel decompression via reopened `img_check.load()`. Maps `Image.DecompressionBombError`, `UnidentifiedImageError`, `OSError`, and `ValueError` cleanly to HTTP `422` (`raise ... from exc`), deletes partial/invalid files on exception (`L235-L238`), and does **not** mutate global `PIL.Image.MAX_IMAGE_PIXELS`.
    - Lines 196–210, 260–292 (`save_upload`, `get_file_path`, `delete_file`): all three methods resolve paths and enforce `Path.is_relative_to(self.upload_dir)`, rejecting `..` traversal attempts with HTTP `400`.
- **Regression Test Inspection:**
  - `backend/tests/test_b2_c1_remediation.py:217-247` verifies corrupt PNG rejection + disk cleanup, `.png`-as-`.jpg` format mismatch (`422`), `MAX_IMAGE_PIXELS` enforcement without mutating `Image.MAX_IMAGE_PIXELS`, and `verification/../../secrets.txt` traversal rejection (`400`).
  - `git diff` on `backend/tests/test_verification_api.py` (`_valid_image_bytes`) and `backend/tests/test_transporter_verification.py` (`sample_jpeg_content`) confirms only truncated dummy image stubs were replaced with valid 1x1 Pillow payloads; zero assertions were weakened.
- **Out-of-Scope Note:** Pre-existing modules outside KYC scope (`app/listings/storage.py:38`, `app/chat/storage.py:275`, `app/payments/storage.py:203`) still assign global `Image.MAX_IMAGE_PIXELS` (emitting a pre-existing `DecompressionBombWarning` in `test_product_images_api.py`).

### `SEC-006` — Race-Safe Upload Count Limits & Chat/Payment Attachment Limits
- **Verdict:** **`VERIFIED RESOLVED`** (PostgreSQL serialized; SQLite row-lock limitation noted)
- **Code & Diff Evidence:**
  - `backend/app/core/config.py`: configures `max_order_images = 10`, `max_chat_attachments_per_message = 5`, `max_chat_attachments_per_conversation = 50`, `max_chat_attachments_per_user = 200`, `max_payment_proofs_per_order = 20`, and `max_payment_complaints_per_payment = 5`.
  - **Verification (`backend/app/verification/{repository,service}.py`):** `lock_user` (`with_for_update(of=User)`) + `get_pending_submission_by_user(..., for_update=True)` + `get_by_id_for_update` enforce canonical `User -> VerificationSubmission` lock ordering across `submit_application`, `upload_document`, `delete_my_document`, `admin_approve_submission`, and `admin_reject_submission`. Document counts (`count_documents_for_user`, `count_documents_for_submission`) and `verification_status` are verified under lock before writing files.
  - **Listings (`backend/app/listings/service.py:502,543,652,683`):** `_get_owned_listing(..., for_update=True)` acquires `ProduceListing` `FOR UPDATE` prior to checking `count_listing_images` in both single and batch uploads (`upload_listing_image`, `upload_listing_images`) as well as delete/primary updates.
  - **Orders (`backend/app/orders/service.py:582-602`):** `upload_order_images` acquires `Order` `FOR UPDATE` via `self.repo.get_by_id(order_id, for_update=True)` prior to checking `len(existing_images) + len(upload_files) > max_order_images`.
  - **Chat (`backend/app/chat/{repository,service}.py`):** `upload_attachment_for_message` (L530–556) and `send_message_with_attachment` (L585–605) lock in canonical `User -> Conversation -> Message` order before calling `_enforce_attachment_limits` (`per_user`, `per_conversation`, `per_message`) and persisting files.
  - **Payments (`backend/app/payments/{repository,service}.py`):** `record_payment` checks `count_proofs_for_order(order.id) >= max_proofs` under the `Order` (Tier 2) `FOR UPDATE` lock (`L95-L101,L168-L177`); `file_payment_complaint` checks `count_complaints_for_payment(payment.id) >= max_complaints` under `Order (Tier 2) -> PaymentRecord (Tier 6)` locks (`L366-L398`) before saving evidence.
  - **Lock Hierarchy Check:** An audit of all `with_for_update` / `for_update` / `lock_*` call sites across all five modules found no lock-ordering inversions.
- **Test & PG Concurrency Evidence:**
  - `test_sec006_chat_and_payment_limits_enforced_before_disk_write` and `test_sec006_upload_paths_acquire_parent_locks_in_unit_services` (`tests/test_b2_c1_remediation.py:249-423`).
  - `test_pg_concurrent_verification_document_cap_serialization`, `test_pg_concurrent_listing_and_order_image_caps_serialization`, and `test_pg_concurrent_chat_and_payment_attachment_caps_serialization` (`tests/test_postgres_b2_concurrency.py:368-620`) executed against `agridirect_module3_test`, proving barrier-synchronized threads serialize at the cap cleanly without over-persisting rows.
- **Database Concurrency Note:** SQLite does not support `SELECT ... FOR UPDATE`; pre-write count serialization protects PostgreSQL deployments rather than SQLite.

### `SEC-009` — Conversation/Order Participant Authorization
- **Verdict:** **`VERIFIED RESOLVED`**
- **Code & Diff Evidence:**
  - `backend/app/chat/service.py:400-415` (`_validate_order_for_conversation`): checks `order is not None`, `current_user.id in (order.farmer_id, order.buyer_id)`, and `{order.farmer_id, order.buyer_id} == {conv.farmer_id, conv.buyer_id}`, raising HTTP `404` otherwise.
  - Called in both `ChatService.send_message` (L474) and `ChatService.send_message_with_attachment` (L593).
- **Regression Test Evidence:**
  - `test_sec009_send_message_enforces_order_counterparties_match_conversation` (`tests/test_b2_c1_remediation.py:425-454`) confirms an `order_id` involving the same farmer with a different buyer is rejected (`404`), while a matching-counterparty `order_id` succeeds (`201`).

### `FUNC-007` — Amendment Inventory Restoration & Cancellation / Listing Lifecycle
- **Verdict:** **`VERIFIED RESOLVED`**
- **Code & Diff Evidence:**
  - `backend/app/orders/service.py:715-762` (`_restore_listing_inventory`), invoked by both `cancel_order` (`L879-L887`) and quantity-decrease `accept_amendment` (`L1273-L1282`):
    - Clamps restored inventory to `max(Decimal("0.000"), listing.initial_quantity - listing.available_quantity)` and records the exact clamped delta in `InventoryAdjustment`.
    - Sets `is_listing_alive = not listing.is_deleted and _ensure_tz_aware(listing.expires_at) > now_utc and listing.status not in (STATUS_DRAFT, STATUS_EXPIRED)`, preventing reactivation of soft-deleted, expired, `STATUS_DRAFT`, or `STATUS_EXPIRED` listings during both cancellations and quantity-reduction amendments.
- **Regression Test Evidence:**
  - `test_func007_amendment_clamping_non_revival_and_cancel_draft_protection` (`tests/test_b2_c1_remediation.py:456-550`) covers clamped `accept_amendment` restitution, non-revival of `is_deleted=True` and expired `STATUS_CLOSED` listings, and `STATUS_DRAFT` preservation on `cancel_order`.
  - Isolated PostgreSQL Module 4 suite (`tests/test_postgres_module4.py`) passed `19/19`.

---

## 3. Independently Executed Tests & Database Target

All test runs below were executed strictly read-only against isolated SQLite or verified `agridirect_module3_test`:

| Check | Command | Database Target | Result | Passed | Failed | Exit Code |
|---|---|---|---|---:|---:|---:|
| **Relevant SQLite / ASGI Suite** | `.venv\Scripts\python.exe -m pytest tests/test_b2_c1_remediation.py tests/test_verification_api.py tests/test_transporter_verification.py tests/test_chat_api.py tests/test_payments_api.py tests/test_orders_api.py tests/test_listings_api.py tests/test_product_images_api.py tests/test_b2_batch1_security.py tests/test_b2_batch2_uploads_and_analytics.py tests/test_b2_batch3_commerce.py tests/test_b2_unit_mocked_repos.py tests/test_b2_async_client_api.py --tb=short` | In-memory isolated SQLite | **PASS** *(1 pre-existing PIL warning in `test_product_images_api.py`)* | 255 | 0 | `0` |
| **PostgreSQL URL Verification + PG Concurrency & Module 4** | Verified `PG_TEST_DB_URL` -> `VERIFIED_PG_DB=agridirect_module3_test`; `.venv\Scripts\python.exe -m pytest tests/test_postgres_b2_concurrency.py tests/test_postgres_module4.py --tb=short` | Isolated PostgreSQL `agridirect_module3_test` | **PASS** | 25 | 0 | `0` |
| **Ruff (`--select F,E9,B` on new/clean B2-C1 files)** | `.venv\Scripts\python.exe -m ruff check --select F,E9,B app/verification/storage.py app/verification/repository.py app/verification/service.py app/core/config.py tests/test_b2_c1_remediation.py tests/test_postgres_b2_concurrency.py` | N/A | **PASS** (`All checks passed!`) | — | 0 | `0` |

---

## 4. Git State & Preservation Check

- **Branch:** `fix/stabilization-phase-1`
- **HEAD:** `0e1a0a37babc6ca3ee95883a702629b872a6ab17`
- **Staged Changes (`git diff --cached --stat`):** **None** (`0` staged files; nothing committed or pushed).
- **Working-Tree Diff (`git diff --stat`):** `90` modified tracked files (`2259 insertions(+), 462 deletions(-)`).
- **Preservation Confirmed:** `backend/tests/test_postgres_module8.py`, `backend/tests/test_postgres_module9.py`, `AGRIDIRECT_PHASE_B1_GITHUB_SYNC_REPORT.md`, prior B2 reports, and both pre-existing anomalous root files remain intact and unmodified by this verification.
- **Only Artifact Added by This Verification:** `AGRIDIRECT_PHASE_B2_C1_INDEPENDENT_VERIFICATION_REPORT.md`.
