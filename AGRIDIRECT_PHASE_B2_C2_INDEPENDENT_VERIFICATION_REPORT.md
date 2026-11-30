# AgriDirect — Phase B2-C2 Independent Verification Report

**Audit Mode:** Strictly Read-Only Independent Verification  
**Scope:** ONLY `DB-003`, `DB-004`, `INT-002` (Phase B2-C3 / coverage / Docker excluded)  
**Branch / HEAD:** `fix/stabilization-phase-1` @ `0e1a0a37babc6ca3ee95883a702629b872a6ab17`  
**Effective PostgreSQL Test URL Verified:** `postgresql+psycopg://agridirect_app:***@localhost:5432/agridirect_module3_test` (`VERIFIED_PG_DB=agridirect_module3_test`, `PG_HEAD=g8b9c0d1e2f3`)  
**Development Database (`agridirect_db`):** **NEVER ACCESSED**

---

## 1. Executive Verdict

**Overall B2-C2 Verdict: `PASS`**

All three scoped **Phase B2-C2** findings (`DB-003`, `DB-004`, `INT-002`) are **`VERIFIED RESOLVED`** by independent inspection of source code, ORM metadata, Alembic migrations, live isolated PostgreSQL schema state, frontend UI components, and executed verification suites across PostgreSQL (`15 passed`), SQLite/API & Alembic (`93 passed`), and Frontend (`lint`, `check:i18n`, `tsc --noEmit`, `23` targeted Vitest tests passed).

*(Note: This `PASS` covers the scoped Phase B2-C2 remediation; Phase B2-C3 / remaining backlog — quantitative test coverage `TEST-001`, live Docker verification `INFRA-002`, and the preserved pre-existing `tests/test_postgres_module9.py:407` `SEC-007` contract conflict — remain outside B2-C2 scope.)*

| Finding ID | Scope | Independent Verdict | Key Verification Evidence |
|---|---|---|---|
| `DB-003` | Notification `commit` + post-commit email dispatch & offer/order transport overlap/single-approval enforcement | **VERIFIED RESOLVED** | `backend/app/notifications/service.py:66-149,291-477`; `models/transporter_connection.py:164-200`; `transporters/{repository,service}.py`; `offers/service.py:686-703`; `g8b9c0d1e2f3`; `test_postgres_b2_c2_concurrency.py` (`3/3`) |
| `DB-004` | SQLite/PostgreSQL partial-index parity, `requirement_approval.py` & `Message.order_id` FK parity, and collision-safe B2 downgrade | **VERIFIED RESOLVED** | `models/requirement_approval.py:71-110,221-235`; `models/chat.py:127,309`; `f7a8b9c0d1e2:75-105`; `g8b9c0d1e2f3`; live PG inspect (`APP_IDX`, `MSG_FKS`); `test_b2_c2_remediation.py`; `test_alembic_config.py` |
| `INT-002` | Transporter `OrderDetailModal` commercial hiding & transport-status controls, `OrdersPage` labels, `ProfilePage` `experience_years` + null clearing | **VERIFIED RESOLVED** | `OrderDetailModal.tsx:96-170,835-942,1024-1305`; `OrdersPage.tsx:145-395`; `ProfilePage.tsx:274-320,798-810,1319-1339`; `transporter.ts:79-82`; 23 locales; `b2-c2-integration.test.tsx`; `i18n-integrity.test.ts` |

---

## 2. Independent Finding Verification

### `DB-003` — Notification Transaction Handling & Transporter-Request Overlap
- **Verdict:** **`VERIFIED RESOLVED`**
- **Notification Side-Effect & Transaction Inspection:**
  - `backend/app/notifications/service.py:291-477`: all 9 `notify_*` domain helpers (`notify_verification_status_change`, `notify_offer_received`, `notify_counter_offer_received`, `notify_offer_accepted`, `notify_offer_rejected`, `notify_order_status_change`, `notify_amendment_proposed`, `notify_payment_recorded`, `notify_payment_acknowledged`) accept `*, commit: bool = True` and forward `commit=commit` cleanly to `create_notification`.
  - `backend/app/notifications/service.py:66-148`: `create_notification` attaches idempotent SQLAlchemy `after_commit` / `after_rollback` session hooks (`_register_session_email_hooks`) and queues emails in `self.db.info["_pending_notification_emails"]` for real `Session` objects. Emails execute **only** in `_after_commit` after `commit()` succeeds, and are discarded in `_after_rollback` on rollback. For mocked non-`Session` objects with `commit=True`, `_dispatch_email_queue` runs strictly after `self.db.commit()`. A repository scan confirmed `begin_nested()` is not used anywhere in `backend/app/`.
