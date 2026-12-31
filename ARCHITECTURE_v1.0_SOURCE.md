# Architecture v1.0 Source — IoT Nexus 2.0

**Status:** Candidate architecture for evaluation; not a final approved design.

> **Phase 0 outcome (2026-12-30):** this document is kept unchanged as the historical input. The approved architecture is in `docs/ARCHITECTURE.md` and `docs/adr/`. Where the two differ, the ADRs govern:
> - EMQX → **Mosquitto** (ADR-0002);
> - Redpanda/Kafka → **PostgreSQL outbox** (ADR-0003);
> - TimescaleDB adopted (ADR-0004);
> - RLS adopted (ADR-0005);
> - sessions instead of token-based auth (ADR-0006);
> - **no Redis** (ADR-0015);
> - the topic carries no organisation id (ADR-0012).

## 1. Architectural direction

Begin with a modular application and separately scalable ingestion/background worker processes. Avoid premature microservices. Preserve clear boundaries so components can be separated later if measured scaling or ownership needs justify it.

## 2. Logical components

### Web client
- React + TypeScript application.
- Authentication and organization context.
- Fleet, device, telemetry, alert, analytics and administration views.
- REST for request/response workflows.
- Authenticated WebSocket for authorized live updates.

### API application
- FastAPI transport layer.
- Authentication and authorization.
- Tenant context resolution.
- Organization, device, rule, incident and analytics services.
- OpenAPI contract.
- Health/readiness endpoints.

### MQTT broker
Candidate: EMQX; compare with Mosquitto for local simplicity and operational requirements.
- Device authentication.
- Topic-level authorization.
- Per-device publish restrictions.
- TLS in deployed environments.
- Explicit payload and topic versioning.

### Ingestion and event processing
Candidate path:
1. Device publishes MQTT message.
2. Broker authenticates device and enforces topic ACL.
3. Ingestion consumer validates topic and payload.
4. Event identity/idempotency is checked.
5. Valid event is published/processed through selected event transport.
6. Worker persists telemetry and updates derived state.
7. Rule evaluation emits incident events.
8. Authorized subscribers receive live updates.

Evaluate whether Redpanda/Kafka is justified for initial scale and operational complexity. A simpler durable worker/queue may be preferable initially. Record evidence and decision in an ADR.

### Storage
- PostgreSQL as system of record for users, organizations, memberships, devices, rules, incidents and audit events.
- Evaluate TimescaleDB for telemetry hypertables, retention and aggregation needs.
- Redis only for justified ephemeral state, caching, rate limits or coordination. Do not use it as an unexamined source of truth.

## 3. Candidate deployment topology

Local development may use Docker Compose:
- frontend;
- API;
- worker/ingestion process;
- PostgreSQL (and TimescaleDB extension if approved);
- MQTT broker;
- event transport if approved;
- Redis if justified;
- observability stack as an optional profile.

Production topology must be selected only after workload, availability, budget, data residency and operations are known. Do not provision paid infrastructure without approval.

## 4. Multi-tenancy

Candidate approach:
- Tenant-owned tables include `organization_id` or equivalent.
- Authenticated user membership resolves allowed organization context.
- Services require explicit tenant context.
- Repository queries scope by tenant.
- Database constraints prevent invalid cross-tenant relationships.
- Consider PostgreSQL Row-Level Security as defense in depth, with careful connection/session context management.
- Background messages carry trusted tenant and resource identifiers and revalidate ownership.
- WebSocket subscriptions are authorized server-side.
- Exports and analytics are tenant-scoped.
- Audit events preserve tenant context.

The final strategy must address connection pooling, worker execution, admin access, migrations and test isolation.

## 5. Data design principles

Candidate entities:
- users
- organizations
- memberships
- roles/permissions
- devices
- device_credentials
- metric_definitions
- telemetry_events
- alert_rules
- incidents
- notification_attempts
- audit_events
- device_status_events

Telemetry should preserve:
- event ID or deduplication key;
- organization ID;
- device ID;
- metric key;
- numeric or typed value;
- unit;
- event timestamp;
- ingestion timestamp;
- schema version;
- quality/validation metadata where needed.

Define indexes from actual query patterns. Define retention, partitioning, compression and downsampling only after workload and operational trade-offs are understood.

## 6. MQTT contract

Define and document:
- topic namespace and version;
- organization/device identity mapping;
- publish/subscribe ACLs;
- payload schema and version;
- event ID;
- event timestamp and timezone;
- metric names, types and units;
- maximum payload size;
- QoS policy and retained-message policy;
- reconnect and credential rotation behavior.

Do not assume MQTT QoS alone provides exactly-once business processing. Application-level idempotency is required.

## 7. Reliability and failure handling

Design for:
- duplicate delivery;
- out-of-order and late events;
- broker disconnects;
- consumer restarts;
- database outages;
- poison messages;
- event transport outage;
- notification provider failure;
- WebSocket reconnect;
- bounded retry and dead-letter/quarantine workflows.

Use idempotent handlers and explicit state transitions. Do not use infinite retries or unbounded memory buffers.

## 8. Security architecture

Threat-model:
- account takeover;
- broken object-level authorization;
- cross-tenant leakage;
- privilege escalation;
- MQTT credential theft;
- topic spoofing;
- malformed/oversized payloads;
- replay and duplicate messages;
- injection and unsafe CSV export;
- secret leakage in logs;
- dependency/supply-chain compromise;
- denial of service and resource exhaustion.

Controls include least privilege, secure password hashing, short-lived access credentials, refresh/revocation strategy, input validation, rate limits, TLS, secret management, dependency scanning, audit logs and security tests. Select concrete controls through ADRs.

## 9. Observability

Define metrics for:
- MQTT connection and publish rates;
- accepted/rejected/quarantined telemetry;
- consumer lag/queue depth;
- processing latency;
- persistence failures;
- duplicate events;
- alert evaluation and incident counts;
- notification success/failure;
- API latency/error rates;
- WebSocket connection and delivery health.

Use structured logs with correlation IDs. Avoid secrets and unnecessary sensitive data. Add distributed tracing where cross-component diagnosis benefits.

## 10. API and real-time contracts

REST:
- versioned endpoints;
- consistent errors;
- pagination and filters;
- bounded time ranges;
- authorization at every resource boundary.

WebSocket:
- authenticated handshake;
- explicit tenant/resource authorization;
- subscription and unsubscribe messages;
- event schema/version;
- heartbeat and reconnect behavior;
- bounded fan-out and backpressure handling.

## 11. Architecture decision records required

Create ADRs for:
1. Modular monolith versus service decomposition.
2. MQTT broker choice and device authentication.
3. Event transport choice.
4. PostgreSQL versus TimescaleDB telemetry storage.
5. Tenant isolation and RLS decision.
6. Authentication/token strategy.
7. WebSocket delivery model.
8. Alert evaluation and notification architecture.
9. Retention and aggregation policy.
10. Deployment target and observability stack.

Each ADR must include context, options, decision, rationale, consequences, risks and status.

## 12. Architecture validation

Before implementation:
- map each SRS requirement to a component;
- draw context, container, component and key sequence diagrams;
- threat-model trust boundaries;
- review data ownership and tenant isolation;
- model event failure paths;
- estimate resource/operational burden;
- identify single points of failure;
- define measurable performance workload;
- obtain user approval for materially consequential decisions.
