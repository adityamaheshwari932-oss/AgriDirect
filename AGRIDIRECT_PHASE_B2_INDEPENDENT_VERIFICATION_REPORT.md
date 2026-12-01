# AgriDirect — Phase B2 Independent Verification Report

**Audit Mode:** Strictly Read-Only Independent Verification  
**Generated:** 2026-11-29  
**Branch / HEAD:** `fix/stabilization-phase-1` @ `0e1a0a37babc6ca3ee95883a702629b872a6ab17`  
**Isolated PG Test DB Verified:** `agridirect_module3_test` (Alembic revision `f7a8b9c0d1e2 (head)`)  
**Development DB (`agridirect_db`):** **NEVER ACCESSED**

---

## Section 1 — Executive Verdict

**Verdict: `B2 INDEPENDENT PARTIAL PASS`**

### Evidence Supporting This Verdict
1. **Core security, authorization, business-rule, and Phase B1 fixes hold without critical regressions:** All **8 Phase B1 critical fixes** remain intact, and **13 of 22** Phase B2 HIGH-severity findings (`SEC-003`, `SEC-004`, `SEC-007`, `SEC-008`, `SEC-010`, `FUNC-003`, `FUNC-004`, `FUNC-005`, `FUNC-006`, `FUNC-008`, `FUNC-009`, `DB-002`, `INT-003`) are **VERIFIED RESOLVED** directly in code and independently executed tests.
2. **Concrete partial gaps prevent upgrading 9 findings beyond `PARTIALLY VERIFIED`:**
   - **Security/Commerce edge gaps found during code inspection:** `DocumentStorageService` (`SEC-005`) still lacks Pillow image decoding/decompression-bomb safeguards on verification uploads; upload count caps lack `FOR UPDATE` serialization and `chat`/`payments` omit attachment caps (`SEC-006`); `ChatService.send_message` omits conversation-party verification on `order_id` (`SEC-009`); `OrderService.accept_amendment` (quantity decrease) lacks `initial_quantity` clamping and deleted/expiry guards while `cancel_order` can reopen `draft` listings (`FUNC-007`); minor lock/parity/downgrade gaps remain in `DB-003` and `DB-004`; and `OrderDetailModal.tsx` still displays buyer/farmer commercial actions to assigned transporters (`INT-002`, though rejected by the backend).
   - **PostgreSQL test failure (`84 passed, 1 failed`):** `tests/test_postgres_module9.py::test_postgres_demand_summary_permanent_fulfillment` fails against `SEC-007` k-anonymity suppression because `test_postgres_module9.py` (a pre-existing preserved diff) still asserts unsuppressed single-buyer output.
   - **Unavailable runtime/coverage evidence:** Quantitative code coverage is **NOT MEASURED** (`TEST-001`, offline environment without `pytest-cov` / `@vitest/coverage-v8`), and Docker build/Compose runtime checks remain **NOT EXECUTED / BLOCKED** (`INFRA-002`, Docker CLI absent).

---

## Section 2 — Actual Repository Baseline

- **Working Directory:** `C:\Users\WINDOWS 11\AgriDirect`
- **Current Branch:** `fix/stabilization-phase-1`
- **Current `HEAD`:** `0e1a0a37babc6ca3ee95883a702629b872a6ab17` (`docs: document Phase B1 remediation and closure`)
- **Recent Commits (`git log -5 --oneline`):**
  - `0e1a0a3` `docs: document Phase B1 remediation and closure`
  - `3c6a695` `ci: improve AgriDirect deployment validation`
  - `3fecf34` `test: strengthen AgriDirect regression and PostgreSQL coverage`
  - `644f140` `fix: stabilize AgriDirect localization and integration contracts`
  - `470c75f` `fix: remediate critical AgriDirect security and business logic defects`
