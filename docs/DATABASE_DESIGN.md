# Database design

```mermaid
erDiagram
  ORGANIZATIONS ||--o{ USERS : has
  ORGANIZATIONS ||--o{ DOCUMENTS : owns
  USERS ||--o{ DOCUMENTS : uploads
  DOCUMENTS ||--o| DOCUMENT_EXTRACTIONS : produces
  DOCUMENT_EXTRACTIONS ||--o{ DOCUMENT_LINE_ITEMS : contains
  DOCUMENTS ||--o{ PROCESSING_JOBS : schedules
  DOCUMENTS ||--o{ VALIDATION_ISSUES : flags
  ORGANIZATIONS ||--o{ GL_ACCOUNTS : configures
  DOCUMENTS ||--o{ GL_SUGGESTIONS : receives
  DOCUMENTS ||--o{ REVIEW_DECISIONS : receives
  DOCUMENTS ||--o{ REVIEW_COMMENTS : discusses
  DOCUMENTS ||--o{ AUDIT_EVENTS : records
```

`organizations` is the tenant root. `users` belongs to one organization and has an `ADMIN` or `REVIEWER` role. `documents` stores immutable file metadata, the blob key, checksum, state, and uploader. `document_extractions` holds one current set of header fields; `document_line_items` holds its repeating rows. `processing_jobs` stores idempotency keys, attempts, and outcome. `validation_issues` stores financial or duplicate warnings. `gl_accounts` is an organization chart of accounts and `gl_suggestions` links proposed accounts to documents. `review_decisions`, `review_comments`, and `audit_events` preserve human workflow history.

UUIDs avoid predictable public identifiers. Foreign keys enforce ownership relationships; cascade deletion is used only inside a tenant/document aggregate. Unique constraints protect organization email/account keys, blob keys, one extraction per document, and job idempotency. Composite and single-column indexes serve common tenant/status/date, invoice number, checksum, and history queries.

Alembic migration `backend/alembic/versions/a30a0b327073_create_initial_financial_document_schema.py` creates the schema. Migrations are reviewed, committed, and applied before API startup, which gives every environment the same ordered schema history.

