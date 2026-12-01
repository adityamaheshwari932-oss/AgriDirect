# AgriDirect — Phase B2-C2 Implementation & Verification Report

**Branch:** `fix/stabilization-phase-1`  
**HEAD Commit:** `0e1a0a37babc6ca3ee95883a702629b872a6ab17` (uncommitted working-tree changes; `0` staged files, nothing committed or pushed)  
**Precondition Confirmed:** Phase B2-C1 verified `PASS` in `AGRIDIRECT_PHASE_B2_C1_INDEPENDENT_VERIFICATION_REPORT.md` (zero unresolved B2-C1 dependencies affecting B2-C2)  
**Isolated PostgreSQL Target Verified:** `agridirect_module3_test` (migrated via `pg_test_utils` cleanly to Alembic head `g8b9c0d1e2f3`; `agridirect_db` never accessed or modified)

---

## 1. Executive Summary & Classification

This phase implemented **only** the three scoped **Phase B2-C2** findings (`DB-003`, `DB-004`, `INT-002`). Phase B2-C3 (coverage/Docker), pre-existing modifications (`test_postgres_module8.py`, `test_postgres_module9.py`, prior reports), and all pre-existing root files were preserved untouched.

| Finding ID | Scope | Classification | Primary Evidence |
|---|---|---|---|
| `DB-003` | Notification `commit` + post-commit email dispatch & offer/order transport overlap/single-approval constraints | **PASS** | `backend/app/notifications/service.py`; `backend/app/models/transporter_connection.py`; `backend/app/transporters/{repository,service}.py`; `backend/app/offers/service.py`; `g8b9c0d1e2f3`; `tests/test_b2_c2_remediation.py`; `tests/test_postgres_b2_c2_concurrency.py` |
| `DB-004` | SQLite/PostgreSQL partial-index parity, `requirement_approval.py` & `Message.order_id` FK parity, and collision-safe B2 downgrade | **PASS** | `backend/app/models/requirement_approval.py`; `backend/app/models/chat.py`; `f7a8b9c0d1e2`; `g8b9c0d1e2f3`; `tests/test_b2_c2_remediation.py`; `tests/test_alembic_config.py`; `tests/test_b2_batch4_db_and_alembic.py` |
| `INT-002` | Transporter `OrderDetailModal` commercial hiding & transport-status controls, `OrdersPage` labels, `ProfilePage` `experience_years` + null clearing | **PASS** | `frontend/src/components/orders/OrderDetailModal.tsx`; `frontend/src/pages/OrdersPage.tsx`; `frontend/src/pages/ProfilePage.tsx`; `frontend/src/types/transporter.ts`; 23 locales + manifest; `frontend/src/b2-c2-integration.test.tsx`; `npx vitest run`; `npm run test:e2e` |

---

## 2. Finding-by-Finding Remediation Details

### `DB-003` — Notification Transaction Handling & Transporter-Request Overlap Constraints
1. **Transactional Notification Helpers & Post-Commit Email Side Effects (`backend/app/notifications/service.py`):**
   - Added keyword-only `*, commit: bool = True` to all 9 `notify_*` domain helpers (`notify_verification_status_change`, `notify_offer_received`, `notify_counter_offer_received`, `notify_offer_accepted`, `notify_offer_rejected`, `notify_order_status_change`, `notify_amendment_proposed`, `notify_payment_recorded`, `notify_payment_acknowledged`), plus optional `reference_id` on `notify_verification_status_change`, forwarding `commit=commit` cleanly to `create_notification`.
   - Deferred `send_email_notification` execution behind SQLAlchemy `after_commit` / `after_rollback` session listeners (`_register_session_email_hooks`): emails queued during `commit=False` operations dispatch **only after** the caller's `db.commit()` succeeds and are automatically discarded on `db.rollback()`. For non-`Session` mocks with `commit=True`, email runs only after `db.commit()` returns.
2. **Offer/Order Transporter Request Overlap & Single Bilaterally Approved Provider (`models/transporter_connection.py`, `transporters/{repository,service}.py`, `offers/service.py`, `g8b9c0d1e2f3`):**
   - Preserved canonical `Offer (Tier 1) -> Order (Tier 2)` lock order across `TransporterService.create_connection_request`: when `order_id` is passed without `offer_id`, peeks `order.source_offer_id` to lock `Offer` first; when `offer_id` is passed without `order_id`, locks any linked `Order` (`lock_order_by_source_offer_id`) second; and populates both `offer_id` and `order_id` consistently on offer-linked orders.
   - Added `find_approved_request_for_deal` and updated `find_existing_pending_request` in `TransporterRepository` so pre-acceptance offer requests and post-acceptance order requests cannot overlap (`409 Conflict`), and multiple `counterparty_approved`/`approved` requests on the same offer or order are rejected (`409 Conflict`).
   - Updated `OfferService.accept_offer` to link active/approved `TransportConnectionRequest` rows (`offer_id == offer.id, order_id IS NULL`) onto the newly instantiated `Order` (`req.order_id = order.id`) and carry forward bilateral approval (`order.transporter_id`, `order.transport_status = "assigned"`) if the offer request had already completed counterparty approval.
   - Enforced at the database level in both PostgreSQL and SQLite via Alembic revision `g8b9c0d1e2f3` (`uq_transport_req_offer_transporter_active` across all `offer_id IS NOT NULL` active/approved statuses, `uq_transport_req_offer_single_approved`, and `uq_transport_req_order_single_approved`).

