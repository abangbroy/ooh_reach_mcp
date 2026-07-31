# Changelog

All notable changes to Open Reach are documented here.
This project follows [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Upstream resilience: bounded retry with exponential backoff (honors
  `Retry-After`) for transient errors (408/429/502/503/504 + timeouts) across
  all three clients. `RetryPolicy`/`with_retry` in `retry.py`; `UpstreamError`
  now carries `status_code`/`retry_after_seconds`/`timeout` + a `transient`
  property.
- `compare_sites` partial results: per-site failures (after retries) are
  collected into `CompareSitesResult.warnings` instead of aborting the batch;
  succeeded sites are still ranked. Empty input still raises `ValueError`.
- `CompareSitesResult.warnings` field (additive, non-breaking).

### Fixed
- Overpass `(poly:)` filter coordinate order: now lat-then-lon (was lon-first,
  which made live Overpass return HTTP 400). Regression test added.
- Rate limiter now gates **each retry attempt**, not once per cached call.
  Previously a transient 429/503 (no `Retry-After`) retried after the 0.5s
  backoff while the limiter's 1.0s floor was acquired only once — i.e. "slow
  down" triggered a faster retry, risking an upstream IP/UA block. `guarded()`
  now acquires per attempt; regression test asserts `acquire count == request
  count` across a retried call.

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
