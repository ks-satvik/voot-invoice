# API flow

All application endpoints use `/api/v1`. Auth uses `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, and `POST /auth/logout`. Documents use `POST /documents`, `GET /documents`, `GET /documents/dashboard`, `GET /documents/{id}`, `GET /documents/{id}/file`, `PUT /documents/{id}/extraction`, `POST /documents/{id}/review`, `POST /documents/{id}/comments`, and `GET /documents/{id}/audit`.

Login example:

```http
POST /api/v1/auth/login
Content-Type: application/json

{"email":"admin@voot.example","password":"ChangeMe123!"}
```

The response contains safe user details and a CSRF token; the session token is set as an HttpOnly cookie. React sends the CSRF token in `X-CSRF-Token` for mutations.

An upload begins in the React drop zone. The browser sends `multipart/form-data`. FastAPI reads only up to the configured size limit, detects the byte signature, creates a tenant-prefixed blob key, writes the bytes, inserts `documents`, `processing_jobs`, and `audit_events` in a transaction, then publishes `{document_id, organization_id}`. The worker reads the blob and commits extraction results. React Query refetches the database-backed record.

Errors use an HTTP status appropriate to the failure. Validation failures expose FastAPI's structured details; unexpected failures expose a generic `INTERNAL_ERROR` plus the request ID, not secrets or stack traces.

