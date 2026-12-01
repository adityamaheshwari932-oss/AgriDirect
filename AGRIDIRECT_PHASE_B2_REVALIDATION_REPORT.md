# AgriDirect — Phase B2 High-Severity Revalidation Report

**Branch:** `fix/stabilization-phase-1`  
**Baseline HEAD:** `0e1a0a37babc6ca3ee95883a702629b872a6ab17` (synced with `origin/fix/stabilization-phase-1`)  
**Source Audit Reference:** Phase A Comprehensive System Audit (`22` High-Severity Defects)  
**Pre-existing Dirty State Preserved:** `backend/tests/test_postgres_module8.py`, `backend/tests/test_postgres_module9.py`, `AGRIDIRECT_PHASE_B1_GITHUB_SYNC_REPORT.md`, and both anomalous root-level files (`") implement descriptive market analytics"`, `tatus --short`).

---

## Executive Revalidation Summary

All **22 High-Severity defects** from the Phase A Comprehensive System Audit were independently revalidated against the live repository state after Phase B1 remediation and B1 Closure:

| Revalidation Classification | Count | Finding IDs |
|---|---:|---|
| **OPEN** | **20** | `SEC-003`, `SEC-004`, `SEC-005`, `SEC-006`, `SEC-007`, `SEC-008`, `SEC-009`, `SEC-010`, `FUNC-003`, `FUNC-004`, `FUNC-005`, `FUNC-006`, `FUNC-007`, `FUNC-008`, `FUNC-009`, `DB-002`, `DB-003`, `DB-004`, `INT-002`, `INT-003` |
| **PARTIALLY RESOLVED** | **2** | `TEST-001`, `INFRA-002` |
| **RESOLVED BY B1** | **0** | — |
| **NOT REPRODUCIBLE** | **0** | — |
| **SUPERSEDED** | **0** | — |
| **Total Revalidated** | **22** | — |

---

## Complete 22-Finding Revalidation Register

### 1. Security Findings (`SEC-003` .. `SEC-010`)

#### `SEC-003`
- **Original Audit ID:** `SEC-003` (Security — HIGH)
- **Original Summary:** All 15 authenticated transporter endpoints use `get_current_user` (ignoring `account_status`); `restricted` accounts can log in and mutate transporter/order state; `get_optional_current_user` in `listings` and `requirements` ignores `account_status`.
- **Live Verification Evidence:** Verified in `backend/app/transporters/routes.py:59-321` (every route injects `Depends(get_current_user)`), `backend/app/auth/service.py:263` (`if user.account_status in ("suspended", "blocked"):`), `backend/app/listings/routes.py:60-70`, and `backend/app/requirements/routes.py:53-64` (`get_optional_current_user` calls `get_current_user` without checking `account_status == "active"`).
- **Classification:** `OPEN`
- **Remaining Gap:** Restricted/suspended/blocked JWT holders can still call transporter routes directly until gated with `get_current_active_user` / `require_transporter` / `require_verified_transporter`, and optional auth on listings/requirements still passes inactive/restricted callers as authenticated users.
- **Affected Files & Symbols:** `backend/app/transporters/routes.py` (`get_my_profile`, `update_my_profile`, service-area & connection-request routes, `coordinate_order_transport`), `backend/app/listings/routes.py` (`get_optional_current_user`), `backend/app/requirements/routes.py` (`get_optional_current_user`), `backend/app/auth/service.py` (`authenticate_user` / `restricted` policy).
- **Reproduction Path:** Restrict or suspend a transporter user via admin, keep their existing JWT, and `PATCH /api/v1/transporters/me` or `POST /api/v1/transporters/connection-requests/{id}/accept` -> succeeds instead of HTTP `403`.
- **Regression Risk:** Switching transporter routes must keep role-aware endpoints (`create/list/cancel/approve/reject` connection requests, `coordinate_order_transport`) open to active buyers/farmers/transporters while blocking restricted/suspended/blocked accounts; note that `restricted` read-only access to `/users/me` and notifications (`get_current_permitted_user`) must be preserved if already expected by existing tests.
- **Required Fix Scope:** Use `get_current_active_user` / `require_transporter` / `require_verified_transporter` appropriately across all 15 `transporters/routes.py` endpoints, enforce `account_status == "active"` in `get_optional_current_user` (`listings` and `requirements` routes), and ensure restricted accounts cannot authenticate into active marketplace mutation flows or obtain active JWTs if policy forbids restricted login (check existing auth restricted tests first).

#### `SEC-004`
- **Original Audit ID:** `SEC-004` (Security — HIGH)
- **Original Summary:** Unauthenticated `GET /api/v1/transporters/{profile_id}` returns PII (`phone_number`, `vehicle_registration_number`, `service_areas`) for unverified, rejected, suspended, or blocked accounts.
- **Live Verification Evidence:** Verified in `backend/app/transporters/repository.py:35-45` (`get_profile_by_id` filters only `TransporterProfile.id == profile_id`) and `backend/app/transporters/service.py:248-277` (`get_transporter_by_id` returns `TransporterDetailRead` whenever `profile` exists without inspecting `profile.user.account_status` or `profile.user.verification_status`).
- **Classification:** `OPEN`
- **Remaining Gap:** Any caller knowing/enumerating a `profile_id` retrieves phone number, license plate, and service areas for unverified or suspended providers.
- **Affected Files & Symbols:** `backend/app/transporters/repository.py` (`get_profile_by_id` or new `get_public_profile_by_id`), `backend/app/transporters/service.py` (`get_transporter_by_id`).
- **Reproduction Path:** Register a transporter (status `unverified`, `account_status=active` or `suspended`) and issue unauthenticated `GET /api/v1/transporters/{profile_id}` -> returns HTTP `200` with full `phone_number` and `vehicle_registration_number`.
- **Regression Risk:** Low; `GET /transporters/me` uses `get_profile_by_user_id`, not `get_profile_by_id`.
- **Required Fix Scope:** Filter public lookup strictly on `User.account_status == "active"` and `User.verification_status == "verified"`, returning `404` otherwise.

