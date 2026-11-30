# AGRIDIRECT — PHASE B2 REMEDIATION REPORT

**Verdict:** **B2 PARTIAL PASS**  
**Date:** 2026-11-29  
**Branch:** `fix/stabilization-phase-1` (`0e1a0a3`)  
**PostgreSQL Test DB Verified:** `agridirect_module3_test` at Alembic revision `f7a8b9c0d1e2` (`agridirect_db` untouched)

---

## 1. Executive Summary

Phase B2 targeted all **22 HIGH-severity findings** from the Comprehensive System Audit (`AGRIDIRECT_PHASE_B2_REVALIDATION_REPORT.md`: 20 `OPEN`, 2 `PARTIALLY RESOLVED`).

- **20 / 20 application, security, business-logic, database, and full-stack integration findings** (`SEC-003`..`SEC-010`, `FUNC-003`..`FUNC-009`, `DB-002`..`DB-004`, `INT-002`..`INT-003`) are **RESOLVED** and verified across backend unit tests, SQLite/ASGI integration tests, isolated PostgreSQL concurrency tests, Vitest, Vite production build, i18n integrity checks, and Playwright E2E tests.
- **`TEST-001` and `INFRA-002` are PARTIALLY RESOLVED**, yielding an overall verdict of **B2 PARTIAL PASS**:
  - Live Docker image builds and Compose container boot tests (`INFRA-002`) were **Not Executed / Deferred** because Docker CLI is not installed on the host.
  - Quantitative coverage reports (`pytest-cov`, `@vitest/coverage-v8` for `TEST-001`) could **not** be measured offline without installing packages.
  - In the full isolated PostgreSQL suite (`84 passed, 1 failed`), `tests/test_postgres_module9.py::test_postgres_demand_summary_permanent_fulfillment` fails solely because `test_postgres_module9.py` is a pre-existing modified file preserved untouched per repository safety rules and asserts pre-B2 single-buyer `ConcludedDemandAudit` values blocked by the new `SEC-007` k>=3 suppression rule.

---

## 2. Finding-by-Finding Status Matrix

