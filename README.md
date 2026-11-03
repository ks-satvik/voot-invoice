# VOOT

VOOT is a production-oriented accounts-payable document workflow. Stage one implements secure multi-tenant authentication, validated uploads, PostgreSQL persistence, asynchronous queue processing, deterministic demo extraction, editable review data, approvals, comments, audit history, and a responsive React interface.

> **Demo extraction notice:** only the bundled filename `voot-demo-invoice.pdf` receives deterministic fixture values. This is not an AI prediction. Every other file is preserved and sent to manual review.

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
backend/.venv/bin/ruff check backend worker tests
PYTHONPATH=backend:. backend/.venv/bin/pytest
cd frontend && pnpm test && pnpm build
docker compose config --quiet
```

See [SYSTEM_DESIGN.md](docs/SYSTEM_DESIGN.md) for the architecture, component responsibilities, data flows, and operational boundaries.