### `DB-004` — SQLite / PostgreSQL Model & Migration Parity
1. **ORM Metadata Parity (`backend/app/models/requirement_approval.py`, `backend/app/models/chat.py`):**
   - Removed redundant `index=True` on `RequirementFulfillmentApproval.{requirement_id, order_id, reviewed_by_user_id}` and added missing `sqlite_where` clauses on `idx_req_approvals_buyer_pending` (`status = 'pending'`) and `idx_req_approvals_reviewed_by` (`reviewed_by_user_id IS NOT NULL`) to match `d4e5f6a1b2c3`.
   - Fixed `Message.order_id` foreign-key constraint name in `backend/app/models/chat.py` from duplicate `"fk_conversations_order_id"` to `"fk_messages_order_id"` (matching `f6a1b2c3d4e5`).
2. **Reversible Collision-Safe B2 Downgrade (`f7a8b9c0d1e2` & `g8b9c0d1e2f3`):**
   - Updated `f7a8b9c0d1e2_phase_b2_constraints_and_idempotency.py:downgrade()` to inspect `orders.idempotency_key` for cross-buyer duplicates before recreating `idx_orders_idempotency_key`: restores `unique=True` when no collisions exist, or creates `unique=False` with a logged warning when cross-buyer duplicates exist so **zero existing orders or keys are destroyed** and downgrade/re-upgrade succeeds reversibly.
   - Added linear forward revision `g8b9c0d1e2f3_phase_b2_c2_db_constraints_and_parity.py` (`Revises: f7a8b9c0d1e2`) without rewriting existing migration history.

### `INT-002` — Transporter Frontend Integration & Role-Specific Order Detail Behavior
1. **Role-Gated `OrderDetailModal` & Transporter Controls (`frontend/src/components/orders/OrderDetailModal.tsx`):**
   - Skips buyer/farmer-only `ordersApi.listAmendments(orderId)` and `paymentsApi.getOrderPaymentSummary(orderId)` calls when `user.role === "transporter"` (eliminating 404 requests on modal open).
   - Hides buyer/farmer commercial UI (`+ Record Payment`, `Payment History`, `+ Propose Amendment`, `Cancel Order`, `Confirm Order`, `Rate Deal`, `Audit Ledger`, `Trade Slip` / `Print Slip`, `Message Counterparty`, `Report`, `DealTransportSection`, and participant delivery controls) from transporter viewers without relaxing any backend authorization.
   - Added **Transporter Dispatch & Transit Controls** for the assigned transporter (`user.role === "transporter" && order.transporter_id === user.id`), wired to `transportersApi.coordinateOrderTransport` (`PATCH /api/v1/orders/{id}/transport-coordination`), exposing valid backend transitions (`Mark In Transit`, `Mark Physically Delivered`, `Cancel Transport`, dispatch note updates) gated on `verified` standing and non-terminal order/transport status.
2. **Transporter Labels (`frontend/src/pages/OrdersPage.tsx`):**
   - Replaced `"Verified Producer"` labels for transporter viewers in desktop and mobile views with `"Farmer ↔ Buyer Hauling"` + `Transit Status` badges (`Assigned`, `In Transit`, `Delivered`, `Cancelled`) and transporter-specific subtitles/empty states.
3. **Transporter Profile `experience_years` & Nullable Field Clearing (`frontend/src/pages/ProfilePage.tsx`, `frontend/src/types/transporter.ts`):**
   - Added `Logistics Experience` display row and numeric `Experience (Years)` input (`#edit-transporter-experience`, `min="0"`) + non-negative validation.
   - Updated nullable `TransporterProfileUpdate` fields (`operating_states`, `bio`) to submit `null` when cleared so updates clear saved values instead of being skipped via `undefined`.
4. **23-Locale i18n Parity (`frontend/src/i18n/`):**
   - Synchronized the 25 newly introduced UI/validation translation keys cleanly across all 23 locales and updated `localization-audit-status.json` (`english_total_keys = 2181`).

---

## 3. Verification Results (Executed After Final Edit)