- **Transporter-Request Overlap & Concurrent Serialization Inspection:**
  - `backend/app/transporters/service.py:655-765`: `create_connection_request` peeks `order_peek.source_offer_id` when `order_id` is supplied without `offer_id`, locks Tier 1 `Offer` before Tier 2 `Order` (including `lock_order_by_source_offer_id` when an offer-only request targets an accepted offer), resolves canonical `order_id` + `offer_id`, rejects deals that already have an approved provider (`find_approved_request_for_deal`, HTTP `409`), and rejects duplicate/overlapping active or approved requests across `(order_id, offer_id, transporter_id)` (`find_existing_pending_request`, HTTP `409`).
  - `backend/app/transporters/service.py:1250-1370` (`approve_assignment`) preserves bilateral counterparty consent (neither requester nor transporter may self-approve; counterparty role is strictly verified) and prevents dual approved providers (`find_approved_request_for_deal` + DB partial unique indexes).
  - `backend/app/offers/service.py:686-703`: links pre-existing `offer_id` transport requests (`order_id IS NULL`) onto newly generated `Order` records and carries forward prior bilateral counterparty approval if already approved.
  - Database-level enforcement verified in both ORM (`models/transporter_connection.py:164-200`) and live PostgreSQL `pg_indexes`: `uq_transport_req_offer_transporter_active`, `uq_transport_req_offer_single_approved`, `uq_transport_req_order_single_approved`, `uq_transport_req_order_transporter_active`, `uq_transport_req_standalone_active`.
  - Real concurrent multi-threaded PG verification passed (`tests/test_postgres_b2_c2_concurrency.py` `3/3` on `agridirect_module3_test`).
- **Minor Observation (Non-Blocking):** `OfferService.accept_offer` locks `Offer` (`L523`) before touching `TransportConnectionRequest` (`L686-703`), whereas `TransporterService.approve_assignment` locks `ConnectionRequest` (`L1154`) before `Offer` (`L1160`), which could raise a recoverable PostgreSQL deadlock abort only if a counterparty approves a pre-acceptance offer-level request at the exact instant another party accepts the same offer. Constraint integrity remains protected.

### `DB-004` — SQLite / PostgreSQL Model Parity & Upgrade/Downgrade Safety
- **Verdict:** **`VERIFIED RESOLVED`**
- **Parity Inspection:**
  - `backend/app/models/requirement_approval.py`: redundant `index=True` flags on `requirement_id`, `order_id`, and `reviewed_by_user_id` removed; `idx_req_approvals_buyer_pending` and `idx_req_approvals_reviewed_by` both include `sqlite_where` matching migration `d4e5f6a1b2c3`. Live PostgreSQL inspection confirmed exact index set `['idx_req_approvals_buyer_pending', 'idx_req_approvals_order', 'idx_req_approvals_requirement_status', 'idx_req_approvals_reviewed_by', 'uq_requirement_fulfillment_approvals_order_item_id']`.
  - `backend/app/models/chat.py:127,309`: `Conversation.order_id` retains `fk_conversations_order_id` and `Message.order_id` uses `fk_messages_order_id`, matching migration `f6a1b2c3d4e5` and live PostgreSQL FK inspection (`['fk_messages_order_id', 'messages_conversation_id_fkey', 'messages_sender_id_fkey']`).
- **Migration Upgrade / Populated-Table Downgrade Verification:**
  - `backend/alembic/versions/f7a8b9c0d1e2_phase_b2_constraints_and_idempotency.py:75-105`: `downgrade()` checks for duplicate non-null `orders.idempotency_key` rows; restores `unique=True` when clean, or falls back safely to `unique=False` with a logged warning when cross-buyer duplicates exist—preserving all `Order` rows and keys intact.
  - `backend/alembic/versions/g8b9c0d1e2f3_phase_b2_c2_db_constraints_and_parity.py`: forward-only revision cleanly backfills `offer_id` on offer-linked order requests before creating the partial unique indexes, and reverses cleanly in `downgrade()`.
  - Executed disposable SQLite test (`test_b2_c2_remediation.py::test_db004_model_parity_and_disposable_db_downgrade_with_collisions`) verified `upgrade head -> seed cross-buyer colliding idempotency_keys & overlapping transport constraint check -> downgrade e6a1b2c3d4f5 (2 order keys preserved, idx_orders_idempotency_key non-unique) -> upgrade head` plus `test_alembic_config.py` (`9/9`) and `test_b2_batch4_db_and_alembic.py`. Live `agridirect_module3_test` verified at `PG_HEAD=g8b9c0d1e2f3`.

