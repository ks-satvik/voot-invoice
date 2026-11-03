# VOOT system design

## Architecture in simple English

The browser never talks directly to the database or file storage. React calls FastAPI. FastAPI authenticates the user, applies organization boundaries, stores document metadata in PostgreSQL, stores original bytes in Blob Storage, and sends a small job message to a queue. A separate worker receives that message and performs extraction. This keeps uploads fast and prevents slow OCR work from consuming API capacity.

```mermaid
flowchart LR
  U[Finance reviewer] --> R[React + TypeScript]
  R -->|HTTPS + HttpOnly session| A[FastAPI API]
  A -->|metadata and audit| P[(PostgreSQL)]
  A -->|original bytes| B[(Azure Blob / Azurite)]
  A -->|document ID only| Q[Azure Queue / Azurite]
  Q --> W[Python worker]
  W --> X[Fixture provider now / Azure DI next]
  W --> B
  W --> P
  P --> A --> R
```

React provides a typed, responsive review experience. FastAPI is used because Python has a strong validation and AI ecosystem and gives automatic OpenAPI documentation. PostgreSQL provides transactions, constraints, relationships, and reliable concurrent access. Blob Storage is cheaper and better suited to large immutable files than database rows. A durable queue absorbs bursts and allows bounded retries when an external service is unavailable.

## Data flow

An upload request is synchronous only through validation, blob persistence, metadata persistence, and queue publication. The API returns `QUEUED`; it never waits for OCR. The worker changes the record to `PROCESSING`, invokes the configured extraction provider, persists validated results, and changes the record to `NEEDS_REVIEW`. A reviewer edits fields, comments, and approves or rejects. Each material action creates an append-only audit event.

Synchronous work finishes before the HTTP response. Asynchronous work happens after that response and can retry independently. This separation lets more API containers serve users while worker containers scale according to queue depth.

## Scaling, security, and reliability

- API and worker containers are stateless and can be horizontally replicated.
- Every domain row carries `organization_id`; queries combine resource ID and organization ID.
- Passwords use Argon2. The signed session is in an HttpOnly cookie, while mutating requests require a matching CSRF cookie/header token.
- Actual file signatures are checked instead of trusting extensions or browser MIME types.
- Queue jobs have unique idempotency keys and bounded attempts. Completed jobs are safe to redeliver.
- Blob keys include organization and document UUIDs; file responses require authorization and disable shared caching.
- Structured JSON logging excludes file contents, credentials, and tokens.
- Health is liveness; readiness verifies the database connection.

The next production stage will add Azure-managed identity, Key Vault, private networking, Azure Document Intelligence, Azure OpenAI, malware scanning, metrics/traces, and signed export workflows.