#### `SEC-005`
- **Original Audit ID:** `SEC-005` (Security — HIGH)
- **Original Summary:** Upload validation uses `or` (`if ext == ... or content_type == ...`), allowing mismatched extension + MIME/magic uploads across verification, payments, and chat; payments and chat omit Pillow image validation.
- **Live Verification Evidence:** Verified in `backend/app/verification/storage.py:49-72` (`validate_file_signature`), `backend/app/payments/storage.py:70-87` (`validate_payment_file_signature`), and `backend/app/chat/storage.py:93-131` (`validate_chat_file_signature`). None of the three verify exact `(ext, content_type, signature)` tuple agreement, and payments/chat never invoke `PIL.Image` validation.
- **Classification:** `OPEN`
- **Remaining Gap:** Uploading `payload.pdf` with `Content-Type: image/jpeg` + `%PDF-` bytes passes `ext == ".pdf"` check while storing spoofed MIME or vice versa; corrupt/bomb PNG/JPEG/WebP images in payments/chat are accepted uninspected.
- **Affected Files & Symbols:** `backend/app/verification/storage.py`, `backend/app/payments/storage.py`, `backend/app/chat/storage.py`.
- **Reproduction Path:** `POST` multipart upload with filename `fake.jpg`, `content_type="application/pdf"`, and `%PDF-1.4...` bytes -> `ext` and `content_type` mismatch bypasses validation in `validate_file_signature`.
- **Regression Risk:** Legitimate `image/jpg` vs `image/jpeg` alias handling (if any existing tests send valid extensions/MIMEs); define canonical extension-to-allowed-MIME map accurately (e.g., `.jpg`/`.jpeg` -> `image/jpeg`, `.png` -> `image/png`, `.webp` -> `image/webp`, `.pdf` -> `application/pdf`, etc.).
- **Required Fix Scope:** Enforce strict format-tuple matching (`ext`, `content_type`, and magic signature must belong to the same canonical format) across verification, payments, and chat storage services, plus Pillow `verify()` + pixel/dimension bounds for image uploads in payments and chat.

#### `SEC-006`
- **Original Audit ID:** `SEC-006` (Security — HIGH)
- **Original Summary:** Verification document upload permits unlimited 10 MB uploads per user/submission with zero count limit and no deletion/orphan cleanup mechanism.
- **Live Verification Evidence:** Verified in `backend/app/verification/service.py:127-216` (`upload_document`) and `backend/app/verification/storage.py:75-197`. No document count limit check exists before `self.storage.save_upload(upload_file)`, and superseded/rejected submissions never remove/clean stale files or orphaned files.
- **Classification:** `OPEN`
- **Remaining Gap:** Authenticated unverified users can fill server disk via repeated 10 MB uploads against a single pending submission or repeated submission cycles.
- **Affected Files & Symbols:** `backend/app/verification/service.py`, `backend/app/verification/repository.py`, `backend/app/verification/storage.py`, `backend/app/verification/routes.py`, `backend/app/core/config.py`.
- **Reproduction Path:** Loop `POST /api/v1/users/me/verification/documents` > 10 times with 10 MB files -> all succeed with unbounded disk growth.
- **Regression Risk:** Ensure multi-document KYC test flows (typically 1–5 docs per submission) succeed cleanly under reasonable defaults (e.g., max 10 documents per submission / active cap), and allow applicants to delete/replace documents on `pending`/`unverified` submissions cleanly.
- **Required Fix Scope:** Add configurable per-submission/per-user document upload limits (reject with `400`/`422`), support document deletion on unreviewed pending submissions (`DELETE /users/me/verification/documents/{doc_id}` + storage cleanup), and clean up stale files safely when submissions are superseded or purged.

#### `SEC-007`
- **Original Audit ID:** `SEC-007` (Security / Privacy — HIGH)
- **Original Summary:** Public analytics discloses unsuppressed `concluded_demand_audit` (plus mixes units when active demand empty), single-buyer `average_target_price`, and unsuppressed asking prices/extrema on `listed_supply`.
- **Live Verification Evidence:** Verified in `backend/app/analytics/service.py:300-340` (`ListedSupplySummary` sets `average_asking_price`, `min_asking_price`, `max_asking_price` unmasked and hardcodes `min_price_suppressed=False, max_price_suppressed=False` even when `qty_suppressed=True` or single/two farmers dominate) and `770-829` (`ActiveDemandSummary.average_target_price` averages `target_prices` even when `< 3` buyers set target prices or buyer dominance triggers; `ConcludedDemandAudit` exposes exact `appr_vol`, `appr_cnt`, `res_vol` with zero k-anonymity/dominance check and mixed units when `active_unit is None`).
- **Classification:** `OPEN`
- **Remaining Gap:** Single buyer/farmer pricing and exact historical fulfilled quantities remain exposed in `/api/v1/analytics/market-summary`.
- **Affected Files & Symbols:** `backend/app/analytics/service.py`, `backend/app/analytics/repository.py`, `backend/app/analytics/schemas.py`.
- **Reproduction Path:** Query `GET /api/v1/analytics/market-summary` on a slice where 3 farmers list produce with 1 farmer supplying >50% volume -> `total_listed_quantity` is `None`, but exact `min_asking_price`, `max_asking_price`, and `average_asking_price` leak; similarly for 1-buyer target price and concluded fulfillment audit.
- **Regression Risk:** Must preserve Phase B1 analytics contract compatibility (`INT-001`) so `AnalyticsDashboardPage` & existing analytics schema fields do not break.
- **Required Fix Scope:** Apply `k >= 3` / `< 50%` dominance / extrema suppression consistently to `ListedSupplySummary` prices (`avg/min/max`), `ActiveDemandSummary.average_target_price` (`distinct_buyers_with_price >= 3` and not dominated), and `ConcludedDemandAudit` (suppress counts/volumes if distinct buyers `< 3` or no active `unit` filter disambiguation, banding instead of exact figures when suppressed).

