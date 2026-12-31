# Threat model — IoT Nexus 2.0

- **Status:** Proposed (Phase 0) · **Method:** STRIDE per trust boundary + abuse cases from ARCH §8 · **Re-run:** at every phase gate and before Phase 8 verification
- Test ids refer to [TEST_STRATEGY.md](TEST_STRATEGY.md).

## 1. Assets
| Asset | Sensitivity |
|---|---|
| Tenant isolation (all tenant data) | **critical** |
| User credentials and sessions | critical |
| Device MQTT secrets, dynsec state file | critical |
| Webhook signing secrets, `IOTN_DATA_KEY`, DB/broker service credentials | critical |
| Telemetry, incidents, rules | high (business-confidential) |
| Audit log integrity | high |
| Availability of ingestion and alerting | high |
| Personal data: emails, names, IPs | medium (minimised) |

## 2. Trust boundaries
```mermaid
flowchart LR
  subgraph Internet["Untrusted"]
    B[Browser]
    D[Device / attacker device]
    W[Customer webhook host]
  end
  subgraph Edge["TB1/TB2: edge"]
    RP[Reverse proxy TLS]
    MQ[Mosquitto listener TLS]
  end
  subgraph App["TB3: application"]
    API[api]
    ING[ingest]
    WRK[worker]
  end
  subgraph Data["TB4: data"]
    PG[(PostgreSQL)]
    DS[(dynsec file)]
  end
  B -- TB1 --> RP --> API
  D -- TB2 --> MQ --> ING
  API --> PG
  ING --> PG
  WRK --> PG
  API -- dynsec control --> MQ
  WRK -- TB5 outbound --> W
  MQ --- DS
```
TB1 browser↔API · TB2 device↔broker · TB3 broker/app↔DB (internal network) · TB4 data at rest · TB5 app→external (SMTP, webhooks) · TB6 operator/admin (CLI, platform admin) · TB7 supply chain (dependencies, images, CI, agent skills).

## 3. Threats and controls
| ID | Boundary | STRIDE | Threat | Controls | Verification |
|---|---|---|---|---|---|
| TH-01 | TB1 | S | Credential stuffing / brute force | Argon2id, throttling per email+IP, lockout, generic errors, audit; **mandatory TOTP MFA for platform and org admins** (ADR-0006 C-6.1); throttling shared across instances, fail closed (ADR-0015 C-15.1) | T-IAM-009, T-IAM-015, T-IAM-016 |
| TH-02 | TB1 | S | Session theft / fixation | HttpOnly `__Host-` cookie, Secure, SameSite=Lax, rotation on login, idle+absolute expiry, hashed tokens at rest | T-IAM-007 |
| TH-03 | TB1 | T | CSRF on state-changing endpoints | SameSite + double-submit token + Origin check | T-IAM-011 |
| TH-04 | TB1 | E/I | **Broken object-level authorisation / IDOR across tenants** | TenantContext from membership, repo scoping, composite FKs, RLS, 404 non-disclosure | T-IAM-004, T-IAM-005-*, T-IAM-006, T-IAM-012 |
| TH-05 | TB1 | E | Privilege escalation via role change / invitation | Escalation rules (AUTHZ §4), platform admin CLI-only | T-ORG-004 |
| TH-06 | TB1 | I | Cross-tenant leakage via WebSocket | Per-subscribe authorisation, id-only NOTIFY, RLS reads, periodic revalidation | T-RT-003, T-RT-006, T-RT-007, T-RT-009 |
| TH-07 | TB1 | I | Cross-tenant leakage via exports/analytics (continuous aggregates have no RLS) | Explicit org filter in analytics repo, dedicated negative tests | T-AN-003 |
| TH-08 | TB1 | T | CSV/formula injection | Prefix neutralisation, full quoting | T-AN-005 |
| TH-09 | TB1 | T | XSS in device names/tags/notes | React escaping; no `dangerouslySetInnerHTML`; CSP `default-src 'self'`; lint rule | T-UI-SEC-001 (ESLint rule + CSP header test) |
| TH-10 | TB1 | D | API resource exhaustion (huge ranges, unbounded pages) | bounded ranges/points/limits, rate limit, request size limit 1 MiB, timeouts | T-TEL-009, T-AN-002 |
| TH-11 | TB2 | S | Device impersonation / MQTT credential theft | per-device secrets, shown once, broker-side PBKDF2, rotation/disable kicks sessions, TLS in deployed envs | T-DEV-006, T-TEL-003 |
| TH-12 | TB2 | S/T | **Topic spoofing** (device publishes as another device or tenant) | dynsec ACL per device; tenant never taken from topic; no wildcard publish | T-TEL-003 |
| TH-13 | TB2 | T/D | Malformed / oversized / poison payloads | broker max packet 16 KiB, strict schema, message-atomic quarantine, exception isolation | T-TEL-004, T-TEL-007 |
| TH-14 | TB2 | T | Replay / duplicate messages | idempotent key (device, metric, event_time); bounded event-time window | T-TEL-005, T-TEL-006 |
| TH-15 | TB2 | D | Device flood / connection storm | bounded in-flight and queues, broker connection limits, per-device rate metric (enforcement deferred, residual risk RR-07) | T-TEL-011 |
| TH-16 | TB2 | I | Retained messages leaking data to later subscribers | `retain_available false`; devices have no subscribe rights | T-TEL-003 |
| TH-17 | TB3 | E | App DB role bypasses isolation | `iotn_app` NOBYPASSRLS, not owner; platform pool confined (import-linter); SECURITY DEFINER helpers with fixed `search_path` | T-IAM-012, T-ENG-001 |
| TH-18 | TB3 | T | SQL injection | SQLAlchemy bound parameters only; ruff `S608`; no string-built SQL outside reviewed migrations | static check + T-IAM-005-* (malicious id/filter inputs) |
| TH-19 | TB4 | I | Secret disclosure at rest | no device secrets stored; session/invite tokens hashed; webhook secrets AES-GCM; `.env` untracked; DB volume local | T-OPS-003, review |
| TH-20 | TB4 | R | Audit tampering / repudiation | append-only grants (no UPDATE/DELETE for app role); actor + request id; audit for admin actions | T-OPS-001 |
| TH-21 | TB3/TB4 | I | Secrets/tokens in logs | structlog redaction, no body logging, log-capture test asserting no secret patterns | T-OPS-003 |
| TH-22 | TB5 | I/E | **SSRF via webhook URLs** | HTTPS only; resolve-then-connect check against private/loopback/link-local/metadata ranges; no redirects; 10 s timeout; response body not stored | T-ALT-010, T-ALT-015 (full control set: ADR-0013 C-11.1–C-11.7) |
| TH-23 | TB5 | S | Forged webhook calls to customers | HMAC-SHA256 signature with timestamp; documented verification | T-ALT-011 |
| TH-24 | TB6 | E | Default/weak admin credentials | no default admin; CLI bootstrap; demo creds local-only and labelled | review + T-NFR-PORT-001 checks seed refuses non-local env |
| TH-25 | TB7 | T | Dependency / image supply-chain compromise | lockfiles, pinned image digests (Phase 1), `pip-audit`/`npm audit` in CI, Dependabot, minimal deps, GitHub push protection | CI evidence |
| TH-26 | TB7 | T | Malicious agent skill / prompt injection via skill content | Find Skills used for discovery only; no install without approval; skill text treated as untrusted (SKILLS_REGISTRY) | process |
| TH-27 | TB1–TB3 | D | DB outage cascades into data loss | manual-ack backpressure, broker bounded queue, readiness gating | T-TEL-011, T-OPS-002 |
| TH-28 | public repo | I | Secrets committed to a **public** GitHub repo | `.gitignore` for `.env*`, `.env.example` only fake values, push protection (needs repo setting), pre-commit secret check (Phase 1) | CI + setting |

