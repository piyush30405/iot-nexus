# REST API specification — `/api/v1`

- **Status:** Proposed (Phase 0). The authoritative contract will be the generated **OpenAPI 3.1** document (`/api/v1/openapi.json`), committed as `contracts/openapi/v1.json` and diffed in CI. This file fixes the conventions and the endpoint inventory.
- **Requirements:** PRP "API and contract requirements", FR-IAM-*, FR-TEL-009, FR-AN-*, FR-OPS-002

## 1. Conventions
| Topic | Rule |
|---|---|
| Versioning | URL major version `/api/v1`. Additive changes (new fields, endpoints, optional params) are non-breaking. Breaking changes need `/api/v2`, and v1 is kept for at least one release with a `Deprecation` header |
| Format | JSON, `snake_case`, UTF-8; timestamps RFC 3339 UTC (`…Z`); IDs are UUID strings |
| Tenancy | tenant resources live under `/api/v1/orgs/{org_id}/…`; membership is resolved server-side (ADR-0005) |
| Auth | session cookie; unsafe methods need `X-CSRF-Token` (ADR-0006) |
| Pagination | keyset/cursor: `?limit=` (1–100, default 50) & `?cursor=` (opaque). Response `{ "items": [...], "next_cursor": "…" \| null }` |
| Filtering/sorting | explicit, whitelisted query params per endpoint; unknown params → 422 |
| Time ranges | `from`/`to` required on telemetry endpoints; `to − from` bounded (ADR-0009); `from < to` |
| Concurrency | mutable resources return `version`; updates send `If-Match: <version>` → 412 on mismatch |
| Idempotency | `POST` creates accept an optional `Idempotency-Key` header (24 h, scoped to user + route) |
| Rate limits | auth endpoints throttled in Postgres (ADR-0006); general per-user limit 600 req/min returns 429 with `Retry-After`. It is enforced by an in-process token bucket per `api` instance, so it is **approximate across instances** (ADR-0015) |
| Request IDs | `X-Request-ID` accepted (validated `[A-Za-z0-9-]{8,64}`) or generated; echoed on every response |

## 2. Error envelope
```json
{ "error": { "code": "resource_not_found", "message": "Device not found.", "request_id": "b0c4…", "details": [ { "field": "name", "issue": "too_long" } ] } }
```
Codes are stable and documented. Messages are human text and never contain stack traces, SQL, secrets or other tenants' identifiers.