| Check | Command | Database Target | Result | Passed | Failed | Exit Code |
|---|---|---|---|---:|---:|---:|
| **Ruff (`--select F,E9,B` on new/clean B2-C2 files)** | `.venv\Scripts\python.exe -m ruff check --select F,E9,B f7a8b9c0d1e2...py g8b9c0d1e2f3...py test_b2_c2_remediation.py test_postgres_b2_c2_concurrency.py` | N/A | **PASS** (`All checks passed!`) | — | 0 | `0` |
| **Alembic Config & Offline SQL** | `.venv\Scripts\python.exe -m pytest tests/test_alembic_config.py --tb=short` | N/A (offline/in-memory) | **PASS** | 9 | 0 | `0` |
| **Full Backend SQLite / API & Disposable Migration Upgrade/Downgrade Suite** | `.venv\Scripts\python.exe -m pytest --ignore=tests/test_alembic_config.py --ignore-glob=tests/test_postgres_*.py --tb=short` | In-memory & disposable tmp SQLite DBs | **PASS** *(1 pre-existing PIL warning in `test_product_images_api.py`)* | 933 | 0 | `0` |
| **Isolated PG B2-C2 Concurrency & Notification Suite** | Verified `PG_TEST_DB_URL` -> `VERIFIED_PG_DB=agridirect_module3_test`; `.venv\Scripts\python.exe -m pytest tests/test_postgres_b2_c2_concurrency.py --tb=short` | Isolated PG `agridirect_module3_test` | **PASS** *(upgraded cleanly to `g8b9c0d1e2f3`)* | 3 | 0 | `0` |
| **Full Isolated PG Suite (`tests/test_postgres_*.py`)** | Verified `PG_TEST_DB_URL` -> `VERIFIED_PG_DB=agridirect_module3_test`; `.venv\Scripts\python.exe -m pytest @pgFiles --tb=short` | Isolated PG `agridirect_module3_test` | **FAIL** *(sole failure: preserved pre-existing `test_postgres_module9.py:407`)* | 90 | 1 | `1` |
| **Frontend ESLint, i18n, `tsc` & Vite Build** | `npm run lint && npm run check:i18n && npx tsc --noEmit && npm run build` | N/A | **PASS** (`0` missing i18n keys across 21 namespaces; `2259` modules built) | — | 0 | `0` |
| **Full Frontend Vitest Suite** | `npx vitest run --pool=forks` | N/A | **PASS** (`69` files, incl. `b2-c2-integration.test.tsx` & `i18n-integrity.test.ts`) | 497 | 0 | `0` |
| **Playwright E2E Smoke Suite** | `npm run test:e2e` | Temp isolated SQLite E2E DB | **PASS** | 6 | 0 | `0` |

---

## 4. Files Modified or Added in B2-C2

### Backend Production & Migrations
- `backend/app/notifications/service.py`
- `backend/app/models/transporter_connection.py`
- `backend/app/transporters/repository.py`
- `backend/app/transporters/service.py`
- `backend/app/offers/service.py`
- `backend/app/models/requirement_approval.py`
- `backend/app/models/chat.py`
- `backend/alembic/versions/f7a8b9c0d1e2_phase_b2_constraints_and_idempotency.py`
- `backend/alembic/versions/g8b9c0d1e2f3_phase_b2_c2_db_constraints_and_parity.py` (new)

### Frontend Production & Localization
- `frontend/src/types/transporter.ts`
- `frontend/src/components/orders/OrderDetailModal.tsx`
- `frontend/src/pages/OrdersPage.tsx`
- `frontend/src/pages/ProfilePage.tsx`
- `frontend/src/i18n/locales/*/{delivery,orders,validation}.json` (23 locales)
- `frontend/src/i18n/localization-audit-status.json`

### Regression Tests & Report
- `backend/tests/test_b2_c2_remediation.py` (new)
- `backend/tests/test_postgres_b2_c2_concurrency.py` (new)
- `frontend/src/b2-c2-integration.test.tsx` (new)
- `AGRIDIRECT_PHASE_B2_C2_IMPLEMENTATION_REPORT.md` (new)

---

## 5. Git State & Remaining Limitations

- **Git State:** On `fix/stabilization-phase-1` (`0e1a0a37babc6ca3ee95883a702629b872a6ab17`); `git diff --cached --stat` is empty (`0` staged files, nothing committed or pushed). All pre-existing modifications (`test_postgres_module8.py`, `test_postgres_module9.py`, prior reports, anomalous root files) remain preserved.
- **Preserved PG Suite Failure:** `tests/test_postgres_module9.py::test_postgres_demand_summary_permanent_fulfillment` (line 407) still fails (`1 failed, 90 passed`) because `test_postgres_module9.py` is preserved untouched with a 1-buyer fixture conflicting with `SEC-007` k-anonymity suppression.
- **Pre-Existing Unused Imports:** Existing unused imports on untouched lines of `notifications/service.py` (`NOTIFICATION_REF_LISTING`), `models/requirement_approval.py` (`sqlalchemy.func`), and `models/transporter_connection.py` (`sqlalchemy.func`) remain flagged by Ruff if scanned at file scope.
- **Out-of-Scope Phase B2-C3 / Operational Gates:** Quantitative test coverage (`pytest-cov` / `@vitest/coverage-v8`) and live Docker container verification (`INFRA-002`) remain out of B2-C2 scope. Also newly added i18n keys use English strings in non-English locale files pending human linguistic translation (tracked via `localization-audit-status.json`).
