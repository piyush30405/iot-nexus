# Software Requirements Specification (SRS) — IoT Nexus 2.0

**Status:** Planning baseline; architecture and product decisions require validation during Phase 0.  
**Phase 0 amendments (2026-12-30):** §3, §4.9 (new), §6 and §9 are updated to reflect user-approved decisions (`docs/DECISION_LOG.md`). The texts of the 77 FR/NFR requirements are unchanged.  
**Version:** 1.0

## 1. Purpose

This SRS defines functional and non-functional requirements for IoT Nexus 2.0. Requirements are uniquely identified so they can be traced to implementation and tests.

## 2. Product scope

A multi-tenant web platform for IoT device lifecycle management, MQTT telemetry ingestion, real-time monitoring, alert management and historical analytics. The initial environment must support simulated devices.

## 3. Actors

- Platform Administrator (PA)
- Organization Administrator (OA)
- IoT Engineer (IE)
- Operator (OP)
- Analyst (AN)
- Device/Simulator (DEV)
- Background Worker (WORKER)

The final permission matrix must be documented before implementation.

> **Phase 0 resolution (2026-12-30):** documented in `docs/AUTHZ_MODEL.md` §2. Release 1 has four fixed organisation roles (org_admin, engineer, operator, analyst) plus a platform-administrator flag with no implicit tenant-data access (ADR-0014, ADR-0005 / D-8). The Device and Background Worker actors are machine identities (AUTHZ_MODEL §5).

## 4. Functional requirements

### 4.1 Identity, access and tenancy

- **FR-IAM-001:** The system shall authenticate users before granting access to protected application resources.
- **FR-IAM-002:** The system shall support organization membership and role assignments.
- **FR-IAM-003:** Every tenant-owned record shall be associated with an organization/tenant identifier.
- **FR-IAM-004:** The server shall derive tenant access from authenticated membership, not trust a client-supplied tenant ID alone.
- **FR-IAM-005:** The system shall reject cross-tenant reads and writes, including through nested resources, exports, WebSockets and background jobs.
- **FR-IAM-006:** Authorization failures shall not disclose whether another tenant's private resource exists.
- **FR-IAM-007:** Token/session expiration, refresh, revocation and logout behavior shall be documented and tested.
- **FR-IAM-008:** Security-sensitive actions shall be auditable.
- **FR-IAM-009:** The system shall protect against brute-force and common authentication abuse using proportionate controls.

### 4.2 Organization and user administration

- **FR-ORG-001:** Authorized users shall view their organization profile.
- **FR-ORG-002:** Authorized organization administrators shall update permitted organization settings.
- **FR-ORG-003:** Organization administrators shall invite, deactivate or manage members according to the approved invitation model.
- **FR-ORG-004:** The system shall prevent unauthorized privilege escalation.
- **FR-ORG-005:** Organization membership and role changes shall be audited.

### 4.3 Device lifecycle

- **FR-DEV-001:** Authorized users shall register a device with a unique device identifier and required metadata.
- **FR-DEV-002:** The system shall validate device identifiers and prevent prohibited duplicates.
- **FR-DEV-003:** Authorized users shall view, update, deactivate and inspect devices within their tenant.
- **FR-DEV-004:** Device records shall expose lifecycle state and last-seen information.
- **FR-DEV-005:** The system shall associate sensor definitions or telemetry capabilities with devices.
- **FR-DEV-006:** Device provisioning credentials shall be generated, stored and rotated using a secure design; plaintext secrets shall not be exposed after initial issuance.
- **FR-DEV-007:** Device state transitions shall be validated and auditable.
- **FR-DEV-008:** A simulator shall be able to create and publish telemetry for registered demo devices.

### 4.4 Telemetry ingestion and processing