#### `SEC-008`
- **Original Audit ID:** `SEC-008` (Security — HIGH)
- **Original Summary:** All 15 chat endpoints depend on `get_current_active_user` instead of `require_verified_user`; `target_user` verification/active standing is skipped for listing/requirement-initiated threads.
- **Live Verification Evidence:** Verified in `backend/app/chat/routes.py:54-392` (all 15 endpoints depend on `get_current_active_user`) and `backend/app/chat/service.py:145-215` (only checks `verification_status == "verified"` for farmer on `requirement_id`; buyers/farmers unverified can initiate listing/order/general chats, and `target_user` is not checked in listing/requirement branches).
- **Classification:** `OPEN`
- **Remaining Gap:** Violates `AGENTS.md` mandatory rule: "Unverified users cannot create listings, offers, orders, or chats".
- **Affected Files & Symbols:** `backend/app/chat/routes.py`, `backend/app/chat/service.py`.
- **Reproduction Path:** Authenticate as an unverified active buyer or farmer and call `POST /api/v1/chat/conversations` -> succeeds (`201`) instead of `403`.
- **Regression Risk:** Existing chat unit/integration tests that might create conversations using unverified fixtures; any affected test fixtures must reflect verified participants per business rules (`AGENTS.md` rule 10: never weaken business rules).
- **Required Fix Scope:** Switch chat endpoints in `chat/routes.py` to `require_verified_user` and verify both initiator and target user have `account_status == "active"` and `verification_status == "verified"` in `ChatService`.

#### `SEC-009`
- **Original Audit ID:** `SEC-009` (Security — HIGH)
- **Original Summary:** `ChatService.send_message_with_attachment` skips `order_id` existence/participation validation and skips message blank/length checks.
- **Live Verification Evidence:** Verified in `backend/app/chat/service.py:509-549` (`send_message_with_attachment` writes `order_id=order_id` and `content=content or ...` straight into `create_message` without verifying `Order` exists or belongs to `(conv.farmer_id, conv.buyer_id)`, nor validating `content` length).
- **Classification:** `OPEN`
- **Remaining Gap:** Cross-tenant `order_id` can be linked in another conversation's attachment message, or nonexistent `order_id` triggers FK `IntegrityError` HTTP `500`, or oversized message content bypasses `MessageCreate` limits.
- **Affected Files & Symbols:** `backend/app/chat/service.py`, `backend/app/chat/routes.py`, `backend/app/chat/schemas.py`.
- **Reproduction Path:** `POST /api/v1/chat/conversations/{conv_id}/messages/attachment` with an unrelated user's `order_id` (or random UUID) -> attaches foreign `order_id` or crashes with HTTP `500`.
- **Regression Risk:** Low; reuse existing text-message validation helper.
- **Required Fix Scope:** Validate `order_id` ownership (`order.farmer_id == conv.farmer_id and order.buyer_id == conv.buyer_id`, `400`/`404`) and validate/normalize message `content` length before saving attachment bytes to disk.

#### `SEC-010`
- **Original Audit ID:** `SEC-010` (Security — HIGH)
- **Original Summary:** Global `orders.idempotency_key` unique index leaks third-party key existence (`403` oracle), ignores payload mismatch on idempotent replay, and concurrent last-stock retry raises `400` before `IntegrityError` replay recovery.
- **Live Verification Evidence:** Verified in `backend/app/models/order.py:150-155` (`idempotency_key` has column-level `unique=True`), and `backend/app/orders/service.py:352-473` (looks up global `get_by_idempotency_key` returning `403` if another buyer used the same UUID/string, skips payload comparison on replay, and runs stock check before duplicate handling during race).
- **Classification:** `OPEN`
- **Remaining Gap:** Any buyer sending an idempotency key previously used by another buyer learns it was taken (`403` oracle); changing quantity/items with the same key silently returns the old order; last-unit concurrent retry errors instead of replaying created order.
- **Affected Files & Symbols:** `backend/app/models/order.py`, `backend/app/orders/repository.py`, `backend/app/orders/service.py`, new reversible Alembic migration (`alembic/versions/`).
- **Reproduction Path:** Buyer A creates an order with `Idempotency-Key: k1`; Buyer B submits order with `Idempotency-Key: k1` -> Buyer B receives `403` revealing Buyer A used `k1`.
- **Regression Risk:** Requires schema change (`orders.idempotency_key` global unique -> partial unique index `(buyer_id, idempotency_key) WHERE idempotency_key IS NOT NULL` + optional `request_payload_hash` or payload validation). Must verify Alembic migration reversibility cleanly on `agridirect_module3_test` + SQLite, NEVER touching `agridirect_db`.
- **Required Fix Scope:** Replace global unique index with per-buyer composite partial unique constraint `(buyer_id, idempotency_key)`, validate payload equivalence on replay (`409 Conflict` / `422` on mismatch), and check idempotency before failing out-of-stock / recover cleanly on `IntegrityError`.

