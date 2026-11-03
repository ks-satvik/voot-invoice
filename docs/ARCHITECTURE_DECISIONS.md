# Architecture decisions

## ADR-001: modular monorepo

Frontend, API, worker, infrastructure, tests, generated samples, evaluation manifests, and operational documentation live together so releases remain traceable across component boundaries. Independent deployable processes remain separate. Multiple repositories would isolate release ownership better at very large scale but add coordination overhead now.

## ADR-002: cookie session plus CSRF

A signed short-lived JWT is placed in an HttpOnly, SameSite cookie so frontend JavaScript cannot read it. A second random token must match a request header for writes. Bearer tokens are convenient for third-party APIs but more easily leaked by browser storage mistakes.

## ADR-003: relational metadata, object file bytes

PostgreSQL handles normalized, transactional business data. Blob Storage holds large binary originals. Putting binaries in PostgreSQL would simplify backup coupling but increase database size and serving cost.

## ADR-004: queue-based extraction

Uploads enqueue work instead of calling OCR synchronously. This adds eventual consistency and a worker service but improves latency, retryability, burst handling, and failure isolation.

## ADR-005: provider interfaces and explicit fixture mode

Fixture mode uses deterministic data only for a known generated sample name. Arbitrary files remain available for manual review. The Azure provider uses the maintained Document Intelligence SDK, tries the prebuilt invoice model before receipt fallback, normalizes SDK output, and classifies provider failures as retryable or permanent. Provider selection is explicit; missing Azure configuration never silently becomes a fixture prediction.

## ADR-006: deterministic rules before optional LLM assistance

Arithmetic validation, currency/date checks, duplicate detection, and review-risk scoring are deterministic. GL recommendations begin with an organization-scoped keyword baseline, and Azure OpenAI may only rerank allowlisted account IDs. This improves reproducibility and prevents hallucinated accounts. The tradeoff is reduced recall when account descriptions and keywords are sparse.

## ADR-007: strict normalized AI boundaries

External provider output is converted to Pydantic models before business logic sees it. Raw extraction data and field evidence remain available for traceability, but downstream services consume normalized dates, decimals, currencies, line items, and confidence maps. Azure OpenAI responses use structured output models and are checked against supplied identifiers. This adds mapping code but prevents loosely typed provider payloads from contaminating the domain model.

## ADR-008: review-time generative features

Azure OpenAI is called only when a reviewer explicitly requests GL recommendations or a correction-email draft. It is not part of ingestion, so an LLM outage cannot block uploads or deterministic validation. Drafts are stored for audit and are never sent automatically.

## Local versus Azure

Compose uses PostgreSQL, Azurite, local environment values, fixture extraction by default, and mounted source. Azure production will use Container Apps, Azure Database for PostgreSQL, real Storage accounts, Document Intelligence/OpenAI endpoints, managed identities/Key Vault, private endpoints, production cookie settings, and autoscaling. Storage, queue, extraction, and LLM boundaries keep business logic independent of local emulators.

