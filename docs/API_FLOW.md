# API flow

All application endpoints use `/api/v1`. FastAPI publishes the exact OpenAPI contract at `/docs` and `/openapi.json`.

## Endpoint groups

- Authentication: `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, `POST /auth/logout`.
- Intake and review: `POST /documents`, `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/file`, `PUT /documents/{id}/extraction`, `POST /documents/{id}/review`, `POST /documents/{id}/comments`, `GET /documents/{id}/audit`.
- Intelligence: `GET /documents/{id}/validation-issues`, `GET /documents/{id}/duplicates`, `POST /documents/{id}/reprocess`, and `GET|POST /documents/{id}/gl-suggestions`.
- Generated drafts: `GET|POST /documents/{id}/email-drafts`. Drafts are never sent automatically.
- Reporting: `GET /documents/dashboard` and `GET /documents/export?format=csv|json`. Export includes reviewed records only and escapes spreadsheet-formula prefixes in CSV.
- Operations workspaces: `/vendors`, `/gl-accounts`, `/reviews`, `/exceptions`, `/analytics`, `/audit-events`, `/processing-jobs`, `/team`, and `/workspace-settings`. Mutations require CSRF protection; vendor, GL, job retry, and team administration additionally require `ADMIN`.

Document listing accepts server-validated `page`, `page_size`, `status`, `search`, `date_from`, `date_to`, `document_type`, `has_duplicates`, `has_exceptions`, `sort_by`, and `sort_order` parameters. Search covers filename, checksum, invoice number, and vendor name. All filters retain the authenticated organization boundary.

## Authentication and request protection

```http
POST /api/v1/auth/login
Content-Type: application/json

{"email":"admin@voot.example","password":"ChangeMe123!"}
```

The response contains safe user details and a CSRF token; the signed session token is set as an HttpOnly, SameSite cookie. React sends the CSRF value in `X-CSRF-Token` for mutations. The API derives the organization from the authenticated user and always combines it with resource IDs in database queries.

## Upload-to-review trace

1. The React drop zone sends one to twenty files as `multipart/form-data`.
2. FastAPI reads only up to the configured size limit, detects the byte signature, hashes the content, writes the original to an organization-prefixed blob key, and inserts the document, processing job, and audit event.
3. After the transaction commits, FastAPI publishes only `document_id` and `organization_id` to Azure Storage Queue. The HTTP response reports `QUEUED`; it does not wait for OCR.
4. The worker locks the job state, reads the blob, and invokes either the explicit fixture provider or Azure Document Intelligence. Azure mode analyzes invoices first and falls back to the receipt model when invoice identity is absent.
5. Provider output is converted to the normalized extraction schema. The worker replaces current line items and findings, runs deterministic arithmetic/date/currency rules and duplicate checks, calculates review priority, records provenance, and commits `NEEDS_REVIEW`.
6. React Query refreshes the document, validation findings, duplicates, GL suggestions, and audit history. Human corrections and final decisions remain separate audited actions.

Example normalized document excerpt:

```json
{
  "status": "NEEDS_REVIEW",
  "extraction": {
    "document_type": "invoice",
    "provider": "azure_document_intelligence",
    "provider_model_id": "prebuilt-invoice",
    "vendor_name": "Example Supplier",
    "currency": "USD",
    "total": "1296.00",
    "field_confidences": {"vendor_name": "0.98"},
    "evidence": {"vendor_name": {"content": "Example Supplier", "bounding_regions": []}},
    "review_priority": 20,
    "review_reasons": []
  }
}
```

## Review-time AI calls

`POST /documents/{id}/gl-suggestions` first ranks only the organization's stored GL accounts with deterministic keywords. If Azure OpenAI is configured, the model receives that candidate allowlist and extracted evidence and may only return supplied account IDs. Invalid output falls back to the deterministic ranking.

`POST /documents/{id}/email-drafts` accepts selected validation issue UUIDs. The server reloads those issues through the organization/document scope, passes only their messages and verified invoice identifiers to the structured-output provider, validates returned issue IDs, stores the draft, and creates an audit event. Missing Azure OpenAI configuration returns `503`.

Errors use an appropriate HTTP status. Expected conflicts and provider availability failures have explicit messages; unexpected failures expose a generic `INTERNAL_ERROR` plus request ID, not stack traces or secrets.