| HTTP | code(s) |
|---|---|
| 400 | `bad_request` |
| 401 | `not_authenticated`, `session_expired`, `invalid_credentials` (one message for unknown, wrong and deactivated accounts) |
| 403 | `permission_denied` (resource exists in your tenant, role insufficient), `csrf_failed`, `origin_not_allowed`, `mfa_required`, `mfa_enrollment_required`, `reauth_required`, `org_suspended` |
| 404 | `resource_not_found` (also for other tenants' resources, FR-IAM-006) |
| 409 | `conflict`, `duplicate_external_id`, `invalid_state_transition`, `last_admin` |
| 412 | `version_mismatch` |
| 422 | `validation_failed` (with `details`), `range_too_large` |
| 429 | `rate_limited`, `login_locked` |
| 503 | `dependency_unavailable`, `broker_unavailable` |
| 500 | `internal_error` (generic message + request id only) |

## 3. Endpoint inventory (release 1)
Permission names refer to [AUTHZ_MODEL.md](AUTHZ_MODEL.md).

### Auth and self
| Method | Path | Permission | Notes |
|---|---|---|---|
| POST | `/auth/login` | public (throttled) | sets session + CSRF cookies |
| POST | `/auth/logout` | session | deletes session |
| GET | `/auth/session` | session | user, memberships (org id, name, role), CSRF token |
| POST | `/auth/password` | session, MFA complete, recent re-auth (D-31) | change own password; revokes other sessions; rotates this one |
| POST | `/auth/password-reset` | public (throttled per token and IP) | body `{token, new_password}`; completes a one-time link issued by the platform CLI (D-30); single use; revokes every session |
| POST | `/auth/reauth` | session, MFA complete | password, plus `totp_code` when MFA is enabled; valid 10 min (D-31) |
| GET | `/auth/mfa` | session (MFA may be pending) | `required`, `enrolled`, `verified`, `pending`, `recovery_codes_remaining` |
| POST | `/auth/mfa/totp/enroll` | session (MFA may be pending) | starts (re-)enrolment; returns secret, otpauth URI and QR SVG once (`no-store`). Proof: `enrollment_token` for a first enrolment of an MFA-required user (D-29); recent re-auth for voluntary enrolment; MFA-verified session + recent password-and-TOTP re-auth to replace |
| POST | `/auth/mfa/totp/confirm` | session (MFA may be pending) | `code` (+ `enrollment_token` when required); activates the factor, returns 10 recovery codes once, rotates the session, revokes other sessions |
| POST | `/auth/mfa/verify` | session (MFA pending) | `code` or `recovery_code`; throttled; replay-safe; rotates the session |
| POST | `/auth/mfa/recovery-codes` | session, MFA complete, recent re-auth | regenerates the 10 codes (old ones invalid) |
| DELETE | `/auth/mfa` | session, MFA complete, recent re-auth | users who are not MFA-required only; admins can replace, never disable |
| POST | `/invitations/preview` | public (throttled per token and IP) | body `{token}`; org name, role, `account_exists`; no tenant data; 404 for every invalid case |
| POST | `/invitations/accept` | public (throttled); existing accounts must be signed in as the invited e-mail | body `{token, display_name?, password?}`; creates the account (and signs in) or joins; single use; admin roles get a single-use `enrollment_token` (D-29) |

**Invitation tokens travel only in request bodies (Phase 2 refinement of the proposed `/invitations/{token}` paths).** That keeps them out of URL paths and therefore out of every access log, including proxies (P2-11). E-mailed links carry the token in the URL fragment (`/invite#token=…`), which browsers never send to servers.

### Organisation and members
| Method | Path | Permission |
|---|---|---|
| GET / PATCH | `/orgs/{org_id}` | `org.read` / `org.update` |
| GET | `/orgs/{org_id}/members` | `member.read` |
| PATCH | `/orgs/{org_id}/members/{membership_id}` (role, status) | `member.update_role` / `member.deactivate` |
| GET / POST | `/orgs/{org_id}/invitations` | `member.invite` |
| POST | `/orgs/{org_id}/invitations/{id}/resend` (new token and 72 h window; old link stops working; A-1) | `member.invite` |
| DELETE | `/orgs/{org_id}/invitations/{id}` | `invitation.revoke` |

### Devices
| Method | Path | Permission |
|---|---|---|
| GET / POST | `/orgs/{org_id}/devices` (filters: `state`, `connectivity`, `tag`, `q`) | `device.read` / `device.create` |
| GET / PATCH | `/orgs/{org_id}/devices/{device_id}` | `device.read` / `device.update` |
| POST | `/orgs/{org_id}/devices/{device_id}/transitions` (`{"to":"suspended"}`) | `device.lifecycle` |
| POST | `/orgs/{org_id}/devices/{device_id}/credentials` | `device.credential.issue` (returns the secret **once**, `Cache-Control: no-store`) |
| GET / POST / PATCH | `/orgs/{org_id}/devices/{device_id}/metrics[/{metric_id}]` | `device.read` / `device.update` |
| GET | `/orgs/{org_id}/devices/{device_id}/latest` | `telemetry.read` |
| GET | `/orgs/{org_id}/devices/{device_id}/status-events` | `device.read` |
| GET | `/orgs/{org_id}/device-status-events?since&cursor&limit` (org-wide durable change feed, oldest first; ADR-0007 C-9.4) | `device.read` |
| GET | `/orgs/{org_id}/quarantine` (filters: device, reason, range) | `quarantine.read` |
| GET | `/orgs/{org_id}/devices/{device_id}/connection-info` | `device.read` (host, port, topics; no secret) |

### Telemetry and analytics
| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/orgs/{org_id}/devices/{device_id}/metrics/{metric_key}/series?from&to&bucket=auto|raw|1m|1h&agg=avg,min,max,count` | `telemetry.read` | ≤ 2,000 points; response states bucket, aggregation, unit, range |
| GET | `/orgs/{org_id}/analytics/summary?device_ids&metric_key&from&to` | `telemetry.read` | min/max/avg/count per device |
| GET | `/orgs/{org_id}/exports/telemetry.csv?device_id&metric_keys&from&to&bucket` | `telemetry.export` | streaming; ≤ 31 days raw / 1,000,000 rows; formula-safe; audited |

### Alerts and incidents
| Method | Path | Permission |
|---|---|---|
| GET / POST | `/orgs/{org_id}/rules` | `rule.read` / `rule.write` |
| GET / PATCH / DELETE | `/orgs/{org_id}/rules/{rule_id}` | `rule.read` / `rule.write` |
| GET | `/orgs/{org_id}/incidents` (filters: state, severity, device, range, `detected_late`) | `incident.read` |
| GET | `/orgs/{org_id}/incident-events?since&cursor&limit` (org-wide durable change feed, oldest first; ADR-0007 C-9.4) | `incident.read` |
| GET | `/orgs/{org_id}/incidents/{id}` (+ events, attempts) | `incident.read` |
| POST | `/orgs/{org_id}/incidents/{id}/acknowledge` · `/resolve` | `incident.acknowledge` / `incident.resolve` |
| POST | `/orgs/{org_id}/incidents/{id}/notifications/{attempt_id}/resend` | `notification.resend` |
| GET / POST / PATCH / DELETE | `/orgs/{org_id}/channels[/{id}]` | `channel.read` / `channel.write` (secrets write-only) |
| POST | `/orgs/{org_id}/channels/{id}/rotate-secret` (new secret shown once; dual-signature overlap, ADR-0013 C-11.6) | `channel.write` |

### Audit
| GET | `/orgs/{org_id}/audit-events?actor&action&from&to` | `audit.read` |
|---|---|---|

### Platform (platform admin only)
| Method | Path |
|---|---|
| GET / POST | `/platform/orgs` |
| PATCH | `/platform/orgs/{org_id}` (status) |
| POST | `/platform/orgs/{org_id}/admin-invitations` |
| GET | `/platform/health` (component readiness, outbox/ingest summary) |
| POST | `/platform/outbox/{job_id}/requeue` (Phase 4, with the outbox) |

Platform routes need an MFA-verified session of a user with `is_platform_admin` (set only by the CLI). `PATCH /platform/orgs/{org_id}` takes `If-Match`. Responses carry org metadata and member counts only (D-8).

**Platform CLI (D-30, runs as `iotn_owner`):** `iotnexus admin create-platform-admin`, `reset-password` (e-mails a 30-minute one-time link; the link is invalidated if delivery fails, never printed), `reset-mfa` (removes the factor; MFA-required users get a new enrolment link), `deactivate-user`, `reactivate-user`. Every command is audited and revokes all of the user's sessions.

### Operational (not under `/api/v1`; internal ports for metrics)
`GET /healthz`, `GET /readyz` on every process; `GET /metrics` on an internal port.

## 4. CSV export rules (FR-AN-004/005)
- `Content-Type: text/csv; charset=utf-8`, `Content-Disposition: attachment`, RFC 4180 quoting on all fields.
- Any cell whose first character is one of `= + - @ \t \r` is prefixed with `'` (OWASP CSV injection guidance). Numeric columns are emitted by the server as numbers, so the prefix only affects string columns (device names, tags, metric display names).
- The header row states the unit and timezone (UTC), and the export records an `export.created` audit event with its parameters.
