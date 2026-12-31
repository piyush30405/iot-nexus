# Authorization model and permission matrix

- **Status:** **Accepted with conditions** together with ADR-0014 (D-14, user, 2026-12-30). This is the **complete** role-permission matrix required by SRS §3 and C-14.3. · **Related:** ADR-0005, ADR-0006, ADR-0014, ADR-0015, FR-IAM-*, FR-ORG-*, NFR-SEC-001
- **Authority:** this catalogue is normative. `orgs/policy.py` must match it exactly, which test T-IAM-017 checks by parsing §2.1 and §3. Endpoint paths refer to [API_SPEC.md](API_SPEC.md) §3 (prefix `/api/v1/orgs/{org_id}` omitted in §2.1).

## 1. Principles
- **Deny by default.** Every route declares exactly one catalogued permission or is listed in §2.2 (self-service) or §2.4 (public). A route without one fails T-IAM-010.
- Checks are **server-side** in services: `policy.require(ctx, Permission.X)`, then resource ownership via `TenantContext`. Code never compares role names outside `orgs/policy.py` (ADR-0014 C-14.4).
- One role per membership; four fixed roles in release 1. Permissions are stable string identifiers that a future database-backed role model reuses unchanged.
- 404 for resources outside the caller's tenant or nonexistent; 403 only when the resource is in the caller's tenant and the role lacks the permission (FR-IAM-006).

## 2. Organisation scope

### 2.1 Permission catalogue
✅ = granted · — = not granted

| Permission | org_admin | engineer | operator | analyst | Endpoints / uses |
|---|---|---|---|---|---|
| `org.read` | ✅ | ✅ | ✅ | ✅ | `GET /` |
| `org.update` | ✅ | — | — | — | `PATCH /` |
| `member.read` | ✅ | ✅ | ✅ | ✅ | `GET /members` |
| `member.invite` | ✅ | — | — | — | `GET, POST /invitations`, `POST /invitations/{id}/resend` |
| `invitation.revoke` | ✅ | — | — | — | `DELETE /invitations/{id}` |
| `member.update_role` | ✅ | — | — | — | `PATCH /members/{id}` (role) |
| `member.deactivate` | ✅ | — | — | — | `PATCH /members/{id}` (status) |
| `device.read` | ✅ | ✅ | ✅ | ✅ | `GET /devices`, `GET /devices/{id}`, `GET …/metrics`, `GET …/status-events`, `GET /device-status-events`, `GET …/connection-info`; WS `org.devices` |
| `device.create` | ✅ | ✅ | — | — | `POST /devices` |
| `device.update` | ✅ | ✅ | — | — | `PATCH /devices/{id}`, `POST, PATCH …/metrics` |
| `device.lifecycle` | ✅ | ✅ | — | — | `POST …/transitions` |
| `device.credential.issue` | ✅ | ✅ | — | — | `POST …/credentials` (issue and rotate) |
| `telemetry.read` | ✅ | ✅ | ✅ | ✅ | `GET …/latest`, `GET …/series`, `GET /analytics/summary`; WS `device.telemetry` |
| `telemetry.export` | ✅ | ✅ | — | ✅ | `GET /exports/telemetry.csv` |
| `quarantine.read` | ✅ | ✅ | — | — | `GET /quarantine` |
| `rule.read` | ✅ | ✅ | ✅ | ✅ | `GET /rules`, `GET /rules/{id}` |
| `rule.write` | ✅ | ✅ | — | — | `POST /rules`, `PATCH, DELETE /rules/{id}` |
| `incident.read` | ✅ | ✅ | ✅ | ✅ | `GET /incidents`, `GET /incidents/{id}` (incl. events and attempts), `GET /incident-events`; WS `org.incidents` |
| `incident.acknowledge` | ✅ | ✅ | ✅ | — | `POST /incidents/{id}/acknowledge` |
| `incident.resolve` | ✅ | ✅ | ✅ | — | `POST /incidents/{id}/resolve` |
| `notification.resend` | ✅ | ✅ | ✅ | — | `POST /incidents/{id}/notifications/{attempt_id}/resend` |
| `channel.read` | ✅ | ✅ | ✅ | — | `GET /channels`, `GET /channels/{id}` (secrets never returned) |
| `channel.write` | ✅ | — | — | — | `POST /channels`, `PATCH, DELETE /channels/{id}`, `POST /channels/{id}/rotate-secret` |
| `audit.read` | ✅ | — | — | — | `GET /audit-events` |

WebSocket subscriptions need the read permission named in the last column (WEBSOCKET_CONTRACT §3). There is no separate subscribe permission.

Totals: org_admin 24, engineer 17, operator 10, analyst 7 permissions.

