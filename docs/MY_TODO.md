# Manual Steps Checklist (`MY_TODO.md`)

Owner-only actions requiring your credentials, accounts, API spend approval, or screen recordings. Completed infrastructure items are checked off cleanly.

---

## Completed Setup & Deployment (Phases 1–7)
- [x] Configure local `.env` with strong `APP_SECRET_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, and `TAVILY_API_KEY`.
- [x] Set up **Supabase** (PostgreSQL + Auth Email/Password + Site URL / Redirect URLs including `/auth/callback` and `/auth/reset`).
- [x] Provision managed **Upstash Redis (TLS)** and **Qdrant Cloud** free cluster.
- [x] Deploy **FastAPI Docker API** to **Render** (`https://multi-agent-assistant-api.onrender.com`) and **Next.js 16** app to **Vercel** (`https://multi-agent-assistant-omega.vercel.app`) and verify `/health/ready`, guest demo auth, SSE streaming, and account deletion.

---

## Remaining Manual Actions (Phase 8 & Maintenance)

### 1. Run Expanded 110-Query Live Eval Benchmark (Opt-In API Spend Approval)
Run live LLM evaluations against your Groq/Gemini/Tavily keys only when you choose to spend API tokens:
```bash
RUN_LIVE_EVALS=1 uv run pytest tests/test_evals.py -v -s
```
*(Or trigger **Actions -> CI Suite -> Run workflow** with `run_live_evals=true` once repository API secrets are configured in GitHub.)*

### 2. Record Fresh Compressed Live Demo Clips (`< 2.5 MB` each)
Legacy recordings in `Demo/` (`demo-streaming.gif` 29.2 MiB, `demo-collaborate.gif` 15.7 MiB, `demo-dashboard.gif` 11.0 MiB) predate the Next.js UI.
- [ ] Follow [DEMO_SCRIPT.md](./DEMO_SCRIPT.md) to capture short clips of `https://multi-agent-assistant-omega.vercel.app`.
- [ ] Compress each recording below `2.5 MB`:
  ```bash
  uv run python -m scripts.compress_demo raw-clip.mp4 -o Demo/01-streaming.mp4 --format mp4 --max-mb 2.5
  ```
- [ ] Commit the new clips, remove the old `56 MiB` `.gif` files in the same commit, and link the new clips in [README.md](../README.md).

### 3. Security Hygiene & Repo Cleanup
- [ ] Confirm GitHub `production` Environment Protection & deployment secrets (`RENDER_DEPLOY_HOOK_URL`, `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`) if using automated `workflow_dispatch` deploys.
- [ ] Rotate any old secret that ever appeared in historical local terminal logs or pre-hardening builds.
- [ ] Prune merged local/remote feature branches (`git branch -d ...`) once `feat/phase8-evals-docs-resume` is reviewed and merged to `main`.