**Phase 2 re-run (2026-12-31): new threats found during design and implementation.**

| ID | Boundary | STRIDE | Threat | Controls | Verification |
|---|---|---|---|---|---|
| TH-29 | TB1 | S/E | Admin takeover by enrolling an attacker's authenticator with only the password, before the real admin enrols | Enrolment needs e-mail possession: invitation token or single-use 30 min link (D-29); the session grants nothing until then (P2-1) | T-IAM-015 |
| TH-30 | TB1/TB6 | E | One tenant's admin resets a multi-org user's password or MFA and takes over their other tenants | Resets are platform-CLI only (D-30); org admins can only deactivate the membership in their own org | T-ORG-004, platform CLI tests |
| TH-31 | TB1 | D | Lock-out of many users behind one IP (office NAT) caused by their own successful attempts counting on the IP key | Successes refund the IP attempt; only failures accumulate (ADR-0015 mechanism unchanged) | T-IAM-020 |
| TH-32 | TB1/TB3 | I | One-time tokens (invitation, enrolment, reset) leaking through URL paths into access or proxy logs | Tokens only in request bodies and URL fragments; route templates logged, never raw paths; no token in any response | T-IAM-021, T-ORG-003 |
| TH-33 | TB3 | E | Ordinary request handlers reaching the BYPASSRLS platform pool | Engine confined to `ops.platform`, created lazily, kept off the shared service container; import-linter contracts | T-ENG-001, T-IAM-018 |
 (need explicit user acceptance)
| ID | Risk | Why accepted for release 1 | Revisit |
|---|---|---|---|
| RR-01 | MFA optional for non-admin roles; no SSO (admins: MFA mandatory before production, C-6.1) | Admin accounts carry the escalation risk and are covered; others rely on throttling + strong passwords | before any public deployment |
| RR-02 | Single broker and DB node (SPOF) | local/demo scope | Phase 9 target decision |
| RR-03 | No dual-secret device rotation (brief device downtime) | simplicity; documented | if field devices need zero-downtime rotation |
| RR-04 | Dynsec state loss forces device secret re-issue | backups mitigate | Phase 8 restore drill |
| RR-05 | Local dev uses plain MQTT/HTTP on 127.0.0.1 | loopback only | TLS mandatory in deployed envs |
| RR-06 | Platform admin cannot inspect tenant data for support | privacy by default | break-glass feature if needed |
| RR-07 | Per-device publish rate not enforced at broker | metric + flag only | Phase 8 load findings |
| RR-08 | **Known CVEs in third-party images** (`docker scout`, 2026-12-30): TimescaleDB 5C/54H (4C and 37H in the Go stdlib of `gosu` and the Timescale tools, not reachable; krb5 1C/3H reachable before authentication on localhost), Mosquitto 0C/20H, Mailpit 0C/1H (dev-only). Backend `perl` 2C/1H **remediated** (perl-base removed; backend 0C/0H). Full list: security/VULNERABILITY_REVIEW_D25.md | Local development only; every port bound to 127.0.0.1; no external exposure | **Accepted for local development only (D-25, user, 2026-12-30).** Local gate passes (80/80 reviewed); non-local gate G-VULN blocks deployment (79 findings). |