- **Staged Changes (`git diff --cached --stat`):** **None** (`0` staged files).
- **Modified Tracked Files (`86` files in `git diff --stat`, `1866 insertions(+), 410 deletions(-)`):**
  - **B2 Backend Application Modules (`35` files):** `backend/app/analytics/{repository,schemas,service}.py`, `backend/app/chat/{repository,routes,service,storage}.py`, `backend/app/core/config.py`, `backend/app/listings/{repository,routes,service}.py`, `backend/app/models/{chat,order,transporter_connection}.py`, `backend/app/notifications/{routes,service}.py`, `backend/app/offers/service.py`, `backend/app/orders/{repository,schemas,service}.py`, `backend/app/payments/storage.py`, `backend/app/reports/{repository,service}.py`, `backend/app/requirements/{routes,service}.py`, `backend/app/reviews/service.py`, `backend/app/transporters/{repository,routes,service}.py`, `backend/app/verification/{repository,routes,service,storage}.py`.
  - **B2 Infrastructure & Alembic (`4` files):** `backend/Dockerfile`, `backend/alembic/env.py`, `backend/alembic/versions/d4e5f6a1b2c3_...py`, `backend/alembic/versions/f6a1b2c3d4e5_...py`.
  - **B2 Modified Test Files (`8` files):** `backend/tests/{test_analytics_api,test_chat_api,test_direct_orders_and_images,test_payments_api,test_transporter_marketplace_and_connections,test_transporters_api}.py`, `frontend/src/api/listings.test.ts`, `frontend/src/pages/TransporterRegisterPage.test.tsx`. *(Verified no assertions weakened to hide defects; test data updated to satisfy stricter B2 rules: `k=3` buyers for analytics, real 1x1 Pillow PNG/JPEG headers, `"verified"` user checks, transporter-only transport status updates, `location_state`/`location_city` query names, plus new post-submit assertions on transporter registration.)*
  - **Pre-Existing Preserved Tracked Diffs (`2` files, unchanged since pre-B1):** `backend/tests/test_postgres_module8.py` (7+/3-, import ordering only), `backend/tests/test_postgres_module9.py` (9+/7-, import ordering only).
  - **B2 Frontend Application, E2E & Localization (`37` files):** `frontend/e2e/smoke.spec.ts`, `frontend/src/api/{listings,transporters}.ts`, `frontend/src/components/analytics/MarketplaceSummarySection.tsx`, `frontend/src/components/guards/RequireRole.tsx`, `frontend/src/components/listings/{ListingCreateEditModal,ListingImageModal}.tsx`, `frontend/src/components/notifications/NotificationBell.tsx`, `frontend/src/components/orders/OrderDetailModal.tsx`, `frontend/src/components/payments/PaymentHistoryModal.tsx`, `frontend/src/pages/{LandingPage,ProfilePage}.tsx`, `frontend/src/types/{analytics,orders,transporter}.ts`, all 23 `frontend/src/i18n/locales/*/profile.json`, and `frontend/src/i18n/localization-audit-status.json` (`2156` EN keys, `1212` newly added).
- **Untracked Files Before This Audit (`18` entries in `git status -uall`):**
  - Preserved B1 sync report: `AGRIDIRECT_PHASE_B1_GITHUB_SYNC_REPORT.md`
  - B2 reports & plans: `AGRIDIRECT_PHASE_B2_REVALIDATION_REPORT.md`, `AGRIDIRECT_PHASE_B2_IMPLEMENTATION_PLAN.md`, `AGRIDIRECT_PHASE_B2_REMEDIATION_REPORT.md`
  - B2 new migration & entrypoint/ignore: `.dockerignore`, `backend/docker-entrypoint.sh`, `backend/alembic/versions/f7a8b9c0d1e2_phase_b2_constraints_and_idempotency.py`
  - B2 new backend & frontend files/tests: `backend/tests/test_b2_batch{1..5}_*.py`, `backend/tests/test_b2_unit_mocked_repos.py`, `backend/tests/test_b2_async_client_api.py`, `backend/tests/test_postgres_b2_concurrency.py`, `frontend/src/b2-integration.test.tsx`, `frontend/src/components/ui/AuthMedia.tsx`, `frontend/src/utils/authMedia.ts`.
  - Pre-existing anomalous root-level files (preserved untouched on disk): `) implement descriptive market analytics` (`914` bytes), `tatus --short` (`7,756` bytes).
- **Newly Created File by This Audit:** `AGRIDIRECT_PHASE_B2_INDEPENDENT_VERIFICATION_REPORT.md` only (`Test-Path` confirmed `False` beforehand).

---

## Section 3 — Findings Verification Matrix (22 High-Severity Findings)