### `INT-002` — Transporter Frontend Integration & Role-Specific Order Behavior
- **Verdict:** **`VERIFIED RESOLVED`**
- **Frontend & API Contract Inspection:**
  - `frontend/src/components/orders/OrderDetailModal.tsx`:
    - `L98-120`: when `user?.role === "transporter"`, skips buyer/farmer-only `ordersApi.listAmendments(orderId)` and `paymentsApi.getOrderPaymentSummary(orderId)` calls, preventing 404 requests on modal open.
    - `L460-472, L945-1285`: hides `+ Record Payment` (now strictly `isBuyerOwner`), `Payment History`, `PaymentSummaryCard`, `+ Propose Amendment`, `Rate Deal`, `DealTransportSection`, buyer/farmer `Delivery Coordination`, `Audit Ledger`, `Trade Slip` / `Print Slip`, `Message Counterparty`, `Report`, `Cancel Order`, and `Confirm Order` from transporter viewers without weakening any backend API checks.
    - `L155-169, L244-283, L835-942`: adds **Transporter Dispatch & Transit Controls** solely for `isAssignedTransporter` (`user.role === "transporter" && order.transporter_id === user.id`), calling `transportersApi.coordinateOrderTransport` (`PATCH /api/v1/orders/{id}/transport-coordination`) with exact backend-permitted transitions (`Mark In Transit` for `none`/`assigned`; `Mark Physically Delivered` and `Cancel Transport` for `none`/`assigned`/`in_transit`; disabled when `order.status` is `cancelled`/`completed`/`disputed`, `transport_status` is `delivered`/`cancelled`, or account unverified; dispatch notes disabled when `completed`/`cancelled`).
  - `frontend/src/pages/OrdersPage.tsx:147-395`: replaces `"Verified Producer"` with `"Farmer ↔ Buyer Hauling"` and renders `Transit Status` badges (`Assigned`, `In Transit`, `Delivered`, `Cancelled`) + transporter empty/subtitle text across desktop and mobile views.
  - `frontend/src/pages/ProfilePage.tsx:274-320,798-810,1319-1339` & `frontend/src/types/transporter.ts:79-82`: displays `Logistics Experience`, exposes numeric `Experience (Years)` input (`min="0"`) with validation, and sends `null` for cleared nullable `operating_states`/`bio` matching backend `TransporterProfileUpdate.model_dump(exclude_unset=True)`.
  - `frontend/src/i18n/`: `check:i18n` (`0` missing keys across 21 namespaces) and `i18n-integrity.test.ts` pass across all 23 locales (`2181` keys). *(Newly added keys in non-English locales use English fallback text pending human translation, tracked in `localization-audit-status.json`.)*

---

## 3. Independently Executed Verification Suite

| Check | Command | Database Target | Result | Passed | Failed | Exit Code |
|---|---|---|---|---:|---:|---:|
| **Live PG Schema Inspection + PG Concurrency & Transporter Tests** | Verified `PG_TEST_DB_URL` -> `VERIFIED_PG_DB=agridirect_module3_test`, `PG_HEAD=g8b9c0d1e2f3`; `.venv\Scripts\python.exe -m pytest tests/test_postgres_b2_c2_concurrency.py tests/test_postgres_b2_concurrency.py tests/test_postgres_transporters.py --tb=short` | Isolated PG `agridirect_module3_test` | **PASS** | 15 | 0 | `0` |
| **SQLite / API & Disposable Alembic Migration Tests** | `.venv\Scripts\python.exe -m pytest tests/test_b2_c2_remediation.py tests/test_alembic_config.py tests/test_b2_batch4_db_and_alembic.py tests/test_transporter_marketplace_and_connections.py tests/test_notifications_api.py tests/test_offers_api.py --tb=short` | Isolated in-memory & tmp disposable SQLite DBs | **PASS** | 93 | 0 | `0` |
| **Frontend ESLint, i18n, `tsc --noEmit` & Targeted Vitest** | `npm run lint && npm run check:i18n && npx tsc --noEmit && npx vitest run src/b2-c2-integration.test.tsx src/b2-integration.test.tsx src/pages/OrdersPage.test.tsx src/pages/ProfilePage.test.tsx src/i18n/i18n-integrity.test.ts --pool=forks` | N/A | **PASS** (`5` Vitest files) | 23 | 0 | `0` |

---

## 4. Git State & Preservation Check

- **Branch:** `fix/stabilization-phase-1`
- **HEAD:** `0e1a0a37babc6ca3ee95883a702629b872a6ab17`
- **Staged Changes (`git diff --cached --stat`):** **None** (`0` staged files; nothing committed or pushed).
- **Working-Tree Summary (`git status --short`):** `188` entries (including the 23 updated locale files for `delivery.json`, `orders.json`, `validation.json`).
- **Pre-Existing Preservation Confirmed:** `backend/tests/test_postgres_module8.py`, `backend/tests/test_postgres_module9.py` (diff unchanged: `71` lines), `AGRIDIRECT_PHASE_B1_GITHUB_SYNC_REPORT.md`, prior B2/C1 reports, and both pre-existing anomalous root files remain intact and unmodified by this verification.
- **Only Artifact Created by This Verification:** `AGRIDIRECT_PHASE_B2_C2_INDEPENDENT_VERIFICATION_REPORT.md`.
