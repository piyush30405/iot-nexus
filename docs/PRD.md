# Product Requirements Document — IoT Nexus 2.0 (release 1)

- **Status:** Proposed (Phase 0) · **Sources:** `PROJECT_DESCRIPTION.md`, `PRP.md`, `SRS.md`
- This PRD adds **no new scope**. It fixes the release-1 cut, resolves ambiguities, and states assumptions that the SRS left open. Deviations are logged in [DECISION_LOG.md](DECISION_LOG.md).

## 1. Problem and outcome
Operators need one trustworthy view of device identity, live and historical telemetry, and actionable alerts, with hard boundaries between organisations. Release 1 succeeds when a reviewer can complete the 10 success criteria in `PROJECT_DESCRIPTION.md` §8 **on a clean local checkout, using the simulator**, with automated tests proving the behaviour.

## 2. Personas → roles
| Persona (PROJECT_DESCRIPTION §4) | Release-1 role | UI surface |
|---|---|---|
| Platform administrator | `is_platform_admin` user flag (not an org membership) | Platform area: orgs, system health |
| Organisation administrator | `org_admin` | All org areas + members, notification channels, audit |
| IoT engineer | `engineer` | Devices, metric definitions, credentials, rules |
| Operator | `operator` | Fleet, device detail, incidents (ack/resolve) |
| Analyst | `analyst` | Fleet/device read, analytics, export |

There is one application shell. Navigation items are hidden when the role lacks permission, but enforcement is always server-side (see [AUTHZ_MODEL.md](AUTHZ_MODEL.md)). There are no separate per-role apps (PROJECT_DESCRIPTION §4).

## 3. Release-1 scope
| Area (PRP §Primary application areas) | In release 1 | Notes |
|---|---|---|
| 1. Auth & org selection | ✅ | Email + password; invite-only onboarding (ADR-0006); org switcher for multi-org users |
| 2. Overview dashboard | ✅ | Fleet counts by status, open incidents by severity, ingest freshness; every tile states its time range and source |
| 3. Fleet & device detail | ✅ | Filters: status, tag, search; detail: metadata, lifecycle, credentials, latest values, status history |
| 4. Metric detail & history | ✅ | Time-series chart with raw/1m/1h buckets, units, event vs ingestion time |
| 5. Alert rules | ✅ | Threshold rules per ADR-0008 |
| 6. Incidents | ✅ | List/detail, ack/resolve, occurrence count, notification attempts |
| 7. Analytics & export | ✅ | min/max/avg/count over a bounded range; synchronous streaming CSV |
| 8. Members & roles | ✅ | Invite, change role, deactivate; fixed roles |
| 9. Audit log | ✅ | Filter by actor, action, time; tenant-scoped |
| 10. Platform admin & health | ✅ | Org lifecycle, component readiness, ingestion/outbox health |

### Explicitly deferred (not in release 1)
| Item | Reason |
|---|---|
| Anomaly detection | FR-ALT-009 requires baseline data and evaluation; seam only (ADR-0008) |
| MFA for non-admin roles, SSO/OIDC, self-service password reset | Not required by SRS. **Admin MFA is in scope**: mandatory for platform and org admins before production release (user condition, ADR-0006 C-6.1), built in Phase 2 |
| Custom roles / per-resource ACLs | Fixed roles satisfy the SRS; custom roles add authorisation surface |
| Device commands / actuation | Out of scope (PROJECT_DESCRIPTION §6); devices have no subscribe rights |
| "No data" alert rule type | Device offline status covers silence; dedicated rule type later |
| Async/background exports, scheduled reports | Synchronous bounded export meets FR-AN-004 |
| Per-tenant retention, quotas, billing | Out of scope / later |
| Device groups (hierarchical) | Tags provide grouping for filters and rule scope (PRP Journey C "group or tags") |
| Public deployment | Requires separate approval (ADR-0010) |