| Finding ID | Original Severity | Previous B2 Status | Independent Result | Evidence | Remaining Risk |
|---|---|---|---|---|---|
| `SEC-003` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `transporters/routes.py:53-325` uses `require_transporter` (profile/areas) & `get_current_active_user` (requests/coordination); `listings/routes.py:60-73` & `requirements/routes.py:53-66` return `None` when `account_status != "active"`; `test_b2_batch1_security.py`, `test_b2_async_client_api.py` pass. | Low (`requirements/service.py:206` relies on route guard; `reject/decline/cancel` transporter actions check active+role without verified check). |
| `SEC-004` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `transporters/repository.py:35-53,146-155` & `service.py:249-264` enforce `role=="transporter"`, `account_status=="active"`, `verification_status=="verified"` returning `404` otherwise; `test_b2_async_client_api.py` & `test_b2_batch1_security.py` pass. | Negligible (`search_transporters` omits explicit `User.role=="transporter"` relying on FK profile ownership). |
| `SEC-005` | HIGH | RESOLVED | **PARTIALLY VERIFIED** | Strict `FORMAT_MIME_BY_EXTENSION` tuple checks enforced in `verification/storage.py:22-86`, `payments/storage.py:31-113`, `chat/storage.py:32-175`; Pillow `verify()` + bounds (`<=8000`, `<=25M`) added in `payments` & `chat` (alongside `listings` & `orders`). `test_b2_batch2_uploads_and_analytics.py` passes. | **Medium/High:** `verification/storage.py:99-180` checks magic bytes only and omits Pillow verification/dimension bounds on KYC image uploads; `save_upload`/`get_file_path` use `str.startswith` (`delete_file` uses `is_relative_to`). `payments`/`chat` Pillow pixel override mutates module global `Image.MAX_IMAGE_PIXELS`. |
| `SEC-006` | HIGH | RESOLVED | **PARTIALLY VERIFIED** | `verification/service.py:185-202` enforces pre-write caps (`max_verification_documents_per_submission=10`, `max_verification_documents_per_user=30` across all submissions in `repository.py:110-120`); `routes.py` + `service.py:249-270` implement `DELETE /users/me/verification/documents/{document_id}` with ownership+pending check & disk removal. | **Medium:** No `FOR UPDATE` row lock before count checks (TOCTOU concurrent cap race in verification/listings/orders); `chat` & `payments` uploads still lack file count limits. |
| `SEC-007` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `analytics/service.py:272-401,831-953` & `repository.py:247-361` enforce `k>=3`, `<50%` dominance, and `k>=5`/2%-cluster extrema rules across `ListedSupplySummary` prices, `ActiveDemandSummary.average_target_price`, and `ConcludedDemandAudit` (`Optional` fields + unit disambiguation). `MarketplaceSummarySection.tsx:235-238` handles `None`; `test_analytics_api.py` & `test_b2_batch2` pass. | Inherent k-anonymity limits (`geographic_fallback_triggered` Medium `SEC-015`; `total_listings_count` exact when `k>=3`; differencing across narrow date slices). Also `test_postgres_module9.py:407` contract conflict (see §4). |
| `SEC-008` | HIGH | RESOLVED | **VERIFIED RESOLVED** | All 15 routes in `chat/routes.py:45-398` require `Depends(require_verified_user)`; `chat/service.py:74-83,244-262` checks active+verified standing of caller and both participants across order/offer/listing/requirement/general contexts; `test_b2_async_client_api.py` & `test_chat_api.py` pass. | None observed. |
| `SEC-009` | HIGH | RESOLVED | **PARTIALLY VERIFIED** | `chat/service.py:523-586` (`send_message_with_attachment`) checks `order_id` membership `{order.farmer_id, order.buyer_id} == {conv.farmer_id, conv.buyer_id}` and validates `MAX_MESSAGE_LENGTH` (5000) before disk write. | **Medium:** `ChatService.send_message` (`chat/service.py:424-430`) checks only `current_user.id in (order.farmer_id, order.buyer_id)` and omits the `{conv.farmer_id, conv.buyer_id}` check, allowing linking a user's unrelated order inside another conversation. |
| `SEC-010` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `models/order.py:341-349` & `f7a8b9c0d1e2` enforce buyer-scoped `uq_orders_buyer_idempotency_key`; `orders/service.py:358-442,556-567` scopes lookup by `buyer_id` (no 403 oracle), verifies payload equivalence (`listing_id`, `quantity`, trimmed destination/date/notes), re-checks after listing lock, and re-raises unrelated `IntegrityError`s. Verified by `test_postgres_b2_concurrency.py` & `test_b2_async_client_api.py`. | Low (`_resolve_idempotent_order` compares only `items[0]` and reads mutable `Order` columns such as `delivery_notes`). |
| `FUNC-003` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `listings/repository.py:179`, `listings/service.py:58-64,225-241`, & `orders/service.py:444` treat `(STATUS_ACTIVE, STATUS_PARTIALLY_FULFILLED)` uniformly across search, detail, images, transitions, and direct orders while keeping `accept_offer` partial state; `test_b2_batch3_commerce.py` passes. | Low (`create_direct_order` keeps partial status `active` whereas `accept_offer` sets `partially_fulfilled`; both behave identically). |
| `FUNC-004` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `_is_listing_publicly_visible` (`listings/service.py:225-241`) checks `not is_deleted`, status, `available_quantity > 0`, `expires_at > now`, farmer `active`+`verified`; `get_optional_current_user` returns `None` if non-active; `orders/service.py:450-466` checks expiry & farmer standing. | Low (`list_listing_images` at `listings/service.py:589` passes `include_deleted=True` without checking `is_deleted` for active owners, though image download returns 404). |
| `FUNC-005` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `offers/service.py:288-314` strictly enforces `{farmer, buyer}` role pairing + active/verified recipient on `create_offer`; `accept_offer` (`536-546`) verifies `offer.sender` is active & verified (`409` otherwise); `test_b2_batch3_commerce.py` passes. | Low (`offers/service.py:241` does not pre-check rounded `subtotal <= 0.00`, which would hit DB `CheckConstraint` rather than 422). |
| `FUNC-006` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `orders/service.py:114-130,405,450-486` removes `admin` bypass for `required_role="buyer"`, rejects expired listings, inactive/unverified farmers, and `total_amount <= Decimal("0.00")` (`422`); `test_b2_batch3_commerce.py` passes. | None observed. |
| `FUNC-007` | HIGH | RESOLVED | **PARTIALLY VERIFIED** | `cancel_order` (`orders/service.py:821-842`) clamps restitution to `initial_quantity - available_quantity` and refuses reviving `is_deleted` or expired listings (`test_b2_unit_mocked_repos.py`, `test_b2_batch3_commerce.py`). | **Medium:** `accept_amendment` (quantity reduction, `orders/service.py:1237-1240`) lacks `initial_quantity` clamping and deleted/expired checks when reopening `CLOSED` -> `PARTIALLY_FULFILLED`; `cancel_order` (`:837-841`) can flip a `STATUS_DRAFT` listing back to `STATUS_ACTIVE`. |
| `FUNC-008` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `transporters/service.py:288-436,600-1615` removes admin substitution across transport actions, preserves 5-step bilateral consent (`pending -> transporter_accepted -> counterparty_approved -> atomic CAS order assignment`; rejections leave unassigned), blocks completed/cancelled/disputed transport status edits, restricts active transitions to assigned verified transporter, and never touches `order.delivery_status`. | Low (`assigned -> delivered` direct step permitted without `in_transit`; `delivery_notes` still editable on `disputed` orders; `create_connection_request` only blocks `cancelled` orders). |
| `FUNC-009` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `reports/repository.py:52-59` & `reports/service.py:249-304` lock report via `for_update=True`, reject transitions after `action_taken`/`dismissed` (`409`), and commit report + `AdminAuditLog` + `Notification(commit=False)` atomically. | Low (`ReportModerateRequest.admin_notes` allows 5 spaces via unstripped `min_length=5`). |
| `DB-002` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `requirements/service.py:199` passes `for_update=False` on `get_requirement_detail`; `VerificationService`, `ReportService`, and `ReviewService` pass `commit=False` to `NotificationService.create_notification`; `test_b2_unit_mocked_repos.py` & `test_b2_batch4_db_and_alembic.py` pass. | None on read-only path (see `DB-003` for notification helpers). |
| `DB-003` | HIGH | RESOLVED | **PARTIALLY VERIFIED** | `respond_to_contact_sharing` locks via `for_update=True` (`test_postgres_b2_concurrency.py:3/3` pass); `Offer -> Order` lock ordering enforced in `TransporterService`; 3 partial unique active-request indexes + `IntegrityError -> 409` handle overlapping order/offer/standalone requests. | **Low/Medium:** (1) All 9 `notify_*` helpers in `NotificationService` omit `commit` & pre-commit emails fire when `commit=False`; (2) `uq_transport_req_offer_transporter_active` (`order_id IS NULL`) does not prevent creating an overlapping `order_id` request for a post-acceptance order that already has an offer-level request, and `offer_id`-only requests allow multiple `counterparty_approved` records. |
| `DB-004` | HIGH | RESOLVED | **PARTIALLY VERIFIED** | `alembic/env.py:58-81` (`_rewrite_sqlite_ddl`) + `sqlite_where` in `d4e5f6a1b2c3`, `f6a1b2c3d4e5`, `f7a8b9c0d1e2` + `ContactShareRequest` model parity verified by `test_b2_batch4` SQLite `upgrade head` -> `downgrade -1` -> `upgrade head` & PG head `f7a8b9c0d1e2`. | **Low/Medium:** `models/requirement_approval.py:225-235` still omits `sqlite_where` (has extra `index=True`), `Message.order_id` declares duplicate FK name `fk_conversations_order_id`, and `f7a8b9c0d1e2.downgrade()` fails on populated tables if cross-buyer `idempotency_key` reuse occurred. |
| `INT-002` | HIGH | RESOLVED | **PARTIALLY VERIFIED** | Assigned transporter reads (`Order.transporter_id`) + schema fields enabled cleanly with backend mutation blocks preserved (`orders/{repository,schemas,service}.py`); `LandingPage` & `RequireRole` route to `/dashboard/transporter`; `ProfilePage` transporter form matches `PATCH /transporters/me`; Playwright transporter E2E passes (`6/6`). | **Medium:** `OrderDetailModal.tsx` (`855-1115`) still renders commercial/participant buttons (`+ Record Payment`, `Payment History`, `Propose Amendment`, `Cancel Order`, `Rate Deal`, `Audit Ledger`, `Message Counterparty`) and fires 404 requests on open for transporters while omitting `transport_status` controls (`OrdersPage` mislabels counterparty `"Verified Producer"`); `ProfilePage.tsx` omits `experience_years` input & clears empty fields to `undefined`. |
| `INT-003` | HIGH | RESOLVED | **VERIFIED RESOLVED** | `listings/routes.py:168-194` & `frontend/src/api/listings.ts:61-66` align `location_state`/`location_city` + `state`/`city`; `notifications/routes.py:46,67` use `get_current_permitted_user`; `NotificationBell.tsx` allows `active`/`restricted` & blocks `suspended`/`blocked`; all protected order/payment/draft-listing media uses `AuthImage` + `openAuthenticatedBlob`; Vitest & Playwright pass. | Low (`restricted` user clicking unread item in `NotificationDropdown.tsx:83` hits `POST /read` -> 403 toast; `AuthImage` public marketplace card images remain public `<img>` using optional auth). |
| `TEST-001` | HIGH | PARTIAL | **PARTIALLY VERIFIED** | Added mocked-repo tests (`test_b2_unit_mocked_repos.py`), `httpx.AsyncClient` ASGI tests (`test_b2_async_client_api.py`), real PG concurrency tests (`test_postgres_b2_concurrency.py` `3/3`), `TransporterRegisterPage.test.tsx` assertions, `b2-integration.test.tsx`, `smoke.spec.ts` transporter E2E (`6/6`), `0` duplicate B2 test names. | **Medium:** Quantitative coverage **NOT MEASURED** (`pytest-cov` / `@vitest/coverage-v8` missing offline); `test_postgres_module9.py:407` PG regression unresolved; `check:i18n` + `Vitest` pass cleanly without weakened tests. |
| `INFRA-002` | HIGH | PARTIAL | **PARTIALLY VERIFIED** | Static config **PASS**: root `.dockerignore`, LF `backend/docker-entrypoint.sh` (`159` bytes, `alembic upgrade head` -> `exec "$@"`), `backend/Dockerfile` (`chmod +x`, non-root `appuser`, healthcheck), `frontend/Dockerfile` + `nginx.conf` (`/api/v1` proxy, `try_files`), `ci.yml` (`build` + `up -d` + `nginx -t`). | **High (Ops):** Docker image build (`NOT EXECUTED`), Compose runtime (`NOT EXECUTED`), and runtime container verification (`BLOCKED` — Docker CLI unavailable locally). |

