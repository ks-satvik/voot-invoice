# Build log

## Stage one

Implemented the monorepo foundation, normalized SQLAlchemy model, Alembic migration, cookie/CSRF authentication, tenant-scoped document APIs, validated Blob upload, Azure Queue abstraction, idempotent bounded-retry worker, explicit fixture/manual extraction modes, React operations interface, Compose topology, CI workflow, and automated tests.

### Commits

- `e446eb3` — repository and isolated package-manager foundation
- `3344a0a` — database, authentication, document, queue, worker, and fixture extraction foundation
- `4c45dd2` — backend integration and workflow tests
- `0252698` — responsive financial operations frontend
- `ccdf06e` — Docker Compose and GitHub Actions CI

### Verification observed on 2026-11-03

- `ruff check backend worker tests`: passed.
- `pytest`: 7 passed; 3 third-party deprecation warnings, 0 failures.
- `pnpm test`: 1 smoke test passed.
- `pnpm build`: TypeScript and Vite production build passed (1,733 transformed modules).
- `docker compose config --quiet`: passed.
- All five services started; PostgreSQL, Azurite, and API reported healthy, and the worker remained running.
- Live health and readiness calls returned HTTP 200.
- Live login → PDF upload → Blob write → Queue → worker → fixture extraction → PostgreSQL read completed. The resulting document was `NEEDS_REVIEW`, provider `demo_fixture`, total `1296.00`.

Runtime verification exposed and fixed Azurite API-version compatibility, duplicate-safe queue/container creation, a reserved demo email domain, and PostgreSQL parent/child flush ordering. No coverage percentage was measured.

## Known limitations / next work

- Azure Document Intelligence and Azure OpenAI are interfaces only; no production credentials are used.
- GL suggestion, duplicate detection, exports, analytics charts, and vendor-email drafting remain stage two.
- Stage one uses a single current extraction record rather than immutable extraction versions.
- Production malware scanning, Key Vault/managed identity, rate limiting, telemetry, and deployment manifests remain.

