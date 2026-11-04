# Security and operations

## Authentication

Passwords are hashed with Argon2 and never returned or logged. Successful registration/login creates a random opaque session token; only its SHA-256 digest is stored in `auth_sessions`. The browser receives the token in an HttpOnly cookie. Logout revokes the database session, so replaying the old cookie fails. Production startup rejects a default/short application secret or a non-secure session cookie.

State-changing routes require a matching CSRF token supplied in the `X-CSRF-Token` header. SameSite cookies reduce cross-site delivery, while CSRF validation protects requests that still carry cookies. Authentication, CSRF, role authorization, and organization filtering are enforced by FastAPI—not trusted to the UI.

Login, join-request, and upload routes have process-local abuse limits with `429` and `Retry-After` responses. A production ingress or API gateway must also enforce distributed limits because Container Apps can run multiple replicas.

## Tenant and document protection

Database access to documents, reviews, comments, audit events, teams, and operations records includes the authenticated organization ID. Blob keys begin with the organization UUID. Uploads enforce a byte limit and inspect file signatures rather than trusting extensions or browser MIME values. Blob containers are non-public; previews/downloads pass through an authorized API response with private caching and restrictive browser headers.

Azure production secrets are referenced from Key Vault through a managed identity. Do not place real credentials in `.env`, workflow variables, logs, or committed parameter files.

## Reliability and observability

Queue messages point to durable processing-job records with a unique idempotency key. The worker uses row locks, leases, bounded retries, exponential backoff, visibility renewal, and a stale-processing recovery window. Permanent exhaustion moves the document to `FAILED`; successful duplicate delivery is acknowledged without repeating extraction.

Every API response carries `X-Request-ID`. JSON logs include safe identifiers, operation stage, result, duration, and provider while the formatter redacts common credential patterns. `/health` is a liveness check, `/ready` checks database and provider configuration, and `/metrics` exposes process-local Prometheus counters and duration aggregates. Production should scrape all replicas and centralize logs in Log Analytics.

## Incident checklist

1. Restrict or disable ingress if data exposure is suspected.
2. Rotate affected Key Vault secrets and restart Container App revisions.
3. Revoke active rows in `auth_sessions` if session compromise is possible.
4. Preserve application, audit, PostgreSQL, and Storage logs before remediation.
5. Inspect failed/stale `processing_jobs`; requeue only after confirming idempotency and fixing the cause.
6. Restore PostgreSQL/Blob data into an isolated environment and validate before production recovery.

Known production gaps are private networking, malware scanning, distributed rate limiting, and a managed metrics backend. They are not represented as completed controls.