---

## Section 4 — PostgreSQL Regression Investigation (`test_postgres_module9.py`)

- **Failing Test:** `backend/tests/test_postgres_module9.py::test_postgres_demand_summary_permanent_fulfillment` (L356–410).
- **Exact Error:** Line 407 `assert Decimal(str(concluded["audited_approved_fulfillment_quantity"])) == Decimal("600.000")` raises `decimal.InvalidOperation` because `concluded["audited_approved_fulfillment_quantity"]` is `None`.
- **Code & Schema Trace:**
  1. `test_postgres_demand_summary_permanent_fulfillment` seeds **1 farmer and 1 buyer**, creates 1 soft-deleted `BuyerRequirement` (`600.000` quintal approved fulfillment), queries `GET /api/v1/analytics/demand-summary?product_name=Alphonso Mango`, and asserts exact historical quantity (`600.000`) and count (`1`).
  2. Under `SEC-007` (`AGRIDIRECT_COMPREHENSIVE_SYSTEM_AUDIT.md:252`: *"Public analytics discloses unsuppressed `concluded_demand_audit`..."*), `AnalyticsService.get_demand_summary` (`analytics/service.py:914-953`) evaluates distinct buyers (`k_concluded_buyers = 1 < 3`) and single-buyer dominance (`100% >= 50%`) and sets `audited_approved_fulfillment_quantity = None`, `approved_fulfillments_count = None`, `closed_residual_unfulfilled_quantity = None`, `is_suppressed = True`, `distinct_buyers_band = "1–2"`.
  3. **API Contract & Frontend Compatibility:** `ConcludedDemandAudit` (`analytics/schemas.py:305-324`) explicitly types all three fields as `Optional[...] = None` (`"; None if suppressed."`), and `MarketplaceSummarySection.tsx:235-238` checks for `null`/`undefined` and renders `"Suppressed"`.
  4. **Why SQLite Passed While PG Failed:** In Phase B2 Batch 2, the SQLite equivalent `backend/tests/test_analytics_api.py::test_demand_summary_permanent_fulfillment_retention` (L655–800) was updated to seed `3` balanced buyers (`buyer`, `buyer2`, `buyer3`) so permanent retention is verified above the `k >= 3` threshold. By contrast, `backend/tests/test_postgres_module9.py` was left unmodified because Phase B2 preservation rules forbade editing `test_postgres_module9.py`.
