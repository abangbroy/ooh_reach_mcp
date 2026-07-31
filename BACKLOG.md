# Backlog — ooh_reach_mcp

Deferred work, logged rather than built. Items here are **not** in v1 scope.

## v2 scope (from `brainstorm_final.md` §5)

- [x] [2026-07-30 → done 2026-07-31] Add retry/backoff around Nominatim/Overpass/OSRM calls (context: `/verify` Gate 3 finding #7 — transient 429/503 from shared public servers surfaced as hard errors; Scale Readiness Checklist item.) **Done** via the `upstream_resilience` objective — hand-rolled `retry.py` rather than `tenacity`, to keep `sleep` injectable for deterministic tests and avoid a dependency.
- [ ] [2026-07-30] Streamable HTTP transport (context: `brainstorm_final.md` §5 stretch goal. Explicitly NOT SSE — SSE-only transports are deprecated since MCP spec 2025-03-26.)
- [ ] [2026-07-30] `data.gov.my` datasets as a second tool family — population density, land use (context: §5 stretch. Spec warns this is the likeliest scope-creep trap; do not start until the reach-scoring core is fully shipped.)

## Deferred Definition-of-Done items (from `brainstorm_final.md` §8)

These block the "shipped" claim, not the code.

- [ ] [2026-07-30] Live smoke of all 6 tools in Claude Desktop, including the 3-site comparison demo (context: DoD item 1. **No test has ever hit a real upstream** — all 173 tests are respx-mocked, so real-payload parsing is still unverified. The Overpass `(poly:)` lat/lon bug fixed on 2026-07-31 is exactly the class of defect mocks cannot catch: it only showed up as a live HTTP 400.)
- [ ] [2026-07-30] 5 golden agentic queries passing ≥4/5 (context: DoD item 3 and a global Quality Gate for agent work. Currently no eval suite exists.)
- [ ] [2026-07-30] Publish to PyPI + submit to the official MCP registry (context: DoD item 4. `server.json` is authored; publishing is manual. Do not publish before the live smoke above — a PyPI version number can never be reused.)
- [ ] [2026-07-30] Tag `v0.1.0` and open a tracking issue on GitHub (context: DoD item 9. Repo now exists at `abangbroy/ooh_reach_mcp`; tag and issue still pending.)
- [ ] [2026-07-30] Demo GIF in README (context: DoD item 10. Capture during the Claude Desktop smoke above to avoid doing the demo twice.)

## Open review findings — `upstream_resilience` (all MEDIUM, none blocking)

- [ ] [2026-07-31] Narrow the `except Exception` at `tools.py:139` to `(UpstreamError, ValueError)` (context: `/verify` MEDIUM 1 — a `TypeError` in scoring is currently reported to the user as an upstream warning; if it hits every site, `compare_sites` returns a success-shaped `sites=[]` that misdiagnoses a server bug as upstream flakiness.)
- [ ] [2026-07-31] Delete dead, divergent `comparison.compare_sites` (`comparison.py:65`) (context: `/verify` MEDIUM 2 — only its own tests import it; `server.py:166` routes to `tools.compare_sites`. It never sets `warnings`, so any future caller silently loses the partial-results guarantee. Its 100% coverage hides the deadness.)
- [ ] [2026-07-31] Delete or re-route the `cached()` decorator (`cache.py:128-157`) through `guarded()` (context: `/verify` MEDIUM 3 — no production caller, and it preserves the exact pre-fix pattern that caused the round-1 HIGH: one acquire per call, no retry integration. Anyone adopting `@cached` for a retrying fetch reintroduces the bug with the fix nominally in place.)
- [ ] [2026-07-31] Add an aggregate deadline to `compare_sites` via `asyncio.wait_for` (context: `/verify` MEDIUM 4 — 10 sites x 2 Overpass calls on one 1 req/s host limiter is >=20s even when everything succeeds, >=60s under retries, ~900s if all time out. Correctly gating retries raised the worst case. Exceeding the MCP client's own timeout gives a client-side failure instead of the partial results this feature exists to deliver.)
- [ ] [2026-07-31] Strengthen the Finding-1 regression test (`test_wiring.py:150`) (context: `/verify` MEDIUM 6 — it asserts acquire *count* with `min_interval=0`, so it would still pass if `attempt()` were reordered to fetch-then-acquire, and it cannot observe the >=1 req/s floor. Both properties verified correct today by probe, but undefended by the suite.)
- [ ] [2026-07-31] Inject `sleep` into `test_wiring.py:116` (context: `/verify` Gate 4 warning — `retry-after: "0"` does not floor the 0.5s base backoff, so the test really sleeps 0.5s.)
- [ ] [2026-07-31] Speed up `test_guardrails.py` (~1.9s x 13 = 25s of a 71s suite) via a session-scoped FastMCP server fixture (context: per-test server construction; pre-existing, unrelated to `upstream_resilience`.)

## Process / tooling

- [ ] [2026-07-30] Add a "requirement conservation" check to `/audit` comparing `brainstorm_v1.md` → `brainstorm_final.md` (context: amendment A1 — a guardrail specified in v1 was dropped at Layer 3 and stayed invisible to task breakdown, `/verify`, and `/audit`, because every downstream gate validates against `brainstorm_final.md`.)
- [ ] [2026-07-31] Fix `/audit` mode detection — it keys off `.commandcode/` and `AGENTS.md`, neither of which exists, so it reports SINGLE mode where ESCALATE *cannot fire at all* (context: `/audit` M0, now recurring across two objectives. This systematically suppresses the audit's strongest signal; both audits had to override the mechanical mode.)
- [ ] [2026-07-31] Add an "artifact conservation" step to `/audit`: when a finding identifies a spec sentence as the root cause of a CRITICAL/HIGH, verify that sentence was corrected in *every* downstream artifact, not just the spec (context: `/audit` finding A1 — the defective wiring sentence had been copied verbatim from `brainstorm_final.md` into `active_tasks/upstream_resilience_001.md:18`; fixing only the spec would have left a future `/implement` re-deriving the bug and scoring PASS.)
- [ ] [2026-07-31] Add a reverse-coverage check: flag code changes that map to no task file (context: the Overpass `(poly:)` lat/lon fix shipped in this batch with no task and no spec line. It is correct and tested, but no checklist item catches "change without a task" — T2-B3 only catches the inverse. `/verify` Gate 4 missed it because scope-creep was checked at module granularity, and `overpass.py` was a planned file.)
- [ ] [2026-07-30] Scaffold the workspace process files the cycle commands reference but that do not exist: `.claude/CONVENTIONS.md`, `CONTEXT_BUDGET.md`, `MODEL_ROUTING.md`, `docs/INDEX.md` (context: `/verify` Gate 1 flagged these; their absence also caused `/audit` mode detection to misreport SINGLE mode.)
