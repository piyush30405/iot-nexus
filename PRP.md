# Product Requirements Prompt (PRP) — IoT Nexus 2.0

## Purpose

This document converts the product vision and SRS into implementation-ready product behavior and delivery constraints. It is intended to guide Claude Code during autonomous implementation.

## Product experience

The product should feel like a credible enterprise IoT operations console: information-dense but readable, consistent navigation, clear hierarchy, accessible interactions, meaningful empty/error states and no decorative metrics that do not represent real data.

### Primary application areas

1. Authentication and organization selection.
2. Overview dashboard.
3. Device fleet and device detail.
4. Sensor/metric detail and telemetry history.
5. Alert rules.
6. Incidents and acknowledgement workflow.
7. Analytics and exports.
8. Organization members and roles.
9. Audit log.
10. Platform administration and system health, restricted to platform administrators. Platform administrators have no implicit access to tenant data (D-8).

## Core user journeys

### Journey A — Organization onboarding
1. User signs in.
2. User creates or joins an organization according to approved account policy. *(Approved policy, ADR-0006: invite-only. A platform admin creates the organisation and invites its first admin; org admins invite members. Platform and org admins must complete MFA, which is mandatory before production.)*
3. Organization administrator configures members and roles.
4. The platform records membership changes in the audit log.

### Journey B — Device onboarding
1. Authorized engineer opens device management.
2. Registers a device with required metadata and metric definitions.
3. The platform issues or configures device credentials through a secure one-time display flow.
4. Engineer configures MQTT connection details using local/dev instructions.
5. Device simulator publishes a test event.
6. Device last-seen and telemetry views update.

### Journey C — Monitoring
1. Operator opens fleet overview.
2. Filters devices by status, group or tags.
3. Opens device detail.
4. Inspects live readings and historical charts.
5. UI indicates stale/disconnected telemetry clearly.

### Journey D — Alert response
1. Authorized user defines a threshold rule.
2. A matching telemetry event is evaluated.
3. Incident is created or grouped under deduplication policy.
4. Notification attempt is recorded.
5. Operator acknowledges and resolves incident.
6. All state transitions are auditable.

### Journey E — Analytics
1. Analyst chooses a permitted device/metric and time range.
2. System returns bounded, aggregated historical data.
3. Analyst exports CSV.
4. Export is tenant-scoped and safely generated.

## UX requirements

- Define design tokens for color, typography, spacing, borders, elevation and status.
- Use a consistent application shell and responsive navigation.
- Use accessible form labels, keyboard focus, semantic controls and contrast.
- Avoid color-only status communication.
- Use charts with units, time ranges, readable axes, tooltips and empty states.
- Show the source/time of last update and distinguish event time from ingestion time.
- Provide confirmation for destructive actions.
- Use realistic demo data; never fabricate live operational data.
- Avoid excessive animation and visual clutter.

## API and contract requirements

- Version public APIs (for example `/api/v1`) and document compatibility strategy.
- Use consistent error envelopes and stable error codes.
- Validate request and response schemas.
- Apply pagination, filtering and bounded date ranges.
- Enforce authorization on every route and resource.
- Define MQTT topic and payload contracts separately from REST contracts.
- Define WebSocket authentication, subscription authorization, reconnection and message schemas.
- Generate and maintain OpenAPI documentation.

## Data and event requirements

- Preserve event timestamp and ingestion timestamp separately.
- Define canonical units and metric metadata.
- Use explicit schema versions.
- Define idempotency keys and duplicate handling.
- Define late-event and out-of-order behavior.
- Avoid unbounded in-memory queues.
- Make processing retries bounded and observable.
- Separate raw/accepted/quarantined event states where justified.
- Establish retention and aggregation policy before production claims.

## Alert product behavior

- Rules must have clear scope, metric, operator, threshold, severity, evaluation window and enabled state.
- Define missing-data semantics and hysteresis/recovery behavior.
- Prevent alert storms through deduplication/grouping and cooldown policy.
- Keep incident state independent of notification delivery.
- Record notification attempts and failure reasons without leaking secrets.

## Security and privacy product behavior

- Tenant context must come from trusted authentication and membership.
- Never rely only on frontend filtering for isolation.
- Do not expose device secrets after initial provisioning.
- Protect MQTT broker credentials and internal service credentials.
- Avoid storing unnecessary personal data.
- Ensure exports, background tasks, WebSockets and audit queries enforce tenant boundaries.
- Include security tests for IDOR, privilege escalation and cross-tenant access.

## Release acceptance

The release must demonstrate all core journeys end-to-end using the simulator. It must include automated tests, setup instructions, operational documentation, known limitations and a reproducible local deployment.

## Phase 0 decisions affecting product behaviour (2026-12-30)
These refine, but do not remove, the behaviour above. Details are in `docs/DECISION_LOG.md` and the ADRs.
- **Roles:**
  - four fixed organisation roles (org_admin, engineer, operator, analyst) with the complete permission matrix in `docs/AUTHZ_MODEL.md`;
  - navigation adapts to permissions, but enforcement is server-side;
  - custom roles are a future extension (ADR-0014).
- **Live updates:**
  - the UI recovers after disconnects (re-subscribe, snapshot, change feeds);
  - it shows a "While you were disconnected" summary of incident and device-status changes;
  - it always shows the freshness of live data (ADR-0007).
- **Alerts:**
  - threshold rules use event time;
  - incidents found from late (buffered) telemetry are flagged "detected late", with both breach time and detection time shown;
  - device offline/stale is shown prominently, but release 1 has no "device offline" alert rule. That rule type, and window-average rules, are documented future capabilities (ADR-0008 §5–§6).
- **Notifications:**
  - in-app, email and signed webhooks;
  - webhook URLs must be public HTTPS endpoints;
  - redirects are not followed;
  - signing secrets can be rotated with an overlap window (ADR-0013).
- **Retention:**
  - raw telemetry 30 days, 1-minute aggregates 180 days, 1-hour aggregates 2 years (provisional, ADR-0009);
  - the UI states which resolution a chart uses and that raw drill-down is limited to the raw retention.
- **Anomaly detection** is not part of release 1 (D-16).

## Scope control

Any new feature must be assessed for user value, security implications, data model impact, operational burden and testing cost. Do not add features simply to make the project appear larger.