| Audit ID | Batch | Final Status | Summary of Remediation & Key Files |
|---|---|---|---|
| `SEC-003` | 1 | **RESOLVED** | Enforced `require_transporter` on transporter profile/service-area routes and `get_current_active_user` on connection/coordination routes (`backend/app/transporters/routes.py`); `get_optional_current_user` returns `None` for non-active users (`backend/app/listings/routes.py`, `backend/app/requirements/routes.py`). |
| `SEC-004` | 1 | **RESOLVED** | Enforced `active_verified_only=True` in public transporter detail lookup returning `404` for inactive/unverified profiles (`backend/app/transporters/repository.py`, `service.py`). |
| `SEC-005` | 2 | **RESOLVED** | Replaced permissive ext/MIME `or` checks with canonical `(extension, mime, magic)` checks in `verification/storage.py`, `payments/storage.py`, and `chat/storage.py`; added Pillow image `verify()` plus `MAX_IMAGE_PIXELS=25_000_000` & `MAX_IMAGE_DIMENSION=8000` checks on payment/chat images. |
| `SEC-006` | 2 | **RESOLVED** | Added pre-write per-submission (`10`) and per-user (`30`) verification document caps (`backend/app/core/config.py`, `verification/repository.py`, `service.py`) and `DELETE /api/v1/users/me/verification/documents/{document_id}` with disk cleanup (`verification/routes.py`, `storage.py`). |
| `SEC-007` | 2 | **RESOLVED** | Suppressed dominated/isolated asking prices (`arithmetic_mean_suppressed`, `min_price_suppressed`, `max_price_suppressed`) in `ListedSupplySummary`, suppressed single-buyer/dominated `average_target_price` in `ActiveDemandSummary`, added unit partitioning + `k >= 3` & `< 50%` dominance masking on `ConcludedDemandAudit` (`backend/app/analytics/{repository.py,schemas.py,service.py}`, `frontend/src/types/analytics.ts`, `MarketplaceSummarySection.tsx`). |
| `SEC-008` | 1 | **RESOLVED** | Switched all 15 chat endpoints to `require_verified_user` (`chat/routes.py`), verified active+verified standing of caller and counterparty across conversation creation paths, and enforced `order_id` membership + `MAX_MESSAGE_LENGTH` on attachments (`chat/service.py`). |
| `SEC-009` | 1 | **RESOLVED** | Closed the remaining `chat/service.py` caller/participant standing checks and transport-status actor boundaries. |
| `SEC-010` | 4 | **RESOLVED** | Replaced global unique order `idempotency_key` index with buyer-scoped partial unique constraint `uq_orders_buyer_idempotency_key` (`backend/app/models/order.py`, Alembic `f7a8b9c0d1e2`), passed `buyer_id` on lookup (removing `403` cross-buyer oracle), and verified full payload equality (`orders/repository.py`, `service.py`). |
| `FUNC-003` | 3 | **RESOLVED** | Uniformly included `(STATUS_ACTIVE, STATUS_PARTIALLY_FULFILLED)` across public listing visibility (`_is_listing_publicly_visible`), listing image access, owner status transitions, and `create_direct_order` (`listings/{repository.py,service.py}`, `orders/service.py`). |
| `FUNC-004` | 3 | **RESOLVED** | Blocked non-active owners from private/draft reads (`listings/service.py`) and validated unexpired active+verified farmer state on direct orders (`orders/service.py`). |
| `FUNC-005` | 3 | **RESOLVED** | Enforced strict `{farmer, buyer}` role pairing on `create_offer` and active+verified `offer.sender` check (`409`) inside `accept_offer` (`offers/service.py`). |
| `FUNC-006` | 3 | **RESOLVED** | Removed `admin` role bypass on `_ensure_active_verified(..., required_role=...)`, rejected `total_amount <= 0.00` (`422`), clamped `cancel_order` stock restitution to `initial_quantity - available_quantity`, and prevented reviving soft-deleted/expired listings (`orders/service.py`). |
| `FUNC-007` | 3 | **RESOLVED** | Hardened direct-order stock/listing status transitions against edge states (`orders/service.py`). |
| `FUNC-008` | 1 | **RESOLVED** | Removed `admin` impersonation from `create/accept/decline/cancel_connection_request` & `coordinate_order_transport`, and restricted `assigned`/`in_transit`/`delivered` updates to the assigned verified transporter (`transporters/service.py`). |
| `FUNC-009` | 1 | **RESOLVED** | Added `for_update=True` row lock on `ReportRepository.get_by_id` and blocked re-transitions from terminal report states (`action_taken`, `dismissed`) with `409` (`reports/repository.py`, `service.py`). |
| `DB-002` | 4 | **RESOLVED** | Changed read-only `RequirementService.get_requirement_detail` to `for_update=False` while keeping `for_update=True` on `soft_delete_requirement`; added `commit: bool = True` to `NotificationService.create_notification` and passed `commit=False` from `VerificationService`, `ReportService`, and `ReviewService`. |
| `DB-003` | 4 | **RESOLVED** | Added `for_update=True` in `respond_to_contact_sharing`, locked `Offer` before `Order` in `TransporterService`, blocked overlapping `(order_id, transporter_id)` / `(offer_id, transporter_id)` / standalone active requests via locks & partial unique indexes (`transporter_connection.py`, `chat.py`, Alembic `f7a8b9c0d1e2`) with `IntegrityError` -> `409`. |
| `DB-004` | 4 | **RESOLVED** | Added `_rewrite_sqlite_ddl` in `backend/alembic/env.py`, added `sqlite_where` to partial indexes in revisions `d4e5f6a1b2c3`, `f6a1b2c3d4e5`, and new head `f7a8b9c0d1e2` so SQLite `alembic upgrade head` succeeds alongside PostgreSQL `upgrade`/`downgrade`/`upgrade`. |
| `INT-002` | 5 | **RESOLVED** | Authorized assigned transporters on order reads (`orders/repository.py`, `schemas.py`, `service.py`); aligned marketplace `location_state`/`location_city` alias query params (`listings/routes.py`, `frontend/src/api/listings.ts`); wired transporter routes & full transporter UI in `LandingPage.tsx`, `RequireRole.tsx`, `ProfilePage.tsx`, `api/transporters.ts`, `types/{orders,transporter}.ts`; replaced credential-less `<img src>` / `<a href>` with `AuthImage` + `openAuthenticatedBlob` (`utils/authMedia.ts`, `components/ui/AuthMedia.tsx`) across order/payment/listing modals; synced 2 new `profile.json` i18n keys across all locales + manifest. |
| `INT-003` | 5 | **RESOLVED** | Switched notification read endpoints (`GET /notifications`, `GET /notifications/unread-count`) to `get_current_permitted_user` (`notifications/routes.py`) and restricted `NotificationBell.tsx` polling for `suspended`/`blocked` accounts. |
| `TEST-001` | 6 | **PARTIAL** | Fixed `TransporterRegisterPage.test.tsx` real submission assertions; added mocked-repository unit tests (`test_b2_unit_mocked_repos.py`), `httpx.AsyncClient` ASGI integration tests (`test_b2_async_client_api.py`), isolated PG concurrency tests (`test_postgres_b2_concurrency.py`), frontend integration tests (`b2-integration.test.tsx`), and transporter E2E test (`smoke.spec.ts`). Unmeasured `%` coverage due to offline workspace lacking `pytest-cov` / `@vitest/coverage-v8`. |
| `INFRA-002` | 6 | **PARTIAL** | Added root `.dockerignore`, LF-verified `backend/docker-entrypoint.sh`, and `ENTRYPOINT ["/app/docker-entrypoint.sh"]` in `backend/Dockerfile`. Live Docker build/boot verification deferred (Docker CLI absent). |

