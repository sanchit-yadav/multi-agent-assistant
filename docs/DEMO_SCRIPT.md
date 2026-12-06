# Live Demo Recording Script & Shot List

This guide helps you record crisp, lightweight (`< 2.5 MB` per clip) walkthroughs of the **live Next.js production deployment** (`https://multi-agent-assistant-omega.vercel.app`) to replace the legacy `56+ MiB` Streamlit GIFs (`Demo/demo-streaming.gif`, `Demo/demo-collaborate.gif`, `Demo/demo-dashboard.gif`).

---

## Pre-Recording Setup

1. Open `https://multi-agent-assistant-omega.vercel.app` in an incognito browser window (`1280x720` viewport for sharp text).
2. Close personal bookmarks/extensions and ensure zero personal emails, API keys, or real inbox contents are visible (`DEMO_MODE=true` keeps guest sessions isolated and safe).
3. Record clean `10–20s` clips at `30 fps` using OBS Studio, Windows Game Bar (`Win+Alt+R`), or ShareX, then compress each clip using:
   ```bash
   uv run python -m scripts.compress_demo raw-clip.mp4 -o Demo/01-streaming.mp4 --format mp4 --max-mb 2.5
   ```
   *(Or `--format gif` for Markdown inline previews, keeping every output `< 2.5 MB`.)*

---

## 7-Shot Checklist (~90 Seconds Total)

| Clip | Flow to Show | Exact Prompt / Action | Key Frame to Capture |
|---|---|---|---|
| **1. Auth & Guest Entry** | Landing page + 1-click Demo vs Sign-Up | Click **Try Guest Demo** (or sign in via Supabase Email/Password) | Instant transition into `/app` with scoped guest session badge |
| **2. Live SSE Streaming** | Auto-route + Research citations | Send: `Compare FastAPI vs Flask async streaming with sources` | Routing badge (`research`), token-by-token streaming, clickable verified source URLs |
| **3. Multi-Agent Collaborate** | Two-agent handoff (`Collaborate` mode) | Toggle **Collaborate**, send: `Research best season to visit Kyoto and schedule a planning reminder` | Step-1 (`research`) output handed off in `<untrusted_prior_agent_output>` to Step-2 (`calendar`) |
| **4. Approval Gate (`[DEMO]`)** | Safe write preview before execution | From Step 3 or Email mode: `Email team@example.com about Friday standup` | Pending approval card showing `To`, `Subject`, `Body`, and clicking **Approve** / **Reject** |
| **5. Failover & Resilience** | Provider indicator & health status | Show response badge + `GET /health/ready` status indicator | Active provider badge (`groq` / `gemini` fallback indicator) and live cost ticker |
| **6. Cost & Audit Dashboard** | Token spend + Action/Error logs | Open `/dashboard` -> inspect KPIs, per-agent cost bar, and logs | Aggregated tokens, USD cost estimate, `Pending` / `Approved` audit rows (PII-redacted) |
| **7. Memory & Account Deletion** | Right-to-delete across DB + Redis + Qdrant | Delete session (`DELETE /memory/{session_id}`) or account (`DELETE /account`) | Explicit deletion confirmation & return to login screen |

---

## Legacy GIF Replacement Policy

Existing files in `Demo/` are oversized pre-Phase-1 Streamlit recordings (~`56 MiB` total: `demo-streaming.gif` `29.2 MiB`, `demo-collaborate.gif` `15.7 MiB`, `demo-dashboard.gif` `11.0 MiB`).

- **Keep** them until your new compressed Next.js clips (`< 2.5 MB` each) are generated and committed.
- **Remove** the legacy `.gif` files in the same commit that adds the new compressed clips, then update the media links in [README.md](../README.md).
