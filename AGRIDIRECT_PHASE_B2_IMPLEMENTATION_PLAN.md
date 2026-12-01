# AgriDirect — Phase B2 Implementation Plan

**Branch:** `fix/stabilization-phase-1`  
**Target Scope:** All `22` verified High-Severity findings from the Revalidation Report (`20` `OPEN`, `2` `PARTIALLY RESOLVED`).  
**Excluded Scope:** 32,525 non-English locale fallback translations, large UI redesigns, new ML/payment modules, Low-severity cleanup unrelated to High findings, and Phase B3 medium-severity backlog (except where directly coupled to a High fix).  
**Database Safety:** Never connect to or run migrations against `agridirect_db`. PostgreSQL migrations and concurrency tests execute exclusively against verified isolated `agridirect_module3_test`.

---

## Dependency-Ordered Remediation Batches

### Batch 1 — Core Security, Auth Gating, Standing & Transporter Isolation
**Target Findings:** `SEC-003`, `SEC-004`, `SEC-008`, `SEC-009`, `FUNC-008`, `FUNC-009`  
**Why First:** Enforces baseline authorization, standing (`active` + `verified`), anti-impersonation, and moderation terminal-state boundaries before changing commerce or DB concurrency flows.

- **Changes:**
  1. `backend/app/transporters/routes.py`: Replace `Depends(get_current_user)` across all 15 authenticated routes with `require_transporter` (transporter profile/service areas), `require_verified_transporter` (or `get_current_active_user` where buyer/farmer/transporter multi-party access applies, blocking `restricted`/`suspended`/`blocked` callers cleanly with HTTP `403`).
  2. `backend/app/listings/routes.py` & `backend/app/requirements/routes.py`: Update `get_optional_current_user` to ignore tokens for users whose `account_status != "active"` (preserving `restricted` read-only login ONLY for permitted self/notification routes per `test_admin_moderation_api.py`).
  3. `backend/app/transporters/repository.py` & `backend/app/transporters/service.py`:
     - Filter `get_profile_by_id` / `get_transporter_by_id` (`GET /transporters/{profile_id}`) strictly to `User.account_status == "active"` and `User.verification_status == "verified"`, returning `404` otherwise (`SEC-004`).
     - Remove `admin` commercial/transporter impersonation from `create_connection_request`, `accept_connection_request`, `decline_connection_request`, `cancel_connection_request`, and `coordinate_order_transport` (`FUNC-008`).
     - Restrict `coordinate_order_transport` transport status transitions strictly to the assigned verified transporter, block updates on `cancelled`/`completed`/`disputed` orders, enforce directed transitions (`assigned -> in_transit -> delivered`), and remove the `order.delivery_status = "completion_marked"` side-effect (`FUNC-008`).
  4. `backend/app/chat/routes.py` & `backend/app/chat/service.py`:
     - Require `require_verified_user` on all 15 chat routes (`SEC-008`).
     - Validate active + verified standing for both initiator and target user on listing/requirement/general chat initiation (`SEC-008`).
     - In `send_message_with_attachment`, validate `order_id` exists and matches `(conv.farmer_id, conv.buyer_id)` (`400`/`404`) and validate/normalize message content (`1..4000` chars or safe default fallback when empty) before writing attachment bytes to disk (`SEC-009`).
  5. `backend/app/reports/service.py` & `backend/app/reports/repository.py`: Add `for_update=True` on `UserReport` in `admin_moderate_report` and reject any transition once `report.status in ("action_taken", "dismissed")` with HTTP `409 Conflict` (`FUNC-009`).
- **Verification Tests:** Targeted `pytest` across transporter, auth/moderation, chat, listing/requirement optional-auth, and report moderation tests + new unit & HTTP regression tests.

---

### Batch 2 — Upload Security, Disk-Exhaustion Caps & Public Analytics Suppression
**Target Findings:** `SEC-005`, `SEC-006`, `SEC-007`  
**Why Second:** Hardens file upload parsing, disk quotas/cleanup, and statistical confidentiality before modifying order/catalog logic.