## 4. Journeys and acceptance
The journeys are PRP A–E, refined below. Each step maps to SRS acceptance scenarios (AS-n = SRS §7 item n) and to test ids in [TEST_STRATEGY.md](TEST_STRATEGY.md).

**A — Organisation onboarding.**
1. A platform admin creates organisation "Acme" and invites `admin@acme.local`.
2. The invitee accepts: sets a password (≥ 12 chars) and lands in Acme.
3. The org admin invites an engineer, an operator and an analyst with roles.
4. The audit log shows `org.created`, `member.invited`, `member.joined` and `member.role_changed` with actor and timestamp.

Negative paths: expired/reused invitation is rejected; an operator cannot invite (AS-7); an org admin cannot grant platform admin (FR-ORG-004).

**B — Device onboarding.**
1. The engineer registers device "boiler-01" with tags and metric definitions (`temperature` °C, `pressure` kPa).
2. The UI shows the MQTT secret once, with copyable connection details (host, port, client id, topic).
3. The simulator, configured with those details, publishes.
4. Within the freshness target, the device shows `online`, a `last_seen` time and latest values.

Negative paths: duplicate external id in the org is rejected (FR-DEV-002); the secret is not retrievable later; after rotation the old secret fails (AS-2).

**C — Monitoring.**
1. The operator filters the fleet by status/tag and opens a device.
2. Live values update via WebSocket.
3. When the simulator stops, the device turns `stale` and then `offline`, with timestamps.
4. When the socket drops, the UI shows "Reconnecting…" and backfills on reconnect (FR-RT-004).

**D — Alert response.**
1. The engineer creates rule "temperature > 80 for 30 s, critical".
2. The simulator runs scenario `overheat`, which opens an incident.
3. Repeated breaches increment occurrences, with no duplicate incident (AS-6).
4. A notification attempt is recorded. With the webhook sink down, the attempts fail and retry while the incident persists (AS-8).
5. The operator acknowledges and then resolves; every transition is audited.

**E — Analytics.**
1. The analyst selects a device, metric and 24 h range and sees an aggregated chart with bucket, unit and range labels.
2. CSV export contains only that tenant's data. Values starting with `=`, `+`, `-`, `@`, tab or CR are neutralised (AS-9).
3. The export is audited.

## 5. Non-functional targets (release 1)
| Target | Value | Status |
|---|---|---|
| Ingest-to-visible latency (W1, local) | p95 ≤ 2 s from publish to WebSocket delivery | Proposed; measured in Phase 5/8 |
| Sustained ingest | W2: 500 msg/s (2,500 points/s) without data loss or unbounded memory | Proposed; full-rate test only in an approved non-local environment (C-12.7); locally scaled |
| API latency (W1, local) | p95 ≤ 300 ms for list/detail endpoints | Proposed; measured in Phase 8 |
| Device freshness thresholds | `stale` after 2 × expected interval, `offline` after 3× (default interval 20 s) | Proposed |
| Accessibility | WCAG 2.2 AA for core journeys; keyboard-only E2E for journeys A–E | Proposed |
| Browsers | Latest Chrome, Firefox, Edge; desktop ≥ 1280 px primary, responsive ≥ 360 px | Proposed |

These are targets to verify, not claims (NFR-PERF-001). Workload profiles are in [ADR-0009](adr/0009-retention-and-aggregation.md).

## 6. Assumptions (need confirmation)
1. Single region, single deployment; tenants are organisations, not separate deployments.
2. Telemetry values are numeric (float64) or boolean (stored as 0/1). Strings and blobs are not telemetry in release 1.
3. Units are fixed per metric definition (UCUM codes). Devices do not send alternative units; no conversion.
4. Device clocks may drift. Event time is accepted within [now − 7 d, now + 5 min] (MQTT contract §5).
5. Demo data and credentials are local-only and labelled as such everywhere they appear.
6. Personal data is limited to user email, display name, IP address in audit and throttling records, and user agent in sessions.
