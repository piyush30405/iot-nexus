# ADR-0013 — Notification channels and delivery

- **Status:** **Accepted with conditions** (user, 2026-12-30, D-11; webhook security controls C-11.1–C-11.7 are mandatory) · **Date:** 2026-12-30 · Split out of ADR-0008.
- **Requirements:** FR-ALT-007, FR-ALT-008, FR-IAM-005, NFR-REL-001, NFR-SEC-004, PROJECT_DESCRIPTION §6 (no paid third-party APIs)

## Context
Incidents must notify people, with recorded attempts and outcomes, bounded retry, and no incident loss on failure. Release 1 may not use paid providers. Webhooks fetch URLs that customers control, which makes them an SSRF vector.

## Options: channels
| Channel | Cost | Pros | Cons | Release 1 |
|---|---|---|---|---|
| **In-app incident list + live WS update** | free | always available | users must be looking | **Yes (always on)** |
| **Email via SMTP** | free locally (Mailpit); production needs an SMTP relay (possibly paid; Phase 9 decision) | universal; no SDK | deliverability (SPF/DKIM) is a production concern | **Yes** |
| **Generic signed webhook** | free | integrates with anything (chat via relay, ticketing, on-call tools) | SSRF risk; customer endpoint reliability; secrets | **Yes** |
| Native Slack / Teams apps | free tiers | rich formatting | OAuth apps, vendor APIs, more secrets | Deferred |
| SMS / voice / push | **paid** | reach on-call staff | paid; personal phone numbers | Excluded |

## Options: delivery mechanism
| Option | Pros | Cons |
|---|---|---|
| D1. **Outbox `notify` jobs in the same transaction as the incident** | atomic with the incident (FR-ALT-008); reuses ADR-0003 retry/dead-letter | latency includes worker claim (≤ ~1 s) |
| D2. Inline from the evaluator | lowest latency | provider slowness blocks evaluation |
| D3. External notification service | many channels | new infrastructure (UR-4) |

## Decision
Channels: in-app (always), SMTP email, signed webhook. Mechanism: D1.

- **Channel config (`notification_channels`):**
  - kind, name, enabled, `min_severity`;
  - email: recipients (max 20, validated);
  - webhook: URL + signing secret(s).
- **Routing:** an incident notifies every enabled channel of its org with `min_severity ≤ incident.severity`.
- **Webhook body:** `{"v":1,"event":"incident.opened|acknowledged|resolved","delivery_id":…,"incident":{…, "breach_started_at", "opened_at", "detected_late"},"org_id":…}`. It carries no telemetry beyond the trigger value. `delivery_id` lets receivers deduplicate retries.
- **Email:** STARTTLS in deployed environments; plain-text summary + deep link; never secrets or full series.

## Webhook security controls (mandatory, C-11.1–C-11.7)
| # | Control | Specification | Tests |
|---|---|---|---|
| C-11.1 | **SSRF protection** | outbound requests only from `notifications` via one hardened client; URL validated at **save time and at every send**; scheme `https` only (deployed); ports allow-listed (default `443`, configurable); no userinfo in URL; host must be a DNS name or a public IP literal | T-ALT-010 |
| C-11.2 | **Private IP and localhost blocking** | every resolved address must be public. Rejected: IPv4 `0.0.0.0/8, 10/8, 100.64/10, 127/8, 169.254/16 (incl. 169.254.169.254 metadata), 172.16/12, 192.0.0/24, 192.168/16, 198.18/15, 224/4, 240/4, 255.255.255.255`; IPv6 `::/128, ::1/128, fc00::/7, fe80::/10, ff00::/8`, IPv4-mapped `::ffff:0:0/96` (checked against the IPv4 list), `64:ff9b::/96` NAT64 (same), `2001:db8::/32`; hostnames `localhost`, `*.localhost`, `*.local`, `*.internal`. IP parsing uses `ipaddress` on the **resolved** address, which defeats decimal/octal/hex encodings (`http://2130706433`) | T-ALT-010 |
| C-11.3 | **DNS rebinding protection** | resolve once, validate **all** returned addresses (reject if any is non-public), then connect to the validated IP directly with the original Host header/SNI (pinned transport). No second resolution between check and connect | T-ALT-010 (fake resolver returning a public then a private address) |
| C-11.4 | **Redirect validation** | redirects are **not followed**. Any 3xx is recorded as a failed attempt with `error_class=redirect_not_followed`, and the UI tells the admin to configure the final URL. This is the strictest form of redirect validation: no hop can reach an unvalidated target | T-ALT-010 |
| C-11.5 | **Timeouts** | connect 3 s, TLS handshake 3 s, total 10 s; response body read capped at 64 KiB then discarded; only status code and latency stored | T-ALT-015 |
| C-11.6 | **Signature verification and secret rotation** | `X-IotN-Timestamp` + `X-IotN-Signature: v1=<hex HMAC-SHA256(secret, timestamp + "." + raw_body)>`; receivers reject timestamps > 5 min old (replay). **Rotation:** `POST …/channels/{id}/rotate-secret` issues a new secret (shown once); for an overlap window (default 24 h) every delivery carries **two** signatures (`v1=<new>,v1=<old>`); then the old secret is destroyed. Secrets are AES-GCM encrypted under `IOTN_DATA_KEY` with a key-id prefix (data-key rotation re-encrypts in place). Rotation is audited. A published verification snippet (Python and Node) is in the API docs | T-ALT-011 |
| C-11.7 | **Bounded retries and delivery audit records** | retry 30 s × 2ⁿ with full jitter, max 6 attempts, then `dead` (incident event `notification_dead`, metric). Every attempt is a `notification_attempts` row (status, code, error class, latency, attempt no, delivery id). Channel create/update/delete/rotate, manual resend and dead-letter requeue are `audit_events` | T-ALT-007, T-ALT-015 |

In `IOTN_ENV=local` only, an explicit `IOTN_WEBHOOK_ALLOWLIST` (exact host:port) permits the local webhook sink over HTTP. Startup refuses a non-empty allowlist when `IOTN_ENV=prod`.

**Incident independence:** a notification failure never changes incident state (FR-ALT-008, T-ALT-008).

## Trade-offs accepted
- No push/SMS/native chat apps in release 1.
- Not following redirects means some customer endpoints must be configured with their final URL.
- Production email depends on the SMTP relay chosen in Phase 9.

## Consequences
- The local stack includes Mailpit and a webhook sink (test/demo profiles).
- Phase 9 must select a production SMTP relay (cost/approval item).