---

### 2. Functional Findings (`FUNC-003` .. `FUNC-009`)

#### `FUNC-003`
- **Original Audit ID:** `FUNC-003` (Functional — HIGH)
- **Original Summary:** `OfferService.accept_offer` sets `listing.status = "partially_fulfilled"`, causing catalog search, listing detail, image reads, direct orders, and status transitions to hide/reject listings that still have remaining stock.
- **Live Verification Evidence:** Verified in `backend/app/offers/service.py:678` (`listing.status = STATUS_CLOSED if listing.available_quantity == 0 else STATUS_PARTIALLY_FULFILLED`), `backend/app/listings/repository.py:178` (`ProduceListing.status == STATUS_ACTIVE`), and `backend/app/listings/service.py:241, 517, 641` + `orders/service.py:371` checking only `STATUS_ACTIVE`.
- **Classification:** `OPEN`
- **Remaining Gap:** Accepting an offer for part of a listing's inventory orphans all remaining unsold inventory from marketplace search, detail pages, images, and direct checkout.
- **Affected Files & Symbols:** `backend/app/offers/service.py`, `backend/app/listings/repository.py`, `backend/app/listings/service.py`, `backend/app/orders/service.py`.
- **Reproduction Path:** Farmer has listing with 100 kg; buyer makes offer for 40 kg; farmer accepts offer -> `available_quantity=60`, `status="partially_fulfilled"` -> disappears from `GET /api/v1/listings` and `POST /api/v1/orders` rejects purchase.
- **Regression Risk:** Check whether existing tests assert `listing.status == "partially_fulfilled"` or `STATUS_PARTIALLY_FULFILLED`! If tests expect `partially_fulfilled` status value when partially fulfilled via offer, then treating `(STATUS_ACTIVE, STATUS_PARTIALLY_FULFILLED)` uniformly as publicly visible, purchasable, and farmer-transitionable (`-> paused/closed`) preserves state semantics AND fixes the inventory blackhole cleanly! Let's inspect `test_offers*.py` / `test_listings*.py` before deciding!
- **Required Fix Scope:** Ensure remaining-stock listings remain visible in `search_public_listings`, `get_listing_detail`, image reads, `create_direct_order`, and farmer status/update workflows consistently.

#### `FUNC-004`
- **Original Audit ID:** `FUNC-004` (Functional — HIGH)
- **Original Summary:** `ListingService.get_listing_detail` and listing image access omit `expires_at`, `available_quantity`, and farmer `account_status`/`verification_status` checks; suspended owners still access draft listings & private images.
- **Live Verification Evidence:** Verified in `backend/app/listings/service.py:220-247, 503-525, 627-655` (public detail/images check only `listing.status == STATUS_ACTIVE` and ignore `expires_at`, `available_quantity`, and farmer standing; owner access allows suspended owners).
- **Classification:** `OPEN`
- **Remaining Gap:** Public callers can view expired/0-stock/suspended-farmer listings directly by UUID; suspended farmers can view private draft listing images.
- **Affected Files & Symbols:** `backend/app/listings/service.py`.
- **Reproduction Path:** Suspend farmer or let `expires_at` pass, then call unauthenticated `GET /api/v1/listings/{id}` -> returns HTTP `200` instead of `404`.
- **Regression Risk:** Low; align public helper criteria cleanly with `search_public_listings`.
- **Required Fix Scope:** Extract unified `_is_listing_publicly_visible(listing)` check enforcing `not is_deleted`, purchasable status, `available_quantity > 0`, `expires_at > now`, farmer `account_status == "active"`, and farmer `verification_status == "verified"`, and block suspended non-admin owners from draft/private reads (`403`).

#### `FUNC-005`
- **Original Audit ID:** `FUNC-005` (Functional — HIGH)
- **Original Summary:** `OfferService.create_offer` allows farmers to send offers to `transporter`/`admin` recipients (`buyer_id`); `accept_offer` never validates offer sender's current `account_status`/`verification_status`.
- **Live Verification Evidence:** Verified in `backend/app/offers/service.py:304-321` (`current_user.role == recipient.role` lets `farmer` target `transporter`/`admin` via `elif current_user.role == "farmer": buyer_id = recipient.id`) and `519-550` (`accept_offer` validates only `current_user`, never `offer.sender`).
- **Classification:** `OPEN`
- **Remaining Gap:** Offers and resulting Orders can be created with non-buyer `transporter`/`admin` as `buyer_id`, and suspended/unverified senders can have offers accepted into active orders.
- **Affected Files & Symbols:** `backend/app/offers/service.py`.
- **Reproduction Path:** Verified farmer calls `POST /api/v1/offers` with verified transporter's `recipient_id` -> creates offer; transporter could accept creating Order with transporter as buyer.
- **Regression Risk:** Low; validate `{current_user.role, recipient.role} == {"farmer", "buyer"}` cleanly.
- **Required Fix Scope:** Strictly require `{current_user.role, recipient.role} == {"farmer", "buyer"}` on offer creation, and verify `offer.sender` is active and verified inside `accept_offer` before lock/order creation.

