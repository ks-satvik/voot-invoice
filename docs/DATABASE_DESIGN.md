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
  DOCUMENTS ||--o{ DUPLICATE_MATCHES : identifies
  ORGANIZATIONS ||--o{ GL_ACCOUNTS : configures
  ORGANIZATIONS ||--o{ VENDORS : maintains
  VENDORS ||--o{ DOCUMENTS : supplies
  DOCUMENTS ||--o{ GL_SUGGESTIONS : receives
  DOCUMENTS ||--o{ CORRECTION_EMAIL_DRAFTS : drafts
  DOCUMENTS ||--o{ REVIEW_DECISIONS : receives
  DOCUMENTS ||--o{ REVIEW_COMMENTS : discusses
  DOCUMENTS ||--o{ AUDIT_EVENTS : records
```

`organizations` is the tenant root. `users` belongs to one organization and has an `ADMIN` or `REVIEWER` role. `documents` stores immutable file metadata, the blob key, checksum, state, and uploader. `document_extractions` holds the current normalized header fields, provider/model provenance, confidence/evidence maps, and review priority; `document_line_items` holds repeating rows with their own evidence. `processing_jobs` stores idempotency keys, attempts, and outcome. `validation_issues` stores deterministic rule findings, expected/actual values, evidence, and whether human review is required. `duplicate_matches` records exact-file or normalized business-identity matches and their explanation. `gl_accounts` is an organization chart of accounts and `gl_suggestions` stores allowlisted ranked recommendations with provider metadata. `correction_email_drafts` preserves generated subject/body text and referenced issue IDs. `review_decisions`, `review_comments`, and `audit_events` preserve human workflow history.

UUIDs avoid predictable public identifiers. Foreign keys enforce ownership relationships; cascade deletion is used only inside a tenant/document aggregate. Unique constraints protect organization email/account keys, blob keys, one extraction per document, job idempotency, and duplicate match identity. Composite and single-column indexes serve common tenant/status/date, normalized invoice identity, checksum, findings, and history queries. Every operational table that can be queried directly carries `organization_id` so authorization does not depend on an indirect join.

Alembic migration `a30a0b327073_create_initial_financial_document_schema.py` creates the base schema. Migration `b91d5d2f7a10_add_document_intelligence_findings.py` adds normalized intelligence metadata, duplicate matches, richer validation and GL provenance, and correction-email drafts. Migrations are reviewed, committed, and applied before API startup, which gives every environment the same ordered schema history.

Migration `c42e8a19d311_add_operations_workspaces.py` adds normalized vendors and document links, active GL-account state, exception and duplicate dispositions, processing timestamps, human-correction provenance, and organization preferences. Vendor matching uses a conservative normalized-name uniqueness rule inside each organization; documents are linked explicitly rather than automatically merging similar suppliers.

