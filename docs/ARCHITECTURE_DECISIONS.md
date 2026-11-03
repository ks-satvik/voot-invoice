# Architecture decisions

## ADR-001: modular monorepo

Frontend, API, worker, infrastructure, tests, samples, and learning material live together so a portfolio reviewer can trace an interaction end to end. Independent deployable processes remain separate. Multiple repositories would isolate release ownership better at very large scale but add coordination overhead now.

## ADR-002: cookie session plus CSRF

A signed short-lived JWT is placed in an HttpOnly, SameSite cookie so frontend JavaScript cannot read it. A second random token must match a request header for writes. Bearer tokens are convenient for third-party APIs but more easily leaked by browser storage mistakes.

## ADR-003: relational metadata, object file bytes

PostgreSQL handles normalized, transactional business data. Blob Storage holds large binary originals. Putting binaries in PostgreSQL would simplify backup coupling but increase database size and serving cost.

## ADR-004: queue-based extraction

Uploads enqueue work instead of calling OCR synchronously. This adds eventual consistency and a worker service but improves latency, retryability, burst handling, and failure isolation.

## ADR-005: provider interfaces and explicit demo mode

Stage one uses deterministic data only for a known sample name. Arbitrary files remain available for manual review. The Azure provider contract is present but intentionally raises until stage two supplies credentials and validation. This avoids presenting fabricated output as AI.

## Local versus Azure

Compose uses PostgreSQL, Azurite, local environment values, and mounted source. Azure production will use Container Apps, Azure Database for PostgreSQL, real Storage accounts, managed identities/Key Vault, private endpoints, production cookie settings, and autoscaling. The storage and queue interfaces keep business code unchanged.