#### `FUNC-006`
- **Original Audit ID:** `FUNC-006` (Functional — HIGH)
- **Original Summary:** `OrderService._ensure_active_verified(required_role="buyer")` permits `admin` to place commercial direct orders as `buyer_id`; `create_direct_order` lacks `listing.expires_at` and farmer standing checks + `total_amount <= 0` check.
- **Live Verification Evidence:** Verified in `backend/app/orders/service.py:119` (`if required_role and user.role != required_role and user.role != "admin":`) and `349-398` (no check on `listing.expires_at`, farmer `account_status == "active"` / `verification_status == "verified"`, or `total_amount > 0` after 2-decimal rounding).
- **Classification:** `OPEN`
- **Remaining Gap:** Admins can purchase produce directly (`buyer_id=admin.id`), expired or suspended-farmer listings can be ordered directly, and micro-quantities (`0.001 * 0.01 = 0.00`) crash PG `chk_orders_total_positive` with HTTP `500`.
- **Affected Files & Symbols:** `backend/app/orders/service.py`.
- **Reproduction Path:** Verified buyer orders expired listing or `qty=0.001, price=0.01` -> passes validation and hits DB constraint HTTP `500` (or creates order on expired listing).
- **Regression Risk:** Check if any test uses an admin user to call buyer-restricted vs multi-role endpoints; `_ensure_active_verified` for `required_role="buyer"` on direct checkout must allow `buyer` only, while multi-role reads can pass `required_role=None`.
- **Required Fix Scope:** Remove `admin` commercial buyer bypass in direct order creation, enforce `listing.expires_at > now`, farmer `active` + `verified`, and `total_amount > Decimal("0.00")` (`422`/`400`) cleanly.

#### `FUNC-007`
- **Original Audit ID:** `FUNC-007` (Functional — HIGH)
- **Original Summary:** `OrderService.cancel_order` increments `available_quantity += outstanding_net_deduction` without clamping/checking `initial_quantity` (`chk_listings_available_quantity` HTTP `500`) and reactivates soft-deleted or expired listings.
- **Live Verification Evidence:** Verified in `backend/app/orders/service.py:722-728` (blindly restores `available_quantity += restore_qty` and flips `listing.status` to `active` without checking `initial_quantity`, `listing.is_deleted`, or `listing.expires_at`).
- **Classification:** `OPEN`
- **Remaining Gap:** Cancelling an order after farmer inventory reduction or amendment triggers `chk_listings_available_quantity` HTTP `500`; cancelling an order on an expired or soft-deleted listing revives it to `active`.
- **Affected Files & Symbols:** `backend/app/orders/service.py`, `backend/app/models/listing.py`.
- **Reproduction Path:** Create order (50 kg), farmer later reduces `initial_quantity` or listing expires/soft-deletes, then cancel order -> `500 IntegrityError` or expired/deleted listing becomes `active`.
- **Regression Risk:** Ensure `InventoryAdjustment` ledger stays mathematically truthful if `restore_qty` is bounded by `initial_quantity - available_quantity` (or `initial_quantity` handled explicitly) and check expired/soft-deleted listing preservation.
- **Required Fix Scope:** Guard restitution against `initial_quantity` (restoring up to `initial_quantity - available_quantity` cleanly with accurate `InventoryAdjustment` delta/notes or adjusting safely without violating `available_quantity <= initial_quantity`) and keep `is_deleted` / expired listings `closed`.

#### `FUNC-008`
- **Original Audit ID:** `FUNC-008` (Functional — HIGH)
- **Original Summary:** `TransporterService` allows `admin` substitution across commercial/transporter actions (even skipping transporter verification on accept), and `coordinate_order_transport` lets admin/buyer/farmer set `transport_status="delivered"` forcing `order.delivery_status = "completion_marked"`.
- **Live Verification Evidence:** Verified in `backend/app/transporters/service.py:296-363, 638, 675, 939-944, 1437` (`admin` is permitted to create connection requests, accept bypassing `verification_status != "verified"`, decline, cancel, and set `transport_status="delivered"` which forces `order.delivery_status = "completion_marked"` bypassing `OrderService` lifecycle checks).
- **Classification:** `OPEN`
- **Remaining Gap:** Admin can impersonate any farmer/buyer/transporter in bilateral transport state transitions, and any party can prematurely mark order delivery complete via `coordinate_order_transport`.
- **Affected Files & Symbols:** `backend/app/transporters/service.py`.
- **Reproduction Path:** Buyer or Admin calls `POST /api/v1/orders/{order_id}/transport-coordination` with `transport_status="delivered"` on a `pending`/`disputed` order -> forces `delivery_status = "completion_marked"`.
- **Regression Risk:** Verify existing transporter tests (`test_transporter_*.py`) to ensure no legitimate admin read endpoints are broken while commercial/transporter actions enforce strict participant roles.
- **Required Fix Scope:** Remove `admin` commercial/transporter impersonation from `create/accept/decline/cancel` connection requests and `coordinate_order_transport`; restrict `transport_status` transitions to the assigned verified transporter only and remove unilateral mutation of `order.delivery_status` (or enforce proper state machine + block terminal orders).

#### `FUNC-009`
- **Original Audit ID:** `FUNC-009` (Functional — HIGH)
- **Original Summary:** `ReportService.admin_moderate_report` has a dead `== "open"` guard allowing terminal `action_taken`/`dismissed` reports to be reopened/flipped, and omits `with_for_update()`.
- **Live Verification Evidence:** Verified in `backend/app/reports/service.py:249-270` (line `258` uses `get_by_id` without `FOR UPDATE`; line `266` checks `moderate_in.status == REPORT_STATUS_OPEN`, which can never be reached after line `249` restricts target status to `under_review|action_taken|dismissed`, allowing `dismissed` -> `under_review` / `action_taken`).
- **Classification:** `OPEN`
- **Remaining Gap:** Terminal moderation decisions are silently reversible and subject to lost-update races.
- **Affected Files & Symbols:** `backend/app/reports/service.py`, `backend/app/reports/repository.py`.
- **Reproduction Path:** Moderate report to `dismissed`, then send `PATCH` / moderate to `under_review` -> succeeds with `200` instead of `409 Conflict`.
- **Regression Risk:** Low.
- **Required Fix Scope:** Lock `UserReport` `with_for_update()` and reject any transition once `report.status in ("action_taken", "dismissed")` (`409 Conflict`).

