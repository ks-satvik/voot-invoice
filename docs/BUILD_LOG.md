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

## Security and reliability hardening

Implemented revocable opaque database sessions, production cookie/configuration guards, constant-time CSRF comparison, endpoint abuse limits, transactional upload cleanup, safe download names and headers, optimistic document concurrency control, durable retry scheduling, queue visibility renewal, stale-worker recovery, structured/redacted request and job logs, Prometheus-format process metrics, and a new Alembic migration. Added Azure Bicep for Container Apps, PostgreSQL, Storage, Key Vault, managed identity, Log Analytics, Document Intelligence, and Azure OpenAI, plus manual OIDC deployment and hardened CI workflows.

### Verification observed on 2026-11-03

- Backend: 26 tests passed with 3 third-party deprecation warnings and no failures.
- Ruff checks passed for changed backend, worker, migration, and test files.
- Frontend: ESLint passed, 1 Vitest smoke test passed, and the TypeScript/Vite production build passed with 2,323 modules transformed. Vite reported a non-failing large-chunk warning.
- Compose configuration validated. PostgreSQL, Azurite, API, worker, and frontend were running; API, PostgreSQL, and Azurite reported healthy.
- Migration `e84a1f029b77` applied to PostgreSQL and reported as Alembic head.
- Live `/ready` returned HTTP 200 and `/metrics` returned request counters and duration aggregates.
- Azure CLI was unavailable locally, so Bicep syntax/build validation was not executed. No Azure resources were deployed.

### Remaining security work

- Add malware scanning/quarantine before files become reviewable.
- Move production services to private networking and replace the Azure-services PostgreSQL firewall exception.
- Enforce distributed rate limits at ingress and export metrics to a managed collector.
- Add full browser-based critical-workflow coverage; current frontend automation is a component smoke test.