- **Conclusion:** The privacy suppression behavior in `AnalyticsService` is **CORRECT** and required by `SEC-007`; changing the implementation to expose single-buyer exact historical fulfillment quantities would **reintroduce the HIGH privacy leak**. The failure is a **legitimate behavior change requiring a test-contract adjustment** in `test_postgres_module9.py` (seeding `>= 3` balanced buyers for permanent-retention verification plus adding a `k < 3` suppression assertion). Until updated, the PostgreSQL suite remains `84 passed, 1 failed`.

---

## Section 5 — Phase B1 Regression Results

| B1 Finding | Summary | Independent Status | Verification Evidence |
|---|---|---|---|
| `SEC-001` | Transporter connection-request `order_id`/`offer_id` IDOR | **INTACT (PASS)** | `transporters/service.py:824-895` + `repository.py:405-424` validate participation on `order_id`/`offer_id`; `test_transporter_marketplace_and_connections.py` & `test_b2_batch1` pass. |
| `SEC-002` | Production `SECRET_KEY`, CORS & Swagger hardening | **INTACT (PASS)** | `core/config.py:271-391` + `main.py:41-95` reject known keys/localhost/wildcards and hide OpenAPI docs in `production`; `test_config_and_db.py` passes. |
| `FUNC-001` | `acknowledge_delivery` after cancel/dispute | **INTACT (PASS)** | `orders/service.py:1532-1679` requires `ORDER_STATUS_DELIVERY_ARRANGED` + `DELIVERY_STATUS_COMPLETION_MARKED`; `test_postgres_module4.py` & `test_orders_api.py` pass. |
| `FUNC-002` | Blank `idempotency_key` HTTP 500 & length bypass | **INTACT (PASS)** | `orders/schemas.py:198-205`, `routes.py:70-83`, `service.py:408-418`, `repository.py:159-160` normalize whitespace to `None`; `test_direct_orders_and_images.py` & `test_postgres_module4.py` pass. |
| `DB-001` | Listing row locks & `InventoryAdjustment` atomicity | **INTACT (PASS)** | `listings/service.py:288-428` locks `FOR UPDATE` and records adjustments in single commit; 6 PG concurrency tests in `test_postgres_module4.py` pass. |
| `INT-001` | Analytics schema alignment & 100x rate fix | **INTACT (PASS)** | `types/analytics.ts`, `MarketplaceSummarySection.tsx`, `PerformanceMetricsGrid.tsx` match `analytics/schemas.py`; `AnalyticsDashboardPage.test.tsx` & `analytics.test.ts` pass. |
| `I18N-001` | 23-locale key/script integrity & manifest parity | **INTACT (PASS)** | All 23 `profile.json` files updated cleanly in step with `en/profile.json`; `npm run check:i18n` (`0` missing) & `i18n-integrity.test.ts` (`2156` EN keys across 23 locales, `0` script violations) pass. |
| `INFRA-001` | Nginx SPA/proxy, Playwright E2E, CI workflow | **INTACT (PASS static + E2E; Docker runtime BLOCKED)** | `frontend/nginx.conf`, `.github/workflows/ci.yml`, `playwright.config.ts` intact; Playwright `npm run test:e2e` passes `6/6`. Live container execution blocked locally. |