- **Changes:**
  1. `backend/app/verification/storage.py`, `backend/app/payments/storage.py`, `backend/app/chat/storage.py`:
     - Replace `if ext == ... or content_type == ...` with strict canonical format-tuple validation requiring `(ext, content_type, magic_bytes)` agreement (`SEC-005`).
     - Run Pillow image verification (`Image.open(...).verify()`, bounded pixel dimensions / `DecompressionBombError` handling) on `.jpg/.jpeg/.png/.webp` uploads in `payments` and `chat` storage services (`SEC-005`).
  2. `backend/app/core/config.py`, `backend/app/verification/repository.py`, `backend/app/verification/service.py`, `backend/app/verification/routes.py`, `backend/app/verification/storage.py`:
     - Add configurable `max_verification_documents_per_submission` cap (default `10`), rejecting excess uploads cleanly with HTTP `400`/`422` (`SEC-006`).
     - Add `DELETE /api/v1/users/me/verification/documents/{document_id}` for unverified/pending submissions with safe file removal, and clean up superseded/orphaned document files safely when submissions are replaced or cleared (`SEC-006`).
  3. `backend/app/analytics/service.py` & `backend/app/analytics/repository.py`:
     - In `_evaluate_listed_supply`: suppress `average_asking_price`, `min_asking_price`, `max_asking_price` whenever participant diversity `< 3` OR participant concentration triggers dominance suppression OR extrema isolation applies, setting `arithmetic_mean_suppressed`, `min_price_suppressed`, `max_price_suppressed` accurately (`SEC-007`).
     - In `_evaluate_active_demand`: compute `average_target_price` privacy against distinct buyers who supplied a target price (`>= 3` and `< 50%` buyer concentration) and suppress when `demand_qty_suppressed` or insufficient target-price contributors (`SEC-007`).
     - In `ConcludedDemandAudit`: require `k >= 3` distinct buyers (and consistent unit when `active_unit` is resolved) before publishing exact `audited_approved_fulfillment_quantity`, `approved_fulfillments_count`, and `closed_residual_unfulfilled_quantity`, returning `None`/suppressed safely otherwise (`SEC-007`) while keeping `AnalyticsDashboardPage` frontend compatibility (`INT-001` preserved).
- **Verification Tests:** Targeted verification storage/API, payment upload, chat attachment, and analytics privacy/contract tests (backend + frontend `AnalyticsDashboardPage.test.tsx`).

---

### Batch 3 — Commerce Integrity & Catalog Visibility
**Target Findings:** `FUNC-003`, `FUNC-004`, `FUNC-005`, `FUNC-006`, `FUNC-007`  
**Why Third:** Unifies listing visibility, offer counterparty integrity, direct checkout rules, and cancellation restitution cleanly.

- **Changes:**
  1. `backend/app/listings/repository.py`, `backend/app/listings/service.py`, `backend/app/orders/service.py`:
     - Treat `(STATUS_ACTIVE, STATUS_PARTIALLY_FULFILLED)` uniformly as publicly visible & purchasable when `is_deleted is False`, `available_quantity > 0`, `expires_at > now`, and farmer `account_status == "active" and verification_status == "verified"` (`FUNC-003`, `FUNC-004`).
     - Allow valid farmer transitions from `partially_fulfilled` (`-> active`, `-> paused`, `-> closed`) when stock/expiry rules pass (`FUNC-003`).
     - Reject suspended non-admin owners from accessing draft/closed private listing details or private listing images (`403`) (`FUNC-004`).
  2. `backend/app/offers/service.py`: Require `{current_user.role, recipient.role} == {"farmer", "buyer"}` on `create_offer`, and validate `offer.sender` is `active` + `verified` inside `accept_offer` (`FUNC-005`).
  3. `backend/app/orders/service.py`:
     - Require `current_user.role == "buyer"` (`admin` cannot place direct commercial orders as `buyer_id`) (`FUNC-006`).
     - Validate `listing.expires_at > now`, `listing.farmer` active + verified, and post-rounding `total_amount > Decimal("0.00")` (`422` instead of PG constraint `500`) (`FUNC-006`).
     - In `cancel_order`, clamp restored `available_quantity` safely against `listing.initial_quantity` (recording the exact net restored delta in `InventoryAdjustment` without violating `chk_listings_available_quantity`), and preserve `closed`/expired/`is_deleted` status when listing is soft-deleted or expired (`FUNC-007`).
- **Verification Tests:** Targeted listings, offers, direct orders, product images, and PG module 3/4 tests.

---