- **FR-TEL-001:** The platform shall accept device telemetry through MQTT.
- **FR-TEL-002:** The ingestion contract shall define topic structure, payload schema, timestamps, units and versioning.
- **FR-TEL-003:** The ingestion layer shall authenticate or otherwise verify the publishing device identity.
- **FR-TEL-004:** Invalid messages shall be rejected or quarantined with an observable reason; they shall not silently corrupt stored data.
- **FR-TEL-005:** The pipeline shall handle duplicate message delivery idempotently using a documented identity strategy.
- **FR-TEL-006:** The pipeline shall define ordering semantics and behavior for late/out-of-order events.
- **FR-TEL-007:** The pipeline shall expose retry, dead-letter or quarantine behavior for processing failures.
- **FR-TEL-008:** Accepted telemetry shall be persisted with tenant, device, metric, event time and ingestion time context.
- **FR-TEL-009:** The system shall expose telemetry query APIs with bounded time ranges and pagination/aggregation controls.
- **FR-TEL-010:** The system shall support configurable simulator profiles and repeatable test scenarios.
- **FR-TEL-011:** The system shall apply backpressure or bounded buffering to prevent unbounded memory growth.
- **FR-TEL-012:** Telemetry retention and downsampling policies shall be documented and configurable where feasible.

### 4.5 Real-time monitoring

- **FR-RT-001:** Authorized users shall view device status and latest telemetry.
- **FR-RT-002:** The frontend shall receive live updates through an authenticated real-time channel.
- **FR-RT-003:** Real-time subscriptions shall be tenant-scoped and resource-authorized.
- **FR-RT-004:** The UI shall clearly indicate stale data, disconnected state and reconnection status.
- **FR-RT-005:** The UI shall support device detail and time-series views.
- **FR-RT-006:** Real-time updates shall not bypass the persistence and authorization model.

### 4.6 Alerts and incidents

- **FR-ALT-001:** Authorized users shall create, update, enable and disable threshold rules.
- **FR-ALT-002:** Rules shall support metric, comparison operator, threshold, severity and applicable device/scope.
- **FR-ALT-003:** Evaluation shall define sampling/window behavior, missing-data behavior and recovery behavior.
- **FR-ALT-004:** Repeated matching events shall be deduplicated or grouped according to documented policy.
- **FR-ALT-005:** Users with permission shall acknowledge and resolve incidents.
- **FR-ALT-006:** Incident state transitions shall be validated and audited.
- **FR-ALT-007:** Notification delivery shall record attempts and outcomes and support bounded retry.
- **FR-ALT-008:** Notification failures shall not erase or lose the underlying incident.
- **FR-ALT-009:** Anomaly detection shall be optional and separately evaluated; threshold rules must work without ML.

### 4.7 Analytics and exports

- **FR-AN-001:** Authorized users shall view historical telemetry for permitted devices.
- **FR-AN-002:** The platform shall provide useful aggregations such as minimum, maximum, average and count where applicable.
- **FR-AN-003:** Queries shall enforce tenant scope and bounded resource usage.
- **FR-AN-004:** Users shall export permitted data to CSV.
- **FR-AN-005:** Exports shall be tenant-scoped, auditable where appropriate and protected against injection/formula risks in spreadsheet applications.
- **FR-AN-006:** Dashboard metrics shall state their time range, units and aggregation semantics.

### 4.8 Audit and operations

- **FR-OPS-001:** The platform shall record important security and administrative events.
- **FR-OPS-002:** Health and readiness endpoints shall distinguish application health from dependency readiness.
- **FR-OPS-003:** Logs shall be structured and must not contain credentials, tokens or unnecessary personal data.
- **FR-OPS-004:** The system shall expose operational metrics for ingestion, processing, API health and notification delivery.
- **FR-OPS-005:** Database schema changes shall be managed through versioned migrations.
- **FR-OPS-006:** Backup and restore procedures shall be documented and tested in the target deployment model.

### 4.9 Requirements added during Phase 0 review (2026-12-30)
These were added by the user's Phase 0 decisions. They are binding alongside §4/§5 and traced in `docs/TRACEABILITY.md`. The original 77 FR/NFR requirements above are unchanged.

