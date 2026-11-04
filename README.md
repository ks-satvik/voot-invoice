# VOOT

VOOT is a production-oriented accounts-payable document intelligence workflow. It combines secure multi-tenant intake and review with asynchronous Azure Document Intelligence extraction, deterministic financial validation, duplicate detection, review-risk scoring, allowlisted general-ledger recommendations, correction-email drafts, exports, analytics, and an auditable React interface.

The application includes backend-powered workspaces for document control, prioritized review, exception disposition, vendors, GL accounts, analytics, audit history, processing jobs, team roles, and provider-safe workspace settings. Administrative routes and navigation are hidden from reviewers and independently enforced by FastAPI authorization.

> **Demo extraction notice:** the default `EXTRACTION_PROVIDER=fixture` only recognizes the bundled filename `voot-demo-invoice.pdf`. Its values are deterministic test fixtures, not AI predictions. Every other file is preserved for manual review.

## macOS prerequisites

- Docker Desktop
- Homebrew
- Git

Install the required package managers once:

```bash
brew install uv pnpm
```

## Isolated local setup

From `~/Desktop/Voot`:

```bash
cp .env.example .env
UV_PROJECT_ENVIRONMENT=backend/.venv uv sync --project backend --python 3.12
cd frontend && pnpm install && cd ..
```

`backend/.venv` and `frontend/node_modules` are isolated and ignored by Git. `uv.lock` and `frontend/pnpm-lock.yaml` are committed for repeatable installs.

## Start the complete application (recommended)

```bash
docker compose up --build
```

Open:

- Frontend: http://localhost:5173
- API documentation: http://localhost:8000/docs
- Health: http://localhost:8000/health
- Readiness: http://localhost:8000/ready

Development login defaults come from `.env` (`admin@voot.example` / `ChangeMe123!`). Change them locally. They are bootstrapped only when `APP_ENV=development`.

The default stack uses Azurite and fixture extraction, so no cloud credentials are needed. To exercise Azure Document Intelligence, set `EXTRACTION_PROVIDER=azure` and provide `AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT` plus `AZURE_DOCUMENT_INTELLIGENCE_KEY` in the untracked `.env`, then recreate the API and worker. Azure OpenAI is optional and is only called for review-time GL reranking and correction-email drafting when all three `AZURE_OPENAI_*` values are set. Never commit `.env`.

Stop while preserving database/blob data:

```bash
docker compose down
```

Remove local Docker volumes only when you intentionally want a clean database:

```bash
docker compose down --volumes
```

## Run services without Docker

PostgreSQL and Azurite must still be reachable, and `.env` endpoints must match the host (use `localhost` instead of Compose service names). Then use separate terminals:

```bash
cd backend
source .venv/bin/activate
alembic upgrade head
uvicorn app.main:app --reload
```

```bash
PYTHONPATH=backend:. backend/.venv/bin/python worker/main.py
```

```bash
cd frontend
pnpm dev
```

## Verification

```bash
backend/.venv/bin/ruff check $(rg --files backend/app backend/alembic worker tests -g '*.py')
PYTHONPATH=backend backend/.venv/bin/pytest -p no:cacheprovider
cd frontend && pnpm test && pnpm build
docker compose config --quiet
```

Run the versioned, deterministic evaluation pipeline with:

```bash
EXTRACTION_PROVIDER=demo_fixture PYTHONPATH=backend backend/.venv/bin/python -m app.evaluation.cli \
  --dataset evaluation/dataset.jsonl \
  --output evaluation/results/latest.json
```

Generated reports are ignored by Git. Fixture scores only validate the evaluation machinery; they are not evidence of Azure model quality. See [EXPERIMENTS.md](docs/EXPERIMENTS.md).

Engineering references: [system design](docs/SYSTEM_DESIGN.md), [database design](docs/DATABASE_DESIGN.md), [API flow](docs/API_FLOW.md), [architecture decisions](docs/ARCHITECTURE_DECISIONS.md), and [build log](docs/BUILD_LOG.md).

Security and production references: [security and operations](docs/SECURITY.md) and [Azure infrastructure](infrastructure/README.md). Azure deployment is manual, runs an infrastructure `what-if` first, and never deploys from ordinary pushes.