---

### 3. Database & Alembic Findings (`DB-002` .. `DB-004`)

#### `DB-002`
- **Original Audit ID:** `DB-002` (Database / Concurrency — HIGH)
- **Original Summary:** Unauthenticated `GET /api/v1/requirements/{id}` executes `for_update=True`, acquiring row locks on public reads and blocking concurrent offers/approvals/updates.
- **Live Verification Evidence:** Verified in `backend/app/requirements/service.py:199` (`self.repository.get_requirement_by_id(requirement_id, include_deleted=True, for_update=True)`) and `backend/app/requirements/repository.py:72-73`.
- **Classification:** `OPEN`
- **Remaining Gap:** Public read path holds exclusive `SELECT ... FOR UPDATE` row locks under PostgreSQL.
- **Affected Files & Symbols:** `backend/app/requirements/service.py` (`get_requirement_detail`).
- **Reproduction Path:** Unauthenticated `GET /api/v1/requirements/{id}` inside active transaction blocks concurrent `OfferService.accept_offer` locking that requirement.
- **Regression Risk:** None; `get_requirement_detail` is read-only.
- **Required Fix Scope:** Remove `for_update=True` from `RequirementService.get_requirement_detail` and add regression test verifying read-only lookup does not request row locks.

#### `DB-003`
- **Original Audit ID:** `DB-003` (Database / Concurrency — HIGH)
- **Original Summary:** `respond_to_contact_sharing` lacks `FOR UPDATE`; `NotificationService.create_notification` prematurely commits caller transactions; `TransporterService` locks `Order` before `Offer` (violating Tier 1 -> Tier 2 hierarchy) and standalone transport requests have duplicate race.
- **Live Verification Evidence:** Verified in:
  - `backend/app/chat/service.py:643` (`get_contact_share_request_by_id` has no `FOR UPDATE`),
  - `backend/app/notifications/service.py:107` (`self.db.commit()` inside `create_notification`),
  - `backend/app/transporters/service.py:629, 666, 926, 932, 1434-1435` (`lock_order` called before `lock_offer`/`get_offer_by_id`, plus standalone duplicate request check lacks lock/DB partial unique protection).
- **Classification:** `OPEN`
- **Remaining Gap:** Multi-step service callers invoking `NotificationService.create_notification` commit mid-transaction prematurely, `Offer -> Order` lock order is inverted in `TransporterService`, and `respond_to_contact_sharing` can race approve vs reject.
- **Affected Files & Symbols:** `backend/app/chat/service.py`, `backend/app/chat/repository.py`, `backend/app/notifications/service.py`, `backend/app/transporters/service.py`.
- **Reproduction Path:** Concurrent `approve` + `reject` on same contact share request in PG -> double update without serialization; concurrent `Offer` lock (Tier 1) vs `TransporterService` `Order -> Offer` (Tier 2 -> Tier 1) -> deadlock hazard.
- **Regression Risk:** Check callers of `NotificationService.create_notification`! Standalone route/direct callers expecting `create_notification` to persist must keep working cleanly while in-transaction service callers pass `commit=False` (or default `commit: bool = False` and audit every caller!). Inspect every call site of `create_notification` before changing default.
- **Required Fix Scope:** Add `FOR UPDATE` on `ContactShareRequest` (+ participant/conversation serialization if approving), add `commit: bool = False` support cleanly with caller audit, enforce `Offer` (Tier 1) before `Order` (Tier 2) in `TransporterService`, and serialize/prevent duplicate standalone transport requests cleanly.

#### `DB-004`
- **Original Audit ID:** `DB-004` (Database / Alembic — HIGH)
- **Original Summary:** `uq_contact_share_pending_conv` is omitted from `ContactShareRequest.__table_args__` and `f6a1b2c3d4e5:69-75` omits `sqlite_where`; all migrations emit PostgreSQL-only `gen_random_uuid()`/`now()` breaking fresh SQLite Alembic installs.
- **Live Verification Evidence:** Verified in `backend/app/models/chat.py:468-479` (missing `uq_contact_share_pending_conv` index) and `backend/alembic/versions/f6a1b2c3d4e5_create_contact_share_and_update_chat.py:69-75` (only `postgresql_where`, no `sqlite_where`). Also `gen_random_uuid()`/`now()` in migrations require dialect handling on SQLite `upgrade head`.
- **Classification:** `OPEN`
- **Remaining Gap:** Model metadata drifts from Alembic (`autogenerate` noise), and SQLite `Base.metadata.create_all` vs Alembic behavior diverges cleanly unless fixed.
- **Affected Files & Symbols:** `backend/app/models/chat.py`, `backend/alembic/versions/f6a1b2c3d4e5_create_contact_share_and_update_chat.py` / reversible revision, `backend/alembic/env.py`, `backend/tests/test_alembic_config.py`.
- **Reproduction Path:** Create two sequential contact share requests in one SQLite conversation (reject 1st, create 2nd) under Alembic-migrated SQLite -> unconditional unique index blocks 2nd request; running fresh `alembic upgrade head` on SQLite fails on `gen_random_uuid()`.
- **Regression Risk:** Never mutate already-applied production migration history incompatibly without ensuring both fresh `upgrade head` and existing PG schemas align; inspect `test_alembic_config.py` and existing `alembic/versions` carefully and test on `agridirect_module3_test` + temp SQLite DB only.
- **Required Fix Scope:** Define `uq_contact_share_pending_conv` consistently on `ContactShareRequest.__table_args__` with both `postgresql_where` and `sqlite_where`, fix `sqlite_where` on partial unique indexes in models/migrations cleanly, and enable clean SQLite `alembic upgrade head` testing via dialect-safe default compilation/handling in `alembic/env.py`.