### 2.2 Self-service (any authenticated user, no org permission)
`GET /auth/session`, `POST /auth/logout`, `POST /auth/password`, `POST /auth/reauth`, and the MFA endpoints `GET /auth/mfa`, `POST /auth/mfa/totp/enroll`, `POST /auth/mfa/totp/confirm`, `POST /auth/mfa/verify`, `POST /auth/mfa/recovery-codes`, `DELETE /auth/mfa` (API_SPEC §3). These act only on the caller's own account. `POST /auth/password`, `POST /auth/reauth`, `POST /auth/mfa/recovery-codes` and `DELETE /auth/mfa` additionally require MFA to be complete (§2.3).

### 2.3 MFA requirement (ADR-0006 C-6.1)
For a user who is a platform admin or holds `org_admin` in **any** org:
- every session starts as `mfa_pending`, which grants **no** catalogue permission (§2.1 or §3) until the TOTP step succeeds;
- only §2.2 self-service MFA endpoints work while `mfa_pending`;
- other users may enrol voluntarily; for them MFA is optional in release 1 (RR-01).

### 2.4 Public (unauthenticated, throttled per ADR-0015)
`POST /auth/login`, `POST /auth/password-reset`, `POST /invitations/preview`, `POST /invitations/accept` (tokens in the request body, API_SPEC §3), `/healthz`, `/readyz`.

## 3. Platform scope (`is_platform_admin`)
| Permission | Platform admin | Endpoints |
|---|---|---|
| `platform.org.list` | ✅ | `GET /platform/orgs` (org metadata only) |
| `platform.org.create` | ✅ | `POST /platform/orgs` |
| `platform.org.suspend` | ✅ | `PATCH /platform/orgs/{org_id}` (status) |
| `platform.org.invite_admin` | ✅ | `POST /platform/orgs/{org_id}/admin-invitations` |
| `platform.health.read` | ✅ | `GET /platform/health` (readiness, ingest/outbox summaries; no tenant payloads) |
| `platform.outbox.requeue_dead` | ✅ | `POST /platform/outbox/{job_id}/requeue` (audited) |

Tenant data (devices, telemetry, incidents, an org's audit log) is **not implied** for platform admins (D-8, Accepted). It requires an explicit membership in that org. Platform administrators are created only via CLI; no API can grant `is_platform_admin`.

## 4. Privilege-escalation rules (FR-ORG-004)
These rules are expressed on **permission sets**, so they carry over to future custom roles (C-14.4).
1. Changing a membership's role requires `member.update_role` in that org.
2. Nobody can assign a role whose permission set is not a subset of their own. This is always satisfied for `org_admin` today, and checked so it survives custom roles.
3. No role or API grants `is_platform_admin` or any `platform.*` permission.
4. The last active member holding `member.update_role` in an org cannot be demoted, deactivated or removed (409 `last_admin`).
5. Users cannot change their own role, except to step down when another holder of `member.update_role` exists.
6. A role change, deactivation or removal takes effect on the next request: membership and permissions are resolved per request. Open WebSocket subscriptions are re-checked within 60 s (T-RT-007).
7. A globally deactivated user has all sessions revoked and cannot log in.

## 5. Machine identities
| Identity | Can do | Cannot do |
|---|---|---|
| Device (MQTT) | Publish to `iotn/v1/d/{own_id}/telemetry` and `/status` | Subscribe to anything; publish elsewhere; retain |
| `iotn-ingest` (MQTT) | Shared-subscribe to the device topics | Publish; dynsec control |
| `iotn-admin` (MQTT) | Dynsec control topic only | Telemetry topics |
| `worker` (DB as `iotn_app`) | Act within the `organization_id` of the job (re-validated per job, T-IAM-014) | Cross-tenant access (RLS) |
| `iotn_platform` DB role | Platform module, reconciler | Used anywhere else (import-linter contract) |

## 6. Audited actions (FR-IAM-008, FR-ORG-005, FR-OPS-001)
- **Authentication and sessions:** `auth.login_succeeded|failed|locked`, `auth.logout`, `auth.mfa_enrolled|verified|failed|disabled|recovery_code_used`, `session.revoked`, `user.password_changed`.
- **Organisations and members:** `org.created|updated|suspended`, `member.invited|joined|role_changed|deactivated`, `invitation.revoked`.
- **Devices:** `device.created|updated|state_changed`, `device.credential_issued|rotated`.
- **Rules and incidents:** `rule.created|updated|enabled|disabled|deleted`, `incident.acknowledged|resolved|reopened|auto_resolved`, `incident.late_detected`.
- **Notifications and channels:** `notification.resent`, `channel.created|updated|deleted|secret_rotated`.
- **Exports, retention and platform:** `export.created`, `retention.changed` (C-12.8), `platform.outbox_requeued`.

Each audit event records:
- `organization_id` (nullable for platform events);
- the actor (user, system or device);
- action, target type and id;
- request id, IP, timestamp;
- a small `details` JSON object.

Secrets and payloads are never stored there.
