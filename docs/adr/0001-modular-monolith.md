# ADR-0001 — Modular monolith with separately scalable processes

- **Status:** **Accepted** (Phase 0 sign-off, 2026-12-30) · **Approval:** routine · **Date:** 2026-12-30
- **Requirements:** NFR-SCALE-001, NFR-MAINT-001, ARCH §1

## Context
The product has components with different scaling profiles. Ingestion is CPU-bound validation plus write-heavy DB work. The API is request/response. Background work (rule evaluation, notifications, scheduled jobs) needs retries and isolation from user latency. The team is one developer plus agents, and there is no measured scale yet.

## Options
1. **Microservices** (separate repos/services per domain). Independent deploys, but network contracts, distributed transactions and N× the CI/ops cost for no measured benefit.
2. **Single process** doing API, MQTT consumption and workers. Simplest, but an ingestion burst degrades the API, and the API cannot be scaled without also scaling the consumer.
3. **Modular monolith, one codebase and image, several process roles.** Domain modules have explicit public interfaces. The same image runs as `api`, `ingest` or `worker`.

## Decision
Option 3. One Python package (`iotnexus`) with domain modules: `identity`, `orgs`, `devices`, `telemetry`, `alerts`, `notifications`, `analytics`, `audit`, `ops`. Three entrypoints:

| Process | Responsibility | Scales by |
|---|---|---|
| `api` | REST `/api/v1`, WebSocket, OpenAPI, health | HTTP concurrency |
| `ingest` | MQTT shared-subscription consumer → validate → persist → outbox | message rate (MQTT shared subscription) |
| `worker` | outbox handlers (rule eval, notifications), scheduled jobs (offline detection, broker reconciliation, retention housekeeping) | outbox depth (`SKIP LOCKED` lets N workers cooperate) |

Rules: routes and MQTT handlers are thin and call module services. Modules talk only through their `service` interface, never to another module's tables. Cross-module async work goes through the outbox (ADR-0003).

## Rationale
It gives the scaling boundaries NFR-SCALE-001 asks for without distributed-systems overhead. Splitting out a service later is a mechanical move of a module plus its process role.

## Consequences
- One dependency set; a dependency CVE affects all roles.
- One DB schema: module ownership of tables is a convention, checked in review (an import-linter rule is planned in Phase 1).

## Risks
- Module boundaries erode over time → mitigated by an import-linter contract in CI.

## Revisit when
Measured load shows a process role needs a different runtime or language, or several teams need independent deploy cadence.