---

### 4. Integration Findings (`INT-002` .. `INT-003`)

#### `INT-002`
- **Original Audit ID:** `INT-002` (Integration — HIGH)
- **Original Summary:** Broken Transporter UX & contracts: `LandingPage` redirects transporters to `/dashboard/buyer`, `RequireRole` bounces to `/`, `GET /orders` returns `[]` for transporters (`orders/repository.py:223-250`), `ProfilePage` lacks transporter form, `transporters.ts:42-46` return type mismatches backend, and `TransportRequestStatus` misses `"approved"` if needed (note: check both backend status strings and frontend alignment!).
- **Live Verification Evidence:** Verified in `frontend/src/pages/LandingPage.tsx:80, 117` (no `user.role === "transporter"` branch, defaults to `/dashboard/buyer`), `frontend/src/components/guards/RequireRole.tsx:46-52` (falls through to `/` for transporters), `backend/app/orders/repository.py:236-244` (`Order.buyer_id == user_id` or `Order.farmer_id == user_id`, excluding `Order.transporter_id == user_id`), `frontend/src/pages/ProfilePage.tsx` (imports only `BuyerProfileUpdate` / `FarmerProfileUpdate`), and `frontend/src/api/transporters.ts:42-46` (types `PATCH /transporters/me` response as `TransporterDetail` instead of `TransporterProfile` returned by `routes.py:68`).
- **Classification:** `OPEN`
- **Remaining Gap:** Transporters clicking Dashboard on landing land on `/dashboard/buyer` which `RequireRole` bounces to `/`; `/dashboard/orders` shows zero assigned orders for transporters; `/profile` cannot display/edit transporter profile.
- **Affected Files & Symbols:** `frontend/src/pages/LandingPage.tsx`, `frontend/src/components/guards/RequireRole.tsx`, `frontend/src/pages/ProfilePage.tsx`, `frontend/src/api/transporters.ts`, `frontend/src/types/transporter.ts`, `backend/app/orders/repository.py`, `backend/app/orders/service.py`.
- **Reproduction Path:** Log in as a transporter -> visit `/` -> click Dashboard -> navigates to `/dashboard/buyer` -> bounced back to `/`. Visit `/orders` or `/dashboard/orders` -> `GET /api/v1/orders` returns `[]` even for orders where `order.transporter_id == user.id`.
- **Regression Risk:** Ensure assigned transporters viewing `/orders` only see their assigned orders (read-only transport view, never commercial buyer/farmer order mutation buttons) and do not break buyer/farmer filtering.
- **Required Fix Scope:** Route transporters to `/dashboard/transporter` in `LandingPage.tsx` and `RequireRole.tsx`; include `Order.transporter_id == user_id` in `orders/repository.py` (when caller is transporter) + verify detail access/schema; add transporter profile section/editor in `ProfilePage.tsx`; align `updateMyProfile` return type in `transporters.ts` & `TransportRequestStatus` in `transporter.ts` with backend schemas.

#### `INT-003`
- **Original Audit ID:** `INT-003` (Integration — HIGH)
- **Original Summary:** Protected order photos & payment proofs use raw `<img>`/`<a>` failing `401`; `frontend/src/api/listings.ts:61-66` sends `?state=`/`?city=` dropped by FastAPI `Query(alias="location_state")` (`listings/routes.py:165-166`); `NotificationBell` polls `/notifications/unread-count` every 30s triggering `403` spam on `restricted` users (`notifications/routes.py:67`).
- **Live Verification Evidence:** Verified in `frontend/src/components/orders/OrderDetailModal.tsx:729-741` (`<a href={img.image_url}>` + `<img src={img.image_url}>`), `frontend/src/components/payments/PaymentHistoryModal.tsx:233` (`<a href={paymentsApi.getProofUrl(p.id)}>`), `frontend/src/api/listings.ts:61-66` vs `backend/app/listings/routes.py:165-166`, and `frontend/src/components/notifications/NotificationBell.tsx:22-32` vs `backend/app/notifications/routes.py:46-126` (`Depends(get_current_active_user)`).
- **Classification:** `OPEN`
- **Remaining Gap:** Authenticated order photos & payment proofs fail in browser with `401 Unauthorized`; marketplace location state/city filters silently ignored by backend; restricted users hit repeated `403` errors every 30 seconds.
- **Affected Files & Symbols:** `frontend/src/components/orders/OrderDetailModal.tsx`, `frontend/src/components/payments/PaymentHistoryModal.tsx`, `frontend/src/api/listings.ts`, `backend/app/listings/routes.py` (or keep alias + support both? Note `search_marketplace` uses `alias="location_state"`!), `backend/app/notifications/routes.py`, `frontend/src/components/notifications/NotificationBell.tsx`, `frontend/src/components/listings/ListingImagesSection` (check draft listing image reads as well).
- **Reproduction Path:** Open an order with uploaded photo or recorded payment proof in browser -> `<img>` / `<a href>` lacks `Authorization: Bearer ...` header -> `401`. Filter marketplace by state -> backend returns unfiltered results.
- **Regression Risk:** Must revoke temporary `blob:` URLs cleanly on modal close/unmount (`FE-002` discipline).
- **Required Fix Scope:** Use authenticated blob-fetch (`client.downloadBlob`) with cleanup for protected order images, draft listing images (for owner), and payment proofs; align `listings.ts` query params (`location_state`, `location_city`) with `listings/routes.py`; permit `get_current_permitted_user` on notification read endpoints (and/or pause polling if `account_status !== "active"` as appropriate).

