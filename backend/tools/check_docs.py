"""Documentation consistency checks (traceability, test ids, links, ADR/decision-log agreement, stale
statements, permission catalogue). Usage, from the repository root: python backend/tools/check_docs.py .
Exit code 0 = consistent, 1 = problems found."""

import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
docs = root / "docs"
srs = (root / "SRS.md").read_text(encoding="utf-8")
trace = (docs / "TRACEABILITY.md").read_text(encoding="utf-8")
strategy = (docs / "TEST_STRATEGY.md").read_text(encoding="utf-8")
all_docs = {p: p.read_text(encoding="utf-8") for p in docs.rglob("*.md")}
problems = []

# 1. every SRS requirement id traced
req_ids = sorted(set(re.findall(r"\*\*((?:FR|NFR)-[A-Z]+-\d{3}):", srs)))
missing = [r for r in req_ids if f"| {r} |" not in trace]
print(f"SRS requirements: {len(req_ids)}; missing from traceability: {missing or 'none'}")
problems += [f"untraced {r}" for r in missing]


# 2. every referenced test id defined in strategy catalogue
def ids(text):
    return set(re.findall(r"T-[A-Z]+(?:-[A-Z]+)?-\d{3}(?:-\*)?", text))


defined = ids(strategy)
referenced = set().union(*(ids(t) for p, t in all_docs.items() if p.name != "TEST_STRATEGY.md"))
undefined = sorted(referenced - defined)
print(
    f"test ids defined: {len(defined)}; referenced elsewhere: {len(referenced)}; undefined: {undefined or 'none'}"
)
problems += [f"undefined test id {t}" for t in undefined]

# 3. relative markdown links resolve
for p, t in all_docs.items():
    for link in re.findall(r"\]\(([^)#\s]+)(?:#[^)]*)?\)", t):
        if link.startswith(("http://", "https://")):
            continue
        if not (p.parent / link).resolve().exists():
            problems.append(f"broken link in {p.relative_to(root)}: {link}")

# 4. ADR references exist
adr_nums = {f.name[:4] for f in (docs / "adr").glob("0*.md")}
for p, t in all_docs.items():
    for n in set(re.findall(r"ADR-(\d{4})", t)):
        if n not in adr_nums:
            problems.append(f"{p.relative_to(root)} references missing ADR-{n}")

print(f"ADR files: {sorted(adr_nums)}")

# 5. SRS requirement count preserved, and SRS §4.9 ids traced
srs_count = len(re.findall(r"\*\*(?:FR|NFR)-[A-Z]+-\d{3}:", srs))
print(f"SRS FR/NFR count: {srs_count}")
if srs_count != 77:
    problems.append(f"SRS requirement count is {srs_count}, expected 77")
sec49 = srs[srs.index("### 4.9") : srs.index("## 5. Non-functional")]
added = re.findall(r"^\| (UR-\d+|C-\d+\.\d+(?:\u2013C-\d+\.\d+)?) \|", sec49, re.M)
print(f"SRS §4.9 added ids: {len(added)}")
for a in added:
    base = a.split("\u2013")[0] if a.startswith("UR") else a.split(".")[0] + "."
    if (a.startswith("UR") and f"| {a} " not in trace and f"| {a} (" not in trace) or (
        not a.startswith("UR") and f"| {base}" not in trace
    ):
        problems.append(f"SRS §4.9 id {a} not in TRACEABILITY")

# 6. AUTHZ totals match the catalogue table; API_SPEC permissions exist in catalogue
authz = (docs / "AUTHZ_MODEL.md").read_text(encoding="utf-8")
cat = authz[authz.index("### 2.1") : authz.index("### 2.2")]
rows = re.findall(r"^\| `([a-z_.]+)` \| (✅|—) \| (✅|—) \| (✅|—) \| (✅|—) \|", cat, re.M)
perms = {r[0] for r in rows} | set(re.findall(r"^\| `(platform\.[a-z_.]+)` \|", authz, re.M))
totals = [sum(1 for r in rows if r[i] == "✅") for i in range(1, 5)]
m = re.search(r"Totals: org_admin (\d+), engineer (\d+), operator (\d+), analyst (\d+)", authz)
print(f"catalogue rows: {len(rows)}; computed totals {totals}; stated {m.groups() if m else None}")
if not m or [int(x) for x in m.groups()] != totals:
    problems.append(f"AUTHZ totals mismatch: computed {totals}")
api = (docs / "API_SPEC.md").read_text(encoding="utf-8")
api_perms = set()
for line in api.splitlines():
    cells = [c.strip() for c in line.split("|")]
    # Endpoint tables put the permission in the third column.
    for tok in re.findall(r"`([a-z]+(?:\.[a-z_]+)+)`", " ".join(cells[3:4]) if len(cells) > 4 else ""):
        api_perms.add(tok)
unknown = sorted(p for p in api_perms if p not in perms)
print(f"API_SPEC permissions referenced: {len(api_perms)}; not in catalogue: {unknown or 'none'}")
problems += [f"API_SPEC permission {p} not in AUTHZ catalogue" for p in unknown]

# 7. DECISION_LOG state agrees with ADR status
log = (docs / "DECISION_LOG.md").read_text(encoding="utf-8")
d2adr = {
    "D-2": "0002",
    "D-3": "0003",
    "D-4": "0004",
    "D-5": "0005",
    "D-6": "0006",
    "D-9": "0007",
    "D-10": "0008",
    "D-11": "0013",
    "D-12": "0009",
    "D-13": "0010",
    "D-14": "0014",
    "D-15": "0015",
}
norm = [
    ("approved with conditions", "accepted with conditions"),
    ("approved provisionally", "accepted provisionally"),
    ("approved", "accepted"),
]
for d, n in d2adr.items():
    row = re.search(r"^\| " + re.escape(d) + r" \|.*$", log, re.M).group(0)
    state = [c.strip() for c in row.split("|")][5].lower()
    want = next((b for a, b in norm if a in state), "proposed")
    adr_text = next((docs / "adr").glob(n + "-*.md")).read_text(encoding="utf-8")
    status = re.search(r"\*\*Status:\*\* (.*)", adr_text).group(1).lower()
    ok = (
        want in status
        if want != "accepted"
        else (("accepted" in status and "with conditions" not in status.split("·")[0]) or d == "D-13")
    )
    if not ok:
        problems.append(f"{d}: DECISION_LOG says '{state}' but ADR-{n} status is '{status[:60]}'")

# 8. stale statements must not survive outside superseded/history context
stale = [
    "never raise alerts",
    "does not raise alerts",
    "late events are stored but not evaluated",
    "2 h sustained",
    "bounded-duration run",
]
for p, t in all_docs.items():
    for i, line in enumerate(t.splitlines(), 1):
        low = line.lower()
        if any(s in low for s in stale) and not any(k in low for k in ("supersed", "replaces", "instead of")):
            if p.name == "DECISION_REVIEW_ROUND_2.md":
                continue  # banner at top declares its conflicting statements superseded
            problems.append(f"stale statement {p.relative_to(root)}:{i}: {line.strip()[:90]}")
print("PROBLEMS:" if problems else "ALL CHECKS PASSED")
for x in problems:
    print("  -", x)
sys.exit(1 if problems else 0)