| Id | Requirement | Source |
|---|---|---|
| UR-1 | Tenant isolation shall be preserved as a critical security requirement throughout development; any cross-tenant defect is release-blocking. | review round 1 |
| UR-2 | Negative security tests shall cover cross-tenant access, background workers, WebSockets, exports and database connection pooling. | review round 1 |
| UR-3 | Mosquitto persistence, offline delivery, authentication, topic ACLs and reconnection shall be tested before the ingestion architecture is finalised. | review round 1 |
| UR-4 | Kafka, Redis or other infrastructure shall not be introduced without a demonstrated (measured) requirement. | review round 1 |
| UR-5 | All architecture decisions shall be documented in ADRs. | review round 1 |
| UR-6 | MFA shall be mandatory for platform administrators and organisation administrators before any production release. | review round 1 (ADR-0006 C-6.1) |
| C-3.1–C-3.6 | The outbox shall provide idempotency, bounded retry, dead-letter processing, backlog monitoring, load testing and a documented migration path. | ADR-0003 |
| C-4.1–C-4.6 | PostgreSQL/TimescaleDB versions, extensions, licensing, images, migration and restore procedures shall be pinned and validated. | ADR-0004 |
| C-9.1–C-9.4 | Database notifications shall be wake-up signals only; REST/DB is authoritative; clients shall reconnect, resubscribe and recover missed critical updates with authorisation checks. | ADR-0007 |
| C-10.1–C-10.7 | Alert evaluation shall define event- vs ingestion-time use, maximum lateness, duplicate handling, recovery/hysteresis and stale/offline behaviour; late telemetry shall not silently cause missed incidents; limitations and future rule types shall be documented. | ADR-0008 |
| C-11.1–C-11.7 | Webhooks shall have SSRF protection, private-IP/localhost blocking, DNS-rebinding protection, redirect validation, timeouts, signature verification with secret rotation, and bounded retries with delivery audit records. | ADR-0013 |
| C-12.1–C-12.8 | Retention defaults are provisional until a bounded storage measurement validates bytes/point, compression, rollups, capacity projections and backup/recovery; no full W2 load test on the user's local machine; destructive retention reduction or permanent data deletion requires explicit user approval. | ADR-0009 |
| C-14.1–C-14.4 | Release 1 uses four fixed roles with a complete, documented role-permission matrix, consistent across SRS/PRP/authorisation model/traceability, and extensible to database-backed custom roles. | ADR-0014 |
| C-12.9–C-12.10 | The measured storage and backup/restore evidence shall be kept in ADR-0009; production capacity planning shall account for backups, WAL, indexes and operational headroom. | ADR-0009 (D-12 final) |
| C-25.1–C-25.4 | Known image vulnerabilities may be excepted for local development only (conditional on evidence review); all services shall stay bound to 127.0.0.1; deployment outside the development machine requires a fresh scan with remediation or explicit per-CVE re-acceptance (gate G-VULN); re-scan on image changes, phase gates and exception expiry. | D-25, security/VULNERABILITY_REVIEW_D25.md |
| C-15.1–C-15.2 | Authentication throttling and security-critical rate limits shall be enforced consistently across application instances; approximate general rate limiting is acceptable only if documented and unable to weaken security-critical controls. | ADR-0015 |

## 5. Non-functional requirements

- **NFR-SEC-001:** Enforce least privilege and deny-by-default authorization.
- **NFR-SEC-002:** Encrypt network traffic in deployed environments; protect secrets using environment/secret-management mechanisms.
- **NFR-SEC-003:** Passwords must use an established adaptive password hashing algorithm.
- **NFR-SEC-004:** Apply input validation, output encoding, secure cookie/token handling and CSRF protections where relevant.
- **NFR-SEC-005:** Tenant isolation must be enforced at service/data-access boundaries and tested negatively.
- **NFR-REL-001:** Transient dependency failures must be handled with bounded retries and clear failure states.
- **NFR-REL-002:** Event processing must have documented delivery and idempotency semantics.
- **NFR-PERF-001:** Establish measurable performance targets after workload assumptions are approved; do not invent benchmark claims.
- **NFR-PERF-002:** Telemetry and analytics queries must be bounded and indexed appropriately.
- **NFR-SCALE-001:** Components with distinct scaling needs must have clear boundaries, even if initially deployed together.
- **NFR-OBS-001:** Critical workflows must emit actionable logs, metrics and traces where justified.
- **NFR-UX-001:** The application must be responsive, keyboard-usable and provide accessible labels and focus states.
- **NFR-UX-002:** Every major view must handle loading, empty, error, stale and success states.
- **NFR-MAINT-001:** Public interfaces and domain boundaries must be documented; avoid unnecessary coupling.
- **NFR-TEST-001:** Critical business rules, access controls and ingestion behavior must have automated tests.
- **NFR-PORT-001:** Local development must be reproducible using documented tooling and container orchestration.

