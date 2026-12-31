# Phase 3 plan: devices, device credentials and broker verification (G-BRK)

- **Status:** **Proposed, awaiting the user's review of the security-critical design (§4).** No Phase 3 implementation has started.
- **Date:** 2026-12-31 · **Branch:** `phase-3/devices`, cut from `main` at `8bfefdb` (Phase 2 closed, D-35).
- **Authorised by the user (2026-12-31):** "Phase-3". Taken as authorisation to start Phase 3 with the same first step as Phase 2: architecture review and plan only.
- **Inputs:** SRS FR-DEV-001…008, ADR-0002 (Mosquitto + dynsec, UR-3), ADR-0005 (isolation), ADR-0011 (toolchain), MQTT_CONTRACT, DATA_MODEL §3.2, API_SPEC "Devices", AUTHZ_MODEL §2.1/§5, TEST_STRATEGY (T-DEV-*, T-BRK-*), THREAT_MODEL (TH-11, TH-12, TH-15, TH-16), ROADMAP Phase 3 (exit includes **gate G-BRK**), and the Phase 1–2 code on `main`.

## 1. Scope
**In scope (ROADMAP Phase 3):**
- devices and metric definitions;
- the lifecycle FSM (`provisioning → active ⇄ suspended → decommissioned`);
- a `BrokerAdmin` port with a Mosquitto Dynamic Security adapter;
- device credential issue and rotation (secret shown once);
- the reconciler;
- device UI;
- simulator provisioning of demo devices;
- **G-BRK:** the broker verification suite T-BRK-001…005 as permanent integration tests.

**Out of scope:** the ingest consumer, validation, quarantine and persistence (Phase 4), connectivity detection from `last_seen_at` (Phase 4), live views (Phase 5), and TLS listeners (Phase 8).

**Exit evidence:**
- T-DEV-001…009 green;
- the credential is never retrievable after issue;
- **G-BRK: T-BRK-001…005 green**;
- the generated cross-tenant suite also covers every device route.

## 2. Review findings
| # | Finding | Effect | Resolution |
|---|---|---|---|
| F-1 | `mosquitto_ctrl dynsec init` leaves the plugin's default ACL access (subscribe, receive, etc.) as configured by the image defaults. ADR-0002 requires `defaultACLAccess` all deny. The current init script does not set it, and nothing verifies it | **security gap** | bootstrap sets every default to deny; T-BRK-002 asserts it, plus a startup self-check by the adapter |
| F-2 | No `iotn-ingest` broker client or role exists yet, but G-BRK (Phase 3 exit) needs it for the shared-subscription tests | gap | bootstrap creates `iotn-ingest` (subscribe `$share/ingest/iotn/v1/d/+/telemetry` and `/status` only), with its password from `.env` (`IOTN_MQTT_INGEST_PASSWORD`) |
| F-3 | There is no MQTT client library yet. ADR-0011 names `paho-mqtt 2.x` | dependency | S3-4 |
| F-4 | ADR-0002 has the API call `createClient` / `setClientPassword`, so the api process needs the broker **admin** credential (full dynsec control) | **security posture** | S3-1 |
| F-5 | The reconciler must see every device's state across tenants. ADR-0005 names the BYPASSRLS platform pool for it, which would put platform DB credentials into the `worker` process | **security posture** | S3-2 |
| F-6 | Rotation: dynsec `setClientPassword` changes the password but does **not** disconnect the live session. ADR-0002 requires the session to be kicked | design detail | rotation = `setClientPassword`, then `disableClient` (kicks), then `enableClient` while the device is still `active`; T-BRK-001 verifies the kick |
| F-7 | The two-system write order is under-specified. If the broker succeeds but the DB fails, a broker password can exist with no DB credential row; the reverse leaves a DB row the broker doesn't know | design gap | §3.3 ordering and recovery, T-DEV-009 |
| F-8 | `max_inflight_messages 100` in `mosquitto.conf` vs Receive Maximum 1,000 in MQTT_CONTRACT §7 | doc/config mismatch (Phase 4 concern) | recorded; T-BRK-005 measures the effective limit; fixed in the Phase 4 consumer work |
| F-9 | The secret travels to the broker over plain MQTT inside the Compose network (local only). Deployed TLS is Phase 8 | accepted for local (RR-05) | recorded; the adapter refuses a non-TLS broker URL when `IOTN_ENV=prod` |
| F-10 | FR-DEV-008 (simulator provisions and publishes) needs a demo tenant and an identity that can create devices, but no public sign-up exists | design gap | S3-5 |
| F-11 | T-BRK-003 / T-BRK-005 must restart the broker during tests | test infrastructure | integration tests control the Compose `mosquitto` service (local and CI only; isolated test topics and clients) |