### Batch 4 — Database Locking, Transaction Boundaries, Scoped Idempotency & Alembic Alignment
**Target Findings:** `SEC-010`, `DB-002`, `DB-003`, `DB-004`  
**Why Fourth:** Depends on finalized service boundaries before issuing the single Phase B2 reversible Alembic migration and locking verification.

- **Changes:**
  1. `backend/app/requirements/service.py`: Remove `for_update=True` from `get_requirement_detail` (`DB-002`).
  2. `backend/app/notifications/service.py`, `backend/app/verification/service.py`, `backend/app/reports/service.py`, `backend/app/reviews/service.py`: Add `commit: bool = True` default? Wait — better: add `commit: bool = False` option or explicit `commit: bool = False` for transactional callers (`VerificationService`, `ReportService`, `ReviewService`) and `commit: bool = True` only when standalone! Actually even cleaner: audit every direct caller (`reports`, `reviews`, `verification` are the ONLY external callers; internal convenience helpers in `notifications/service.py` can forward `commit=commit`) so external multi-step services pass `commit=False` and own their single atomic `self.db.commit()`, eliminating premature partial commits cleanly (`DB-003`).
  3. `backend/app/chat/repository.py` & `backend/app/chat/service.py`: Add `for_update=True` to `get_contact_share_request_by_id` inside `respond_to_contact_sharing` (`DB-003`).
  4. `backend/app/transporters/service.py` & `backend/app/transporters/repository.py` & `backend/app/models/transporter_connection.py`:
     - Acquire locks strictly in `Tier 1 (Offer)` -> `Tier 2 (Order)` order across `create_connection_request`, `accept_connection_request`, `decline_connection_request`, `cancel_connection_request`, `approve_assignment`, `reject_assignment` (`DB-003`).
     - Prevent overlapping duplicate active requests across `(order_id, transporter_id)` / `(offer_id, transporter_id)` regardless of which commercial party initiates, and serialize/enforce standalone duplicate uniqueness (`DB-003`).
  5. `backend/app/models/order.py`, `backend/app/orders/repository.py`, `backend/app/orders/service.py`, `backend/app/models/chat.py`, `backend/alembic/env.py`, new reversible Alembic migration:
     - Scope `orders` idempotency uniqueness to `(buyer_id, idempotency_key)` (partial unique index `WHERE idempotency_key IS NOT NULL`) + persist/compare canonical request payload fingerprint (`idempotency_payload_hash` or deterministic check) so mismatched payloads with the same key return `409 Conflict`, foreign keys don't leak `403`, and concurrent last-stock idempotent retries replay cleanly via PG `IntegrityError` recovery (`SEC-010`).
     - Align `ContactShareRequest.__table_args__` (`uq_contact_share_pending_conv`) with both `postgresql_where` and `sqlite_where`, ensure migration/SQLite dialect parity (`sqlite_where` on partial unique indexes), and add SQLite dialect default compilation support (`gen_random_uuid()` / `now()`) in `backend/alembic/env.py` so fresh SQLite `alembic upgrade head` passes (`DB-004`).
- **Verification Tests:** `test_alembic_config.py` (including fresh SQLite `upgrade head` + downgrade test on isolated temp SQLite), `test_orders_api.py`, `test_postgres_module4.py` (PG direct-order idempotency race + cross-buyer same key), `test_postgres_transporters.py` (`Offer -> Order` lock ordering & duplicate request concurrency), `test_postgres_module5.py` / contact share concurrency, `test_requirements_api.py` (`GET` no-lock assertion). **Apply Alembic upgrade head ONLY to `agridirect_module3_test` + verify `SELECT current_database() == 'agridirect_module3_test'` first.**

---

### Batch 5 — Full-Stack Integration Contracts & Frontend UX
**Target Findings:** `INT-002`, `INT-003`  
**Why Fifth:** Wires frontend routes, guards, profile editing, authenticated media/proof downloads, search params, and notification polling to the stabilized Batch 1–4 API contracts.

