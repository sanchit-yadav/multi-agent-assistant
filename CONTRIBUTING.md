# Contributing Guide

Thanks for your interest in contributing to **Multi-Agent Personal Assistant**!

---

## Development Setup

### Prerequisites
- Python **3.13+** with [`uv`](https://docs.astral.sh/uv/)
- Node.js **24+** with `npm`
- Optional: Docker Desktop (for full-stack PostgreSQL 16 + Redis 7 + Qdrant via `docker compose`)

### Backend Setup

```bash
uv sync --frozen
cp .env.example .env
# Fill GROQ_API_KEY, GEMINI_API_KEY, and TAVILY_API_KEY in .env (keep DEMO_MODE="true")
uv run alembic upgrade head
uv run uvicorn api.main:app --host 127.0.0.1 --port 8000 --reload
```

### Frontend Setup (`frontend/`)

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

Open `http://localhost:3000`.

---

## Coding Standards & Rule-0 Configuration Policy

1. **Rule-0 Zero-Hardcoding (`core/config.py`)**
   - Never hardcode URLs, timeouts, token limits, retry thresholds, pricing constants, or security rules inside application code (`api/`, `agents/`, `auth/`, `core/`, `db/`, `tools/`, `frontend/src/`).
   - Add new backend config fields to `Settings` in `core/config.py` with `_meta(...)` metadata, update `.env.example`, and regenerate docs via:
     ```bash
     uv run python -m scripts.generate_config_docs
     ```
2. **Typed Schemas & Validation**
   - Validate all new API and tool parameters with Pydantic v2 (`core/pydantic_schemas.py` on backend) and Zod (`frontend/src/`).
3. **Never Commit Secrets**
   - `.env`, `.env.local`, `auth/token.json`, and `auth/credentials.json` are git-ignored. Use dummy placeholders in tests and CI.
4. **Database Schema Changes**
   - Add reversible Alembic revisions under `alembic/versions/` and test `uv run alembic upgrade head` + `uv run alembic check`.

---

## Pre-PR Verification Checklist

Run these checks locally before opening a Pull Request:

### Backend
```bash
uv run ruff check .
uv run python -m scripts.check_hardcoding
uv run python -m scripts.generate_config_docs --check
uv run pytest --cov=core --cov=agents --cov=tools --cov=db --cov=api --cov-report=term-missing --cov-fail-under=80
```

### Frontend
```bash
cd frontend
npm run lint
npm run typecheck
npm run check:hardcoding
npm test
npm run build
npm run check:secrets
```

### Commit & Branch Guidelines
- Branch from `main` using `feat/<topic>`, `fix/<topic>`, or `docs/<topic>`.
- Keep commits scoped cleanly and include tests covering new behavior or bug fixes.
- Do not modify evaluation thresholds to make failing checks pass without explanation.
