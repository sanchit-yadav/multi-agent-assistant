# Live Demo Recording Script & Shot List

This guide documents how walkthroughs of the **live Next.js deployment** (`https://multi-agent-assistant-omega.vercel.app`) are captured and compressed cleanly (`< 2.5 MB` per clip) for [README.md](../README.md).

---

## Pre-Recording Setup

1. Open `https://multi-agent-assistant-omega.vercel.app` in an incognito browser window (`1280x720` viewport for sharp text).
2. Close personal bookmarks/extensions and ensure zero personal emails, API keys, or real inbox contents are visible (`DEMO_MODE=true` keeps guest sessions isolated and safe).
3. Record clean `10–20s` clips using OBS Studio, Windows Game Bar (`Win+Alt+R`), or ShareX, then compress each clip below `2.5 MB` using `ffmpeg`:
   ```bash
   uv run python -m scripts.compress_demo raw-clip.gif -o Demo/01-landing-and-search.gif --format gif --width 800 --fps 8 --max-mb 2.5
   ```
   *(Or `--format mp4` if hosting video externally.)*

---

## Walkthrough Flows Covered

| Clip / Step | Flow to Show | Exact Prompt / Action | Key Frame to Capture |
|---|---|---|---|
| **1. Auth & Guest Entry** | Landing page + 1-click Demo vs Sign-Up | Click **Try Interactive Demo** (or sign in via Supabase Email/Password) | Transition into `/app` with scoped guest session |
| **2. Live SSE Streaming** | Auto-route + Research citations | Send: `Compare FastAPI vs Flask async streaming with sources` | Routing badge (`research`), token-by-token streaming, clickable verified source URLs |
| **3. Multi-Agent Collaborate** | Two-agent handoff (`Collaborate` mode) | Select `collaborate`, send: `Research best season to visit Kyoto and schedule a planning reminder` | Step-1 (`research`) output handed off in `<untrusted_prior_agent_output>` to Step-2 (`calendar`) |
| **4. Approval Gate (`[DEMO]`)** | Safe write preview before execution | Send: `Email team@example.com about Friday standup` | Pending approval card (`SIMULATED [DEMO]`) showing preview and **Approve** / **Cancel** |
| **5. Telemetry, Quotas & Logs** | Operations Console inside `/app` | Open **Quotas** / **Logs** tabs in the Operations Console drawer | Aggregated tokens, USD cost estimate, daily spend caps, and PII-redacted audit rows |
| **6. Memory & Account Deletion** | Right-to-delete across DB + Redis + Qdrant | Open **Account** tab -> export JSON or confirm account deletion | Explicit deletion confirmation & return to `/login` |

---

## Current Repository Clips

- [Demo/01-landing-and-search.gif](../Demo/01-landing-and-search.gif) (`2.01 MiB`, `800x383`)
- [Demo/02-signup-and-email.gif](../Demo/02-signup-and-email.gif) (`0.86 MiB`, `800x384`)