## 6. Data entities — initial conceptual model

- User
- Organization/Tenant
- Membership
- Role / Permission. *Phase 0 resolution (ADR-0014, C-14.1):* in release 1 this entity is realised as a fixed, code-defined role→permission matrix, with no database tables. Database-backed custom roles are a documented future extension that does not change the permission identifiers.
- Device
- DeviceCredential
- Sensor / MetricDefinition
- TelemetryEvent
- AlertRule
- Alert / Incident
- NotificationAttempt
- AuditEvent
- DeviceStatusEvent

Claude must validate normalization, cardinality, tenant ownership, retention and indexing before finalizing the physical schema.

## 7. Key acceptance scenarios

1. A user from Tenant A cannot read, update, delete, export or subscribe to Tenant B resources.
2. A device with valid credentials publishes a valid MQTT message; the event is validated, processed and persisted.
3. A duplicate message does not create duplicate logical telemetry or duplicate incidents beyond the defined policy.
4. A malformed message is rejected/quarantined and observable.
5. A device detail view shows latest and historical data with correct units and timestamps.
6. A configured threshold produces an incident; repeated events follow deduplication rules.
7. An operator without permission cannot edit alert rules or manage organization members.
8. Notification failure does not remove the incident and is visible for retry/inspection.
9. CSV export includes only authorized data and safely handles untrusted strings.
10. A clean checkout can start the documented local environment and run automated tests.

## 8. Requirements traceability

Maintain a requirements-to-design-to-test matrix. Every FR/NFR must map to:
- design component or ADR;
- implementation module;
- test identifier;
- status and evidence.

Do not mark a requirement complete without test evidence or an explicitly documented justified exception.

## 9. Open decisions

> **Phase 0 status (2026-12-30):** each item below now has a decision record. Current statuses are in `docs/DECISION_LOG.md`.


The following require evidence-based recommendations and, where materially consequential, user approval:
- MQTT broker choice and authentication mode; → Mosquitto 2 + Dynamic Security, per-device credentials (ADR-0002, Accepted)
- Redpanda versus Kafka versus simpler broker/worker approach; → PostgreSQL transactional outbox (ADR-0003, Accepted with conditions)
- TimescaleDB versus PostgreSQL-only initial deployment; → PostgreSQL 18 + TimescaleDB (ADR-0004, Accepted with conditions)
- tenancy enforcement model, including possible PostgreSQL row-level security; → app authorisation + composite FKs + RLS (ADR-0005, Accepted)
- invitation and account lifecycle; → server-side sessions, invite-only onboarding, admin MFA before production (ADR-0006, Accepted with conditions)
- telemetry retention and expected workload; → 30 d / 180 d / 2 y candidate defaults, W1/W2/W3 (ADR-0009, Accepted provisionally; final after MX-1)
- deployment target and operational budget; → deferred to Phase 9 with portability preserved (ADR-0010, Accepted in part)
- notification provider; → in-app + SMTP email + signed webhook, no paid provider; production SMTP relay chosen in Phase 9 (ADR-0013, Accepted with conditions)
- anomaly-detection scope and evaluation data. → deferred until reliable telemetry and a baseline evaluation exist (ADR-0008 / D-16, Accepted)

## 10. Definition of done

A requirement is done only when implemented, reviewed, tested, documented and integrated into a reproducible environment. Any deviation must be recorded with rationale and residual risk.