No B2 change reintroduced unilateral transporter assignment (`Order.transporter_id` remains guarded by bilateral CAS approval + explicit 400 rejection of `transporter_user_id`), unauthorized marketplace reads, inventory races, or premature commits in multi-step B1 flows.

---

## Section 6 — Independent Test Execution Results

| Test Category | Command | Result | Passed | Failed | Skipped | Exit Code |
|---|---|---|---:|---:|---:|---:|
| **Python Compile Check** *(Independently Executed)* | `.venv\Scripts\python.exe -m compileall -q app tests alembic` | **PASS** | — | 0 | 0 | `0` |
| **Critical Ruff (App)** *(Independently Executed)* | `.venv\Scripts\ruff.exe check app --select E9,F63,F7,F82` | **PASS** | — | 0 | 0 | `0` |
| **Ruff `F,E9,B` (New B2 Files)** *(Independently Executed)* | `.venv\Scripts\ruff.exe check --select F,E9,B f7a8b9c0d1e2...py test_b2_*.py test_postgres_b2_concurrency.py` | **PASS** | — | 0 | 0 | `0` |
| **Alembic Config & Offline SQL** *(Independently Executed)* | `.venv\Scripts\python.exe -m pytest tests/test_alembic_config.py --tb=short` | **PASS** | 9 | 0 | 0 | `0` |
| **SQLite + ASGI Integration Suite** *(Independently Executed)* | `.venv\Scripts\python.exe -m pytest --ignore=tests/test_alembic_config.py --ignore-glob=tests/test_postgres_*.py --tb=short` | **PASS** *(1 intentional PIL warning)* | 925 | 0 | 0 | `0` |
| **Focused B2 Tests (SQLite + PG)** *(Independently Executed on `agridirect_module3_test`)* | `.venv\Scripts\python.exe -m pytest tests/test_b2_*.py tests/test_postgres_b2_concurrency.py --tb=short` | **PASS** | 29 | 0 | 0 | `0` |
| **Full Isolated PostgreSQL Suite** *(Independently Executed on `agridirect_module3_test`)* | `.venv\Scripts\python.exe -m pytest @pgFiles --tb=short` | **FAIL** *(`test_postgres_module9.py:407` `SEC-007` conflict)* | 84 | 1 | 0 | `1` |
| **Frontend ESLint** *(Independently Executed)* | `npm run lint` | **PASS** | — | 0 | 0 | `0` |
| **Frontend i18n Key Parity** *(Independently Executed)* | `npm run check:i18n` | **PASS** *(21 namespaces)* | — | 0 | 0 | `0` |
| **Frontend TypeScript Strict** *(Independently Executed)* | `npx tsc --noEmit` | **PASS** | — | 0 | 0 | `0` |
| **Frontend Production Build** *(Independently Executed)* | `npm run build` (`tsc -b && vite build`, `2259` modules) | **PASS** | — | 0 | 0 | `0` |
| **Frontend Vitest Suite** *(Independently Executed)* | `npx vitest run --pool=forks` | **PASS** *(68 files)* | 494 | 0 | 0 | `0` |
| **Playwright E2E Smoke** *(Independently Executed)* | `npm run test:e2e` | **PASS** *(temp SQLite DB)* | 6 | 0 | 0 | `0` |
| **PG Downgrade/Upgrade Drill** *(Previously Reported, Not Re-run)* | Not re-run (`read-only` audit forbade applying/rolling back DB migrations) | **NOT REPRODUCED** | — | — | — | — |
| **Docker Build & Compose Runtime** *(INFRA-002)* | `Get-Command docker` unavailable (`False`) | **BLOCKED / NOT EXECUTED** | — | — | — | — |
| **Coverage (`pytest-cov` / `@vitest/coverage-v8`)** *(TEST-001)* | Coverage plugins absent offline | **NOT EXECUTED** | — | — | — | — |

