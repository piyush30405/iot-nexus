# ADR-0014 — Authorization model: fixed roles with a code-defined permission matrix

- **Status:** **Accepted with conditions** (user, 2026-12-30, D-14) · **Date:** 2026-12-30

## Conditions of acceptance (user, 2026-12-30)
| # | Condition | How it is met |
|---|---|---|
| C-14.1 | Resolve the inconsistency with the original SRS | SRS §6 and §3 amended in place (dated note): "Role / Permission" is realised as a code-defined role→permission matrix, not tables, in release 1 |
| C-14.2 | Update the SRS, PRP, authorisation model and traceability matrix | SRS §3/§4.9/§6, PRP "Phase 0 decisions", AUTHZ_MODEL §2–§3, TRACEABILITY rows FR-IAM-002 and C-14.x |
| C-14.3 | Define the **complete** role-permission matrix | AUTHZ_MODEL §2 (permission catalogue: every permission, its holders, endpoints and MFA requirement); test T-IAM-017 asserts code = document, and T-IAM-010 that every route maps to a catalogued permission |
| C-14.4 | Keep the permission architecture extensible for future database-backed custom roles | rules below |

### Extensibility rules (C-14.4), enforced from Phase 2
1. Authorisation checks call only `policy.require(ctx, Permission.X)`. **Never compare role names** outside `orgs/policy.py`. A lint/test (T-IAM-017) fails on `role ==` / `role in` elsewhere.
2. `Permission` is an enum of stable string values (`"device.create"`), which the API and audit log store as strings. Permission strings are never renamed, only deprecated.
3. The only role-dependent function is `permissions_for(role) -> frozenset[Permission]`. A future `roles`/`role_permissions` table replaces this one function. Membership rows already reference the role by a stable key.
4. The `TenantContext` carries the resolved permission set, not the role, so services are unaware of where permissions come from.
5. Role escalation rules (AUTHZ_MODEL §4) are written in terms of permission sets (a user cannot grant a permission set larger than their own). They therefore carry over unchanged to custom roles.
- **Requirements:** FR-IAM-002, FR-ORG-003/004, NFR-SEC-001, SRS §3 ("final permission matrix must be documented before implementation"), SRS §6 entity "Role / Permission". Matrix: [AUTHZ_MODEL.md](../AUTHZ_MODEL.md)

## Context
Five personas, four of them org-scoped (PROJECT_DESCRIPTION §4). The SRS lists "Role / Permission" as a conceptual entity but asks only for role assignments and prevention of privilege escalation. Every authorisation path must be testable and deny-by-default.

## Options
| Option | Description | Pros | Cons |
|---|---|---|---|
| A. **Fixed roles in code** | 4 org roles (`org_admin`, `engineer`, `operator`, `analyst`) + platform flag; role→permission map is a constant; one role per membership | Small, reviewable surface; exhaustive tests possible (every route × role, generated); no admin UI for permissions; no escalation via permission editing | Customers cannot tailor roles; adding a role needs a release |
| B. Role/permission tables (RBAC, custom roles per org) | Orgs define roles from a permission catalogue | Flexible; matches the SRS entity literally | Much larger attack and test surface (role editing is itself privilege-sensitive); UI + migration work; combinatorial testing; risk of orgs creating over-privileged roles |
| C. Policy engine (OPA/Rego, Cedar, Casbin) | Externalised policies evaluated per request | Expressive (ABAC: tags, ownership, time) | New dependency or sidecar (UR-4); policy language to learn and test; overkill for 4 roles |
| D. Per-resource ACLs (e.g. per device or per tag group) | Fine-grained sharing inside an org | Supports large orgs with sub-teams | Every query gains an ACL join; complicates RLS and caching; no stated requirement |

## Decision (proposed)
**Option A.**
- Permissions are named strings (`device.create`, `rule.write`, …), declared on every route (deny by default, T-IAM-010) and checked in services.
- The role → permission map lives in `orgs/policy.py` as an immutable mapping, mirrored in AUTHZ_MODEL §2. A test asserts the code and the document agree.
- Escalation rules (AUTHZ_MODEL §4): last-admin protection, no self-promotion, no API path to `is_platform_admin`.
- Platform admin is a user flag with **no implicit tenant access** (Accepted, D-8).

## Trade-offs accepted
- Organisations cannot create custom roles in release 1.
- No intra-org partitioning (e.g. "operators of site A only").

## Migration path
Because permissions are already named strings, moving to option B later means:
1. add `roles` and `role_permissions` tables, seeded with the four built-in roles;
2. point `memberships.role` at `roles.id`;
3. replace the constant map lookup with a cached table lookup.

Routes and services do not change. Per-resource scoping (option D) would be a separate ADR, because it interacts with RLS.

## Consequences
- The SRS §6 entity "Role / Permission" is realised in code, not in tables. This deviation is recorded in DECISION_LOG.