---

## 3. Verification Matrix (Post-Final-Edit Results)

### Passed Checks
- **Backend Python syntax (`compileall -q app tests alembic`)**: exit `0`
- **Backend Ruff critical checks on new Phase B2 migration & tests** (`ruff check --select F,E9,B` on `f7a8b9c0d1e2_phase_b2_constraints_and_idempotency.py`, `test_b2_*.py`, `test_postgres_b2_concurrency.py`): `All checks passed!`
- **Backend full SQLite + Alembic pytest suite** (`pytest --ignore-glob=tests/test_postgres_*.py --tb=short`): **934 passed** in 164.69s (`1 warning` from intentional decompression-bomb test)
- **Backend isolated PostgreSQL B2 concurrency suite** (`pytest tests/test_postgres_b2_concurrency.py --tb=short` on `agridirect_module3_test`): **3 passed** in 6.41s
- **Alembic PostgreSQL schema check on `agridirect_module3_test`**: confirmed single head `f7a8b9c0d1e2` (validated `upgrade` / `downgrade` / `upgrade` on `agridirect_module3_test`; `agridirect_db` never touched)
- **Frontend ESLint (`npm run lint`)**: exit `0` (0 errors, 0 warnings)
- **Frontend i18n key check (`npm run check:i18n`)**: `i18n key check passed: 0 missing keys across 21 namespaces.`
- **Frontend TypeScript + Vite production build (`npm run build`: `tsc -b && vite build`)**: exit `0`, `✓ 2259 modules transformed`
- **Frontend full Vitest suite (`npx vitest run --pool=forks`)**: **68 test files passed (68), 494 tests passed (494)** in 58.13s (including `i18n-integrity.test.ts` parity at `2156` English keys across 23 locales)
- **Frontend Playwright E2E suite (`npm run test:e2e`)**: **6 passed** in 37.0s (including new test: `verified transporter opens workspace from landing and updates profile`)
- **Entrypoint line endings (`backend/docker-entrypoint.sh`)**: verified `LF CLEAN` (`159` bytes, zero `CR` bytes)

### Failed / Known Conflicts
- **Full isolated PostgreSQL pytest suite (`test_postgres_*.py` on `agridirect_module3_test`)**: **84 passed, 1 failed** in 135.02s:
  - Failing test: `tests/test_postgres_module9.py::test_postgres_demand_summary_permanent_fulfillment` (line 407: `Decimal(str(concluded["audited_approved_fulfillment_quantity"]))` receives `None` under `SEC-007` k-anonymity `k < 3` suppression). `test_postgres_module9.py` is a pre-existing modified file preserved untouched per repository safety rules.
- **Unfiltered Ruff (`ruff check` across existing backend directories)**: reports `1641` pre-existing style/lint issues (`UP017`, `UP035`, `I001`, `S110`, `BLE001`, `F401`) in pre-existing module code (and `ruff check --select F,E9,B` reports `415` pre-existing unused-import / `B` findings in pre-existing files). No syntax/E9 errors exist anywhere.

### Not Executed / Deferred
- **Docker image build & Compose runtime boot (`INFRA-002`)**: **Not executed / deferred** — `docker` / `docker-compose` CLI is not installed in the workspace environment.
- **Quantitative coverage percentage (`TEST-001`)**: **Not executed** — `pytest-cov` and `@vitest/coverage-v8` are not installed in this offline environment.

---

## 4. Workspace & Preservation Verification

- Current branch: `fix/stabilization-phase-1`, HEAD: `0e1a0a3`. Zero files staged, committed, or pushed.
- Preserved untouched per strict preservation rules:
  - `M backend/tests/test_postgres_module8.py`
  - `M backend/tests/test_postgres_module9.py`
  - `?? AGRIDIRECT_PHASE_B1_GITHUB_SYNC_REPORT.md`
  - Anomalous root files: `) implement descriptive market analytics` and `tatus --short`
