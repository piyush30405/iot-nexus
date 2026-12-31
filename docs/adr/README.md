# Architecture Decision Records

Format: context, options, decision, rationale, consequences, risks, status. One decision area per file. ADRs are immutable once **Accepted**; change a decision by adding a new ADR that supersedes it. Conditions attached at acceptance are part of the accepted ADR.

**Status values:** `Proposed` · `Under review` · `Accepted provisionally` (final acceptance after stated measurements) · `Accepted` · `Accepted with conditions` · `Accepted in part` · `Superseded by ADR-NNNN` · `Rejected`.

State at Phase 0 sign-off (2026-12-30): **Phase 0 closed.** Decision ids refer to [DECISION_LOG.md](../DECISION_LOG.md).

| ADR | Title | Decision ids | Status |
|---|---|---|---|
| [0001](0001-modular-monolith.md) | Modular monolith with separately scalable processes | D-1 | **Accepted** |
| [0002](0002-mqtt-broker-and-device-auth.md) | MQTT broker (Mosquitto 2 + Dynamic Security) and device authentication | D-2 | **Accepted** (ingestion final after G-BRK) |
| [0003](0003-event-transport.md) | Event transport: PostgreSQL transactional outbox | D-3 | **Accepted with conditions** |
| [0004](0004-telemetry-storage.md) | Telemetry storage: PostgreSQL 18 + TimescaleDB | D-4 | **Accepted with conditions** |
| [0005](0005-tenant-isolation.md) | Tenant isolation: app authz, composite FKs, RLS | D-5, D-8 | **Accepted** |
| [0006](0006-authentication-sessions.md) | Authentication: server-side sessions, invite-only onboarding | D-6, D-7 | **Accepted with conditions** (admin MFA) |
| [0007](0007-websocket-delivery.md) | Real-time delivery: WebSocket + LISTEN/NOTIFY | D-9 | **Accepted with conditions** (C-9.x) |
| [0008](0008-alerting-and-notifications.md) | Alert evaluation and incident lifecycle | D-10, D-16 | **Accepted with conditions** (C-10.x; rev. 2 late path); D-16 **Accepted** |
| [0009](0009-retention-and-aggregation.md) | Retention, compression, aggregation, workloads (rev. 4) | D-12 | **Accepted** (final, after MX-1) |
| [0010](0010-deployment-and-observability.md) | Deployment target and observability | D-13 | **Accepted** |
| [0011](0011-languages-and-toolchain.md) | Languages, frameworks and toolchain | D-19, D-20, D-21 | **Accepted** (D-19); D-20 and D-21 user actions done (2026-12-31) |
| [0012](0012-telemetry-identity-and-topics.md) | Telemetry identity, idempotency key, topic tenancy | D-17, D-18 | **Accepted** |
| [0013](0013-notification-delivery.md) | Notification channels and delivery | D-11 | **Accepted with conditions** (C-11.x webhook controls) |
| [0014](0014-authorization-model.md) | Authorization model: fixed roles, code-defined matrix | D-14 | **Accepted with conditions** (C-14.x) |
| [0015](0015-no-redis.md) | No Redis in release 1 | D-15 | **Accepted with conditions** (C-15.x) |