## 3. Proposed architecture

### 3.1 Module and data
- **Module `devices`:**
  - `repository.py` (tenant-scoped), `service.py`;
  - `lifecycle.py` (pure FSM);
  - `broker.py` (the `BrokerAdmin` port);
  - `dynsec.py` (the Mosquitto adapter: request/response on `$CONTROL/dynamic-security/v1`, correlation ids, timeouts);
  - `reconciler.py`.
- **Migration 0009** (DATA_MODEL §3.2):
  - `devices`: `UNIQUE(organization_id, external_id)`, external-id CHECK, tags GIN, version, connectivity `never_seen`;
  - `metric_definitions`: composite FK `(organization_id, device_id)`, key CHECK, UCUM unit, bounds;
  - `device_credentials`: metadata only (fingerprint, created_at, created_by, revoked_at), one active per device. **No secret or hash is stored anywhere in our DB** (FR-DEV-006);
  - `device_status_events`.
  - All tables: FORCE RLS plus least-privilege grants. The platform role gets no access to device tables (D-8).
- **API** (AUTHZ §2.1, already catalogued): devices list/create/get/patch, `transitions`, `credentials` (issue and rotate; the secret is returned **once** with `Cache-Control: no-store`), metrics, `connection-info` (host, port, topics; never a secret), status events.

### 3.2 Lifecycle FSM (FR-DEV-007), validated in the service, audited, with broker effects
| Transition | Broker effect |
|---|---|
| create → `provisioning` | none (no broker client yet) |
| issue credential (any non-decommissioned state) | `createClient` (first time) or `setClientPassword` + kick (rotation). The client is **disabled** unless the device is `active` |
| `provisioning → active` | `enableClient` (requires an issued credential) |
| `active → suspended` | `disableClient` (kicks the session) |
| `suspended → active` | `enableClient` |
| `active` / `suspended` → `decommissioned` (terminal) | `deleteClient`; the credential row is revoked; history is kept |

### 3.3 Two-system write order (F-7)
1. The DB intent row is written first, in a tenant transaction, as a `device_status_events` row or a credential row with state `pending`.
2. The broker command runs, with a timeout (5 s). Broker down → 503 `broker_unavailable`.
3. The DB is finalised.

**Credential issue:**
- generate the secret in memory;
- insert the credential metadata as `pending`;
- `setClientPassword` / `createClient`;
- mark it active and revoke the previous one;
- return the secret.

If the broker step fails, the pending row is deleted. If the final DB step fails after the broker succeeded, the device's broker client stays **disabled**, and the reconciler disables any client whose DB credential isn't active. A secret is never usable without its DB record. The secret exists only in memory and in the single HTTP response: never logged, never stored.

**Reconciler (every 5 min and at start):**
- lists dynsec clients;
- disables or deletes any client that is not an active device with an active credential;
- re-enables `active` devices that drifted;
- reports drift metrics;
- idempotent by device UUID.

### 3.4 Device and tenant security (TH-11, TH-12, TH-16)
- The username, client id and topic all carry the device UUID. The **organisation is never taken from the topic** (MQTT_CONTRACT §2).
- Each device gets its own dynsec role, allowing publish only to its own `telemetry` and `status` topics. It has no subscribe rights, and retained publishing is off broker-wide.
- `connection-info` and every device response are tenant-scoped (404 cross-tenant). The generated suite (T-IAM-005-*) gains device, metric and credential fixtures.

