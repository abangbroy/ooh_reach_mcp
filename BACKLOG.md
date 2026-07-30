# Backlog — ooh_reach_mcp

Deferred work, logged rather than built. Items here are **not** in v1 scope.

## v2 scope (from `brainstorm_final.md` §5)

- [ ] [2026-07-30] Add retry/backoff (`tenacity` or equivalent) around Nominatim/Overpass/OSRM calls (context: `/verify` Gate 3 finding #7 — transient 429/503 from shared public servers currently surface as hard errors; Scale Readiness Checklist item. Spec defers retry to v2, and the TTL cache absorbs most repeat load in the meantime.)
- [ ] [2026-07-30] Streamable HTTP transport (context: `brainstorm_final.md` §5 stretch goal. Explicitly NOT SSE — SSE-only transports are deprecated since MCP spec 2025-03-26.)
- [ ] [2026-07-30] `data.gov.my` datasets as a second tool family — population density, land use (context: §5 stretch. Spec warns this is the likeliest scope-creep trap; do not start until the reach-scoring core is fully shipped.)

## Deferred Definition-of-Done items (from `brainstorm_final.md` §8)

These block the "shipped" claim, not the code.

- [ ] [2026-07-30] Live smoke of all 6 tools in Claude Desktop, including the 3-site comparison demo (context: DoD item 1. **No test has ever hit a real upstream** — all 152 tests are respx-mocked, so real-payload parsing is still unverified.)
- [ ] [2026-07-30] 5 golden agentic queries passing ≥4/5 (context: DoD item 3 and a global Quality Gate for agent work. Currently no eval suite exists.)
- [ ] [2026-07-30] Publish to PyPI + submit to the official MCP registry (context: DoD item 4. `server.json` is authored; publishing is manual. Do not publish before the live smoke above — a PyPI version number can never be reused.)
- [ ] [2026-07-30] Tag `v0.1.0` and open a tracking issue on GitHub (context: DoD item 9. Repo now exists at `abangbroy/ooh_reach_mcp`; tag and issue still pending.)
- [ ] [2026-07-30] Demo GIF in README (context: DoD item 10. Capture during the Claude Desktop smoke above to avoid doing the demo twice.)

## Process / tooling

- [ ] [2026-07-30] Add a "requirement conservation" check to `/audit` comparing `brainstorm_v1.md` → `brainstorm_final.md` (context: amendment A1 — a guardrail specified in v1 was dropped at Layer 3 and stayed invisible to task breakdown, `/verify`, and `/audit`, because every downstream gate validates against `brainstorm_final.md`.)
- [ ] [2026-07-30] Scaffold the workspace process files the cycle commands reference but that do not exist: `.claude/CONVENTIONS.md`, `CONTEXT_BUDGET.md`, `MODEL_ROUTING.md`, `docs/INDEX.md` (context: `/verify` Gate 1 flagged these; their absence also caused `/audit` mode detection to misreport SINGLE mode.)