---

### 5. Testing & Infrastructure Findings (`TEST-001`, `INFRA-002`)

#### `TEST-001`
- **Original Audit ID:** `TEST-001` (Testing — HIGH)
- **Original Summary:** Zero `httpx.AsyncClient` & mocked-repo unit tests; direct order idempotency race tested on SQLite mock only; hardcoded `pg_test_utils` URL crashing on empty DB; zero coverage tooling (`>=80%`); assertionless `TransporterRegisterPage.test.tsx:70-91`; 66/80 untested components; blind i18n tests.
- **Live Verification Evidence:** Commit `3fecf34` in B1 already added `frontend/e2e/smoke.spec.ts`, `test_postgres_module4.py` PG concurrency tests, `AnalyticsDashboardPage.test.tsx` real-contract tests, and `i18n-integrity.test.ts`; `pg_test_utils.py` already handles PG test DB discovery safely. However, inspected live files confirm remaining gaps:
  - `backend/requirements.txt` and `backend/pyproject.toml` omit `pytest-cov` (`backend` coverage `>=80%` unmeasured).
  - `frontend/package.json` omits `@vitest/coverage-v8`.
  - `backend/tests/` has zero `httpx.AsyncClient` usage (`Select-String` returned empty).
  - `frontend/src/pages/TransporterRegisterPage.test.tsx:70-91` still clicks submit without asserting `authStore.registerTransporter` was called with form data or checking the rendered post-submit UI.
- **Classification:** `PARTIALLY RESOLVED`
- **Remaining Gap:** Missing assertion in `TransporterRegisterPage.test.tsx`, missing `httpx.AsyncClient` integration route tests & mocked-repository unit tests for remediated B2 services, missing PG idempotency race test on scoped `(buyer_id, idempotency_key)`, missing component tests for newly updated UI flows (`ProfilePage` transporter section, `OrderDetailModal`/`PaymentHistoryModal` authenticated blobs, `RequireRole`), and missing coverage tooling/verification (`pytest-cov` / `@vitest/coverage-v8` if offline wheel availability permits — check local env constraints cleanly).
- **Affected Files & Symbols:** `backend/tests/*`, `backend/pyproject.toml`, `backend/requirements.txt`, `frontend/src/pages/TransporterRegisterPage.test.tsx`, `frontend/src/**/__tests__/*`, `frontend/e2e/smoke.spec.ts`.
- **Reproduction Path:** Run `TransporterRegisterPage.test.tsx` — last test passes even if form submission handler does nothing; search `backend/tests` for `AsyncClient` -> 0 matches.
- **Regression Risk:** Adding new tests must run cleanly in isolated offline CI without requiring external network downloads unless installed or mocked cleanly.
- **Required Fix Scope:** Fix `TransporterRegisterPage.test.tsx` post-submit assertions; add mocked-repository unit tests and `httpx.AsyncClient` integration tests; add PG direct-order per-buyer idempotency race test on `agridirect_module3_test`; add Vitest + Playwright regression tests for all B2 UI/integration fixes; enable/measure coverage where packages are available (or check/report package availability honestly).

#### `INFRA-002`
- **Original Audit ID:** `INFRA-002` (Infrastructure — HIGH)
- **Original Summary:** No `.dockerignore` (exposing `.env` to `COPY . .`), `backend/Dockerfile` never runs `alembic upgrade head`, `.env.example` sets `VITE_API_BASE_URL=http://localhost:8000` (missing `/api/v1`), `docker-compose.yml` omits `PRODUCT_IMAGES_DIR`.
- **Live Verification Evidence:** Commit `3c6a695` in B1 already resolved 4 of 5 sub-items: created `backend/.dockerignore` (21 lines) & `frontend/.dockerignore` (11 lines), fixed `.env.example` `VITE_API_BASE_URL=/api/v1`, added `PRODUCT_IMAGES_DIR: uploads/products` to `docker-compose.yml`, and updated `backend/Dockerfile` `mkdir -p`. Verified live remaining gaps: no root `.dockerignore` exists (`Test-Path .dockerignore == False`), and `backend/Dockerfile:39-41` runs `uvicorn` without executing `alembic upgrade head`.
- **Classification:** `PARTIALLY RESOLVED`
- **Remaining Gap:** Missing root `.dockerignore` (protection if built from repo root context) and missing automatic `alembic upgrade head` pre-start step in `backend/Dockerfile` entrypoint/CMD (note: Docker runtime itself remains deferred in this environment without Docker CLI, so Docker container execution cannot be run locally and must be verified by file inspection / entrypoint script syntax).
- **Affected Files & Symbols:** `.dockerignore`, `backend/Dockerfile`, optional `backend/docker-entrypoint.sh`.
- **Reproduction Path:** Inspect `backend/Dockerfile` lines 35–41 -> `CMD ["uvicorn", ...]` never runs `alembic upgrade head`.
- **Regression Risk:** Low; ensure entrypoint script runs `alembic upgrade head && exec uvicorn ...` cleanly with POSIX LF line endings and executable permissions in Dockerfile (`chmod +x`).
- **Required Fix Scope:** Add root `.dockerignore` and configure `backend/Dockerfile` to run `alembic upgrade head` cleanly before starting `uvicorn` (noting Docker runtime test remains deferred locally per Phase B1/B2 constraint).