---

## Section 7 — Security and Business-Rule Assessment

1. **Authorization & Anti-Bypass Integrity:** Backend route and service enforcement (`get_current_active_user`, `require_transporter`, `require_verified_user`, `get_optional_current_user` active guard, bilateral consent CAS assignment, no admin impersonation on transport/orders/offers/chat) reliably prevents API-level bypasses regardless of frontend behavior. One medium chat gap remains (`ChatService.send_message` allowing linking a caller's unrelated `order_id` into another conversation).
2. **Upload Security:** Extension/MIME/magic mismatches are eliminated in all upload paths; however, `DocumentStorageService` (`verification/storage.py`) must still add Pillow image verification & decompression-bomb safeguards plus `Path.is_relative_to`, and parent-row locks + `chat`/`payments` attachment count limits are still needed to prevent TOCTOU/storage-exhaustion abuse.
3. **Privacy (`SEC-007`):** Deterministic `k >= 3` + `< 50%` dominance + `k >= 5` extrema safeguards consistently mask single-actor metrics before serialization in `MarketSummaryResponse` and `DemandSummaryResponse`. Minor `SEC-015` fallback signal (`geographic_fallback_triggered`) and theoretical differencing remain standard backlog items; `AnalyticsRepository.get_listed_supply_records` omits `STATUS_PARTIALLY_FULFILLED` listings.
4. **Concurrency & Lifecycle Edge Cases:** Core order/offer/contact-share/listing locks and PostgreSQL partial unique indexes serialize concurrent races cleanly (`3/3` in `test_postgres_b2_concurrency.py`). Two secondary order-restitution edge bugs remain in `accept_amendment` (unclamped restore + missing `is_deleted`/expiry check) and `cancel_order` (possible `draft -> active` flip), alongside `NotificationService`'s unused `notify_*` helpers and offer->order transport transition edge cases.

---

## Section 8 — Infrastructure Assessment

- **Static Configuration Review: PASS**
  - `.dockerignore` (root), `backend/.dockerignore`, `frontend/.dockerignore` exclude secrets, `.venv`, `node_modules`, and test artifacts.
  - `backend/docker-entrypoint.sh` (`159` bytes, pure LF line endings) runs `alembic upgrade head` before `exec "$@"` (`uvicorn app.main:app --host 0.0.0.0 --port 8000` single-worker under non-root `appuser`).
  - `frontend/Dockerfile` + `frontend/nginx.conf` configure SPA `try_files`, `/api/v1/` + `/health` reverse proxy to `backend:8000`, and `client_max_body_size 15M`.
  - `.github/workflows/ci.yml` defines `backend-tests`, `frontend-checks`, `e2e-smoke`, and `container-config-check` (`nginx -t`, `docker compose config -q`, `docker compose build`, `docker compose up -d`, health/SPA curl checks, `down -v`).
  - Static note: `docker-compose.yml` defaults `APP_ENV=production`, so direct `:8000` cross-origin localhost browser requests fail CORS by design (`config.py:341-348`); same-origin traffic through Nginx (`:5173`) works cleanly. Also no `.gitattributes` enforces LF for Windows clones of `docker-entrypoint.sh`.
- **Docker Image Build:** **NOT EXECUTED** (`docker` CLI absent on host)
- **Compose Runtime & Nginx Health Verification:** **NOT EXECUTED**
- **Overall Docker Runtime Verification:** **BLOCKED locally** (awaiting CI / Docker-enabled runner).

---

## Section 9 — Coverage Assessment

- **Quantitative Coverage Status:** **NOT MEASURED**
- **Explanation:** Neither `pytest-cov` / `coverage` (`backend/requirements.txt`, `backend/pyproject.toml`) nor `@vitest/coverage-v8` (`frontend/package.json`) is installed in the offline project environments, and strict read-only audit rules forbid installing dependencies. Qualitative inspection confirms B2 added distinct test layers (mocked-repository unit tests, `httpx.AsyncClient` ASGI route tests, isolated PostgreSQL concurrency tests, frontend RTL component/API tests, and a 6-test Playwright E2E flow) with zero duplicate/shadowed test functions, while `AGENTS.md`'s numerical `>= 80%` backend threshold remains unverified until `pytest-cov` runs in an environment with coverage packages installed.

---

## Section 10 — Remaining Work (Prioritized)

### 1. Critical
- **None observed** across code, security, business rules, or B1 regressions. *(Local Docker runtime and coverage remain blocked/unmeasured operational gates.)*

### 2. High
1. **Reconcile `test_postgres_module9.py:407` with `SEC-007` (`TEST-001` / §4):** Seed `>= 3` balanced buyers for `test_postgres_demand_summary_permanent_fulfillment` (matching `test_analytics_api.py:655-800`) and verify single-buyer suppression explicitly so the isolated PG suite passes `100%`.
2. **Execute Live Docker Container Verification (`INFRA-002`):** Run `.github/workflows/ci.yml` (`container-config-check`) or execute `docker compose build` / `up -d` / health & Nginx proxy checks on a Docker host.
3. **Measure Backend (`>= 80%`) & Frontend Coverage (`TEST-001`):** Install/run `pytest-cov` and `@vitest/coverage-v8` in CI or an authorized dev setup to verify quantitative coverage thresholds.

### 3. Medium
1. **Harden `DocumentStorageService` (`SEC-005` / `SEC-012`):** Add Pillow `verify()` + pixel/dimension bounds for KYC image uploads in `backend/app/verification/storage.py` and replace `str.startswith` with `Path.is_relative_to`.
2. **Close `SEC-006` Upload DoS / TOCTOU Gaps:** Add `FOR UPDATE` locking before image/document count checks in `verification`, `listings`, and `orders`, and add per-conversation/user and per-order file count caps in `chat` and `payments`.
3. **Close `SEC-009` `ChatService.send_message` Gap:** Enforce `{order.farmer_id, order.buyer_id} == {conv.farmer_id, conv.buyer_id}` in `chat/service.py:424-430`.
4. **Fix `FUNC-007` `accept_amendment` & `cancel_order` Listing Edge Bugs:** Clamp quantity-reduction restitution to `initial_quantity`, preserve `is_deleted`/expired closed state in `orders/service.py:1237-1240`, and avoid flipping `draft` listings to `active` in `cancel_order`.
5. **Finish `INT-002` Transporter `OrderDetailModal` & `ProfilePage` UI:** Hide buyer/farmer-only action buttons + 404 amendment/payment fetches when `user.role === "transporter"` in `OrderDetailModal.tsx`, display/update `transport_status`, fix `"Verified Producer"` label in `OrdersPage.tsx`, and add `experience_years` + nullable-clear handling in `ProfilePage.tsx`.
6. **Close `DB-003` & `DB-004` Secondary Notes:** Forward `commit: bool = True` through `NotificationService.notify_*` helpers + move email dispatch post-commit; handle offer->order transport request overlap cleanly; sync `sqlite_where` & `index=True` on `requirement_approval.py:225-235` and `FK` name on `Message.order_id`.

### 4. Low
1. Add `.gitattributes` enforcing `eol=lf` on `*.sh`, add missing `location_state`/`transporter` docs & filters in `orders/routes.py` + `types/orders.ts`, suppress `NotificationBell` polling if `user == null`, tighten `assigned -> delivered` direct jump / `ReportModerateRequest.admin_notes` whitespace, and resolve remaining Phase B3 medium/low backlog (`FE-001`..`FE-005`, `BE-001`..`BE-002`, `I18N-001` translations, root stray files).

---

## Section 11 — Final Recommendation

**Recommendation: `Complete B2 remediation and re-verification first`**

Before advancing to Phase B3 (medium-severity backlog), complete the concise B2 closure items above:
1. Update the outdated single-buyer contract test in `backend/tests/test_postgres_module9.py:407` to align with `SEC-007` and obtain a `100%` passing PostgreSQL run on `agridirect_module3_test`.
2. Close the small, high-leverage partial code gaps identified by this independent verification (`verification/storage.py` Pillow check, `ChatService.send_message` order-conversation check, `accept_amendment` clamping/expiry check, upload cap locks, and `OrderDetailModal.tsx` transporter role-gating).
3. Run quantitative coverage (`pytest-cov` / `@vitest/coverage-v8`) and execute live `docker compose build` + `up -d` container verification in CI / Docker host so `TEST-001` and `INFRA-002` have runtime proof.