## 4. Decisions needing your approval (security-critical)
| Id | Question | Options | Recommendation |
|---|---|---|---|
| **S3-1** | Where does the broker **admin** credential live (F-4)? | (a) api process, confined to `devices.dynsec` (import-linter, like P2-6), used only by device credential/lifecycle routes; (b) only the worker, with the api enqueuing broker commands (needs the Phase 4 outbox first, delays Phase 3) | **(a)**, matching ADR-0002. The credential reaches the api service only, never ingest; is read only in `devices.dynsec`; is never logged |
| **S3-2** | How does the reconciler read every device's state (F-5)? | (a) a narrow `SECURITY DEFINER` function `iotn_device_broker_states()` returning (device id, state, has active credential) only, run by the worker as `iotn_app`; (b) the BYPASSRLS platform pool in the worker (ADR-0005 text) | **(a)**: tighter than the ADR text, because no BYPASSRLS credential enters the worker. It changes how ADR-0005 says the reconciler gets access, so it needs your approval and is recorded as an implementation note |
| **S3-3** | Credential rotation semantics | (a) immediate cut-over: the old secret stops working, and the live session is kicked (ADR-0002, residual risk RR-03); (b) dual-secret grace period | **(a)**, as approved in ADR-0002. Confirming it because devices go offline until they are updated |
| **S3-4** | MQTT client dependency (F-3) | `paho-mqtt` 2.x (EPL-2.0 / EDL-1.0, Eclipse Foundation; named in ADR-0011) | **Approve**, with version pinning, licence check and vulnerability audit (as for P2-12). The asyncio wrapper choice for Phase 4 (SP-2) stays open |
| **S3-5** | Simulator identity and demo tenant (F-10) | (a) `iotnexus dev seed-demo` creates a LOCAL DEMO org and an engineer account. It refuses any env but `local`, prints the demo password once, and labels the devices "Simulated device"; the simulator then uses the normal API; (b) the simulator writes devices directly to the DB | **(a)**: exercises the real API, permissions and audit path |

**Lower-consequence choices** (I'll proceed with these unless you object):
- broker restarts inside the integration tests (F-11);
- the dynsec default-deny bootstrap and adapter self-check (F-1);
- the `iotn-ingest` client created at bootstrap (F-2).

## 5. Work packages (each ends green on lint, types, unit and integration)
| WP | Content |
|---|---|
| 3.0 | Approved dependency; broker settings (`IOTN_MQTT_*`, confined); bootstrap hardening (default deny, `iotn-ingest`); dynsec adapter with request/response, timeouts and self-check |
| 3.1 | **G-BRK first:** T-BRK-001…005 against the pinned broker, so the ingestion assumptions are proven before building on them |
| 3.2 | Migration 0009 plus RLS, grants and composite-FK catalogue tests |
| 3.3 | Device service: CRUD, external-id rules, metric definitions, lifecycle FSM with audit (T-DEV-001…005, T-DEV-007) |
| 3.4 | Credential issue/rotate, two-system order, broker effects per transition (T-DEV-006, T-DEV-009) |
| 3.5 | Reconciler in the worker, plus the definer function (S3-2), drift metrics |
| 3.6 | Cross-tenant suite fixtures for device routes; connection-info |
| 3.7 | Simulator provisioning and publish (S3-5, T-DEV-008); demo seed |
| 3.8 | Device UI: list, detail, create, lifecycle, credential shown once with a copy affordance, metric definitions; all five data states; E2E |
| 3.9 | OpenAPI contract, docs, traceability, threat-model re-run, PHASE_3_REPORT |

## 6. Risks
| # | Risk | Mitigation |
|---|---|---|
| R3-1 | dynsec behaviour differs from the docs (kick, default ACLs, `$share` queuing) | G-BRK runs first (WP3.1); a disproved assumption leads to a superseding ADR, never a silent workaround |
| R3-2 | Broker and DB drift | ordering in §3.3, the reconciler, drift metric, T-DEV-009 |
| R3-3 | The secret leaks via logs or errors | the secret exists only in memory and in one response; log-capture tests; `no-store` |
| R3-4 | Losing the dynsec state file forces secret re-issue (RR-04) | persistent volume; backup set (Phase 8 drill) |
| R3-5 | Broker restarts in CI are flaky | bounded waits on the broker healthcheck; isolated topics per test |
