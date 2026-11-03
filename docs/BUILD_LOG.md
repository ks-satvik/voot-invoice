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

- Azure Document Intelligence and Azure OpenAI integrations are implemented and covered with mocked provider tests, but genuine cloud inference was not executed because no production credentials or licensed labeled dataset were supplied.
- Stage one uses a single current extraction record rather than immutable extraction versions.
- Production malware scanning, Key Vault/managed identity, rate limiting, telemetry, and deployment manifests remain.

## Document intelligence and operations workspaces

Implemented normalized Azure invoice/receipt extraction, confidence/evidence provenance, deterministic financial validation, organization-scoped duplicate detection, review-priority scoring, allowlisted GL recommendations, correction-email drafts, reviewed-record exports, and a reproducible evaluation command. Added backend-powered workspaces for vendors, GL accounts, prioritized review, exception disposition, analytics, audit history, processing jobs, team roles, and settings. Enhanced document listing with server pagination, search, date/type/status filters, sorting, indicators, row selection, and authorized bulk export.

### Verification observed on 2026-11-03

- Ruff formatting and lint checks passed.
- Backend test suite: 23 passed, 3 third-party deprecation warnings, 0 failures.
- Frontend smoke suite: 2 passed, 0 failures, executed in the Compose frontend container because macOS had offloaded the host `node_modules` directory.
- TypeScript and Vite production build passed; 2,324 modules transformed. Vite reported a non-failing large-bundle warning.
- PostgreSQL migration `c42e8a19d311` applied successfully and reports as Alembic head.
- PostgreSQL, Azurite, API, worker, and frontend containers remained running; PostgreSQL, Azurite, and API reported healthy.

### Current limitations

- Document detail displays extracted line items and machine/human field provenance through the API, but coordinate-driven preview highlighting requires provider polygons and a dedicated PDF overlay renderer.
- Analytics exports reuse reviewed-record CSV export; a dedicated multi-report export format remains future work.
- Invitations and outbound email delivery are intentionally absent. Correction emails remain stored drafts.
- Immutable extraction versions, malware scanning, distributed tracing, production Azure deployment resources, and live-provider benchmarks remain outstanding.