- **Changes:**
  1. `frontend/src/pages/LandingPage.tsx` & `frontend/src/components/guards/RequireRole.tsx`: Route `transporter` users cleanly to `/dashboard/transporter` (`INT-002`).
  2. `backend/app/orders/repository.py`, `backend/app/orders/service.py`, frontend order UI (`OrderDetailModal.tsx` / `OrdersPage.tsx`):
     - Allow transporters to list and view details of orders where `Order.transporter_id == current_user.id` (`GET /api/v1/orders` and `GET /api/v1/orders/{id}`), while guarding buyer/farmer commercial mutations strictly to buyer/farmer (`INT-002`).
  3. `frontend/src/pages/ProfilePage.tsx`, `frontend/src/api/transporters.ts`, `frontend/src/types/transporter.ts`:
     - Add full transporter profile view & update form on `ProfilePage.tsx` (using `transportersApi.updateMyProfile`) (`INT-002`).
     - Fix `transportersApi.updateMyProfile` return type (`TransporterProfile` matching `PATCH /transporters/me`), and ensure `TransportRequestStatus` matches all backend statuses (`INT-002`).
  4. `frontend/src/api/client.ts` (or dedicated media helpers in `orders.ts`, `payments.ts`, `listings.ts`), `OrderDetailModal.tsx`, `PaymentHistoryModal.tsx`, listing preview/image UI:
     - Fetch protected order images, payment proofs, and owner draft listing images via `downloadBlob` with `Authorization` header and clean `URL.revokeObjectURL` cleanup (`INT-003`).
     - Update `frontend/src/api/listings.ts:searchMarketplace` to emit `location_state` and `location_city` query parameters matching `backend/app/listings/routes.py` (`INT-003`).
  5. `backend/app/notifications/routes.py` & `frontend/src/components/notifications/NotificationBell.tsx`: Use `get_current_permitted_user` on read-only notification endpoints (`GET /notifications`, `GET /notifications/unread-count`) and handle restricted user UX cleanly without `403` toast spam (`INT-003`).
- **Verification Tests:** Vitest tests for `LandingPage`, `RequireRole`, `ProfilePage` (transporter), `OrderDetailModal` & `PaymentHistoryModal` blob loading, `listings` API filter params, `NotificationBell` restricted user, plus backend tests for transporter `GET /orders` visibility & permitted notification reads.

---

### Batch 6 — Testing Completeness & Infrastructure Entrypoint Hardening
**Target Findings:** `TEST-001`, `INFRA-002`  
**Why Sixth:** Finalizes CI/container migration entrypoint hygiene and closes all remaining test/coverage gaps across all remediated B2 modules.

- **Changes:**
  1. `.dockerignore`, `backend/docker-entrypoint.sh`, `backend/Dockerfile`: Add root `.dockerignore`, configure `backend/docker-entrypoint.sh` (`set -e; alembic upgrade head; exec uvicorn app.main:app ...`) with LF line endings and executable bit in `backend/Dockerfile` (`INFRA-002`; Docker runtime execution deferred per host constraint).
  2. `frontend/src/pages/TransporterRegisterPage.test.tsx`: Complete assertions verifying `authStore.registerTransporter` invocation payload and rendered post-submit confirmation (`TEST-001`).
  3. Add backend mocked-repository unit tests (`tests/test_b2_unit_services.py`) and `httpx.AsyncClient` ASGI integration tests (`tests/test_b2_async_api.py`) covering key B2 security/functional contracts (`TEST-001`).
  4. Extend `frontend/e2e/smoke.spec.ts` / `run_e2e_backend.py` to cover transporter redirect/orders/profile and authenticated payment/order workflow checks (`TEST-001`).
  5. Verify Python `trace`/unittest coverage or inspect coverage tooling availability honestly without violating offline/global-install rules.

---

## Acceptance Criteria for Phase B2 Closure
1. All `20` `OPEN` and `2` `PARTIALLY RESOLVED` High-severity findings verified remediated with targeted regression tests.
2. Zero regressions across existing backend SQLite/unit (`888+`), Alembic (`9+`), isolated PostgreSQL (`agridirect_module3_test`, `74+`), frontend ESLint, `check:i18n`, `tsc --noEmit`, Vitest (`483+`), Vite build, and Playwright E2E suites.
3. Pre-existing dirty files (`test_postgres_module8.py`, `test_postgres_module9.py`, `AGRIDIRECT_PHASE_B1_GITHUB_SYNC_REPORT.md`, and the two anomalous root files) completely untouched; `git status` clean of unintended changes; nothing staged, committed, or pushed; `agridirect_db` untouched.
