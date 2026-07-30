# Changelog

All notable changes to Open Reach are documented here.
This project follows [Semantic Versioning](https://semver.org/).

## [0.1.0] — 2026-07-30

### Added
- First release. MCP server over **stdio** transport using FastMCP 3.x.
- Six tools: `geocode`, `reverse_geocode`, `isochrone`, `catchment_pois`,
  `site_reach_score` (composite reach score, gravity-model + walkability
  methodology), `compare_sites` (deterministic multi-site ranking).
- Async upstream clients for Nominatim, OSRM (table-based isochrone), and
  Overpass (enum-constrained POI queries — no free-text QL surface).
- TTL cache + per-host rate limiting; configurable via environment.
- Pydantic v2 typed tool I/O with coordinate-range + enum-category guardrails.
- Test suite: 132 tests, 99% coverage (primary scoring/ranking gate is
  exact-match arithmetic, network-mocked via respx).

### Notes
- `transit` mode falls back to the OSRM `foot` profile (documented limitation).
- Reach-scoring methodology is public urban-analytics only (see README).
