# ADR-0015 — No Redis (or other cache/broker) in release 1

- **Status:** **Accepted with conditions** (user, 2026-12-30, D-15). Consistent with UR-4. · **Date:** 2026-12-30
- **Requirements:** FR-IAM-009, NFR-SEC-001, NFR-REL-001, NFR-PERF-001/002, C-15.1, C-15.2

## Conditions of acceptance (user, 2026-12-30)
- **C-15.1:** authentication throttling and **security-critical rate limits must have reliable shared enforcement across application instances**.
- **C-15.2:** approximate general API rate limiting is acceptable initially only if its limitations are documented **and it cannot weaken security-critical controls**.

## Context
Redis is commonly added for: (1) rate limiting / brute-force counters, (2) session storage or caching, (3) real-time fan-out, (4) job queues, (5) response caching, (6) distributed locks. Each adds a stateful service with its own persistence, auth, backups, monitoring and failure modes.

## Decision
No Redis in release 1. Every use is covered by PostgreSQL (shared, transactional) or by in-process state where approximation is harmless.

### Classification of limits (C-15.1 / C-15.2)
| Limit | Class | Enforcement | Shared across instances? |
|---|---|---|---|
| Login failures per email and per IP (5 → delay, 10 → 15 min lock) | **security-critical** | Postgres `auth_throttle` | **Yes** |
| TOTP / recovery-code verification attempts (C-6.1) | **security-critical** | Postgres `auth_throttle` (keys `mfa:<user>`, `ip:<ip>`) | **Yes** |
| Invitation token preview/accept per IP and per token | **security-critical** | Postgres `auth_throttle` | **Yes** |
| Password change / re-authentication attempts | **security-critical** | Postgres `auth_throttle` | **Yes** |
| Concurrent CSV exports (≤ 2 per org) | resource-protection | Postgres advisory locks (`pg_try_advisory_lock(hash(org, slot))`) | **Yes** |
| General API rate limit (600 req/min/user) | capacity | in-process token bucket per `api` instance (bounded LRU) | No: approximate (N instances ≈ N × limit; resets on restart) |
| WebSocket connections per user (10) and subscriptions per socket (100) | capacity | per `api` instance | No: approximate |

**Shared enforcement mechanism (security-critical rows):**
- One atomic statement per attempt: `INSERT … ON CONFLICT (key) DO UPDATE SET failures = CASE WHEN window expired THEN 1 ELSE failures + 1 END, locked_until = … RETURNING failures, locked_until`.
- It runs in its own short transaction **before** any password, TOTP or token verification. Concurrent attempts from any number of instances serialise on the row lock, so a parallel burst cannot exceed the limit (race-safe).
- The lock state is read on every attempt from the same row, so all instances see the same lock immediately.
- **Fail closed:** if the throttle store is unavailable, authentication endpoints return 503 and authentication does not proceed unthrottled.

**Why the approximate limits cannot weaken security (C-15.2):**
- Security-critical endpoints are always checked against the shared Postgres throttle, whatever the general limiter says.
- The general limiter is an additional, independent layer. It never replaces, bypasses or short-circuits the shared checks.
- Authorisation never depends on any rate-limit state.
- Documented limitation: with N `api` instances, a user can make up to about N × 600 requests/min, and WS connection caps apply per instance. This affects capacity only and is bounded by per-request bounded queries (ADR-0009) and DB timeouts.

### Other uses
| Use | Without Redis | Compromise |
|---|---|---|
| Sessions | `user_sessions` indexed lookup per request; `last_seen_at` ≤ 1 write/min | one cheap DB read per request; instant revocation preserved |
| Real-time fan-out | LISTEN/NOTIFY as wake-up signal (ADR-0007) | NOTIFY throughput limit, measured |
| Job queue | outbox (ADR-0003) | — |
| Response caching | none; bounded indexed queries; client-side TanStack Query cache | repeated identical dashboard queries hit the DB |
| Locks | Postgres advisory locks for single-runner schedulers | — |

## Demonstrated-requirement triggers (UR-4)
A Redis (or equivalent) ADR may be proposed only with measured evidence that:
1. session or throttle reads are a top-3 contributor to DB load or API p95 at target load; or
2. exact global rate limits/quotas become a product requirement; or
3. ADR-0007's NOTIFY fan-out hits its documented limit.

## Tests
- T-IAM-009 (throttle behaviour).
- **T-IAM-016**: two `api` instances against one DB. Failures are counted jointly; a lock set via instance A is enforced on instance B; a concurrent burst of 50 parallel bad logins across both never exceeds the configured threshold before the lock applies; the throttle store being down gives 503 (fail closed).
- T-AN-004 extension: the third concurrent export for an org is refused across instances.

## Consequences
- The local stack stays at 6 core services + Mailpit.
- `RateLimiter` and `SessionStore` interfaces allow a Redis-backed implementation under a future ADR.
