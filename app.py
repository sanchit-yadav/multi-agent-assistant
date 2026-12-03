import json

import httpx
import pandas as pd
import streamlit as st

from core.config import settings

API_URL = settings.app.api_url
HTTP_TIMEOUT = settings.app.ui_http_timeout_seconds
STREAM_TIMEOUT = settings.app.ui_stream_timeout_seconds


def _auth_headers() -> dict[str, str]:
    tok = st.session_state.get("auth_token", "")
    return {"Authorization": f"Bearer {tok}"} if tok else {}


def api_post(endpoint: str, payload: dict | None = None) -> dict:
    try:
        r = httpx.post(f"{API_URL}{endpoint}", json=payload or {}, headers=_auth_headers(), timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as e:
        try:
            detail = e.response.json().get("detail", str(e))
        except Exception:
            detail = str(e)
        return {"error": detail}
    except Exception as e:
        return {"error": str(e)}


def api_get(endpoint: str, params: dict | None = None, auth: bool = True) -> list | dict:
    try:
        headers = _auth_headers() if auth else {}
        r = httpx.get(f"{API_URL}{endpoint}", params=params or {}, headers=headers, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as e:
        try:
            detail = e.response.json().get("detail", str(e))
        except Exception:
            detail = str(e)
        return {"error": detail}
    except Exception as e:
        return {"error": str(e)}


def api_delete(endpoint: str) -> dict:
    try:
        r = httpx.delete(f"{API_URL}{endpoint}", headers=_auth_headers(), timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        return {"error": str(e)}


@st.cache_data(ttl=settings.app.meta_cache_ttl_seconds)
def fetch_meta() -> dict:
    res = api_get("/meta", auth=False)
    if isinstance(res, dict) and not res.get("error"):
        return res
    cfg = settings.app
    return {
        "app_name": cfg.name,
        "app_tagline": cfg.tagline,
        "agents": cfg.agents,
        "timezones": cfg.timezones,
        "default_timezone": cfg.default_timezone,
        "limits": {
            "ui_max_messages": cfg.ui_max_messages,
        },
        "features": {
            "demo_mode": settings.demo_mode,
            "guest_demo_enabled": bool(settings.demo_mode and settings.allow_public_demo),
        },
        "offline": True,
    }


META = fetch_meta()
AGENT_META = {
    a["key"]: {"icon": a.get("icon", ""), "label": a.get("label", a["key"]), "description": a.get("description", "")}
    for a in META.get("agents", [])
}
MAX_MESSAGES = META.get("limits", {}).get("ui_max_messages", settings.app.ui_max_messages)

st.set_page_config(
    page_title=META.get("app_name", settings.app.name),
    page_icon="🤖",
    layout="wide",
)

st.markdown("""
<style>
.metric-card {
    background: var(--surface-1);
    border: 0.5px solid var(--border);
    border-radius: 10px;
    padding: 16px;
    text-align: center;
}
.metric-value { font-size: 28px; font-weight: 500; color: var(--text-primary); }
.metric-label { font-size: 12px; color: var(--text-secondary); text-transform: uppercase; letter-spacing: 0.05em; }
.step-card {
    border-left: 3px solid var(--border-accent);
    background: var(--bg-accent);
    padding: 10px 14px;
    border-radius: 6px;
    margin: 6px 0;
}
</style>
""", unsafe_allow_html=True)


def render_streaming_chat(payload: dict, mode: str, placeholder, status_placeholder=None) -> str | None:
    step1_name = ""
    step2_name = ""
    step1_text = ""
    step2_text = ""
    collaborated = False
    active_step = 1
    done_meta = {}

    try:
        with httpx.stream(
            "POST", f"{API_URL}/chat/stream", json=payload, headers=_auth_headers(), timeout=STREAM_TIMEOUT
        ) as r:
            if r.status_code != 200:
                raw = r.read().decode("utf-8", errors="ignore")
                try:
                    detail = json.loads(raw).get("detail", raw)
                except Exception:
                    detail = raw or f"HTTP {r.status_code}"
                placeholder.error(f"❌ {detail}")
                return None

            for line in r.iter_lines():
                if not line or not line.startswith("data: "):
                    continue
                ev = json.loads(line[6:])
                ev_type = ev.get("type")

                if ev_type == "status":
                    if status_placeholder is not None:
                        status_placeholder.caption(f"ℹ️ {ev.get('message', '')}")

                elif ev_type == "reset":
                    if ev.get("step", active_step) == 1:
                        step1_text = ""
                    else:
                        step2_text = ""
                    placeholder.markdown("▋")

                elif ev_type == "route":
                    step1_name = ev.get("agent_name", "")
                    step2_name = ev.get("next_agent_name") or ""
                    collaborated = bool(ev.get("collaborate"))
                    icon = AGENT_META.get(ev.get("agent", mode), {}).get("icon", "🤖")
                    if collaborated:
                        placeholder.markdown(f"*🤝 Collaborating: {step1_name} → {step2_name} · streaming...*\n\n▋")
                    else:
                        placeholder.markdown(f"*{icon} {step1_name} · streaming...*\n\n▋")

                elif ev_type == "step_start":
                    active_step = ev.get("step", 1)
                    if active_step == 1:
                        step1_name = ev.get("agent_name", step1_name)
                    else:
                        step2_name = ev.get("agent_name", step2_name)

                elif ev_type == "token":
                    token = ev.get("token", "")
                    step = ev.get("step", active_step)
                    if step == 1:
                        step1_text += token
                    else:
                        step2_text += token

                    if collaborated:
                        live = f"**Step 1 — {step1_name}**\n\n{step1_text}"
                        if step == 2 or step2_text:
                            live += f"\n\n---\n\n**Step 2 — {step2_name}**\n\n{step2_text}"
                        placeholder.markdown(live + " ▋")
                    else:
                        icon = AGENT_META.get(mode, {}).get("icon", "🤖")
                        placeholder.markdown(f"*{icon} {step1_name} · streaming...*\n\n{step1_text} ▋")

                elif ev_type == "done":
                    done_meta = ev

                elif ev_type == "error":
                    placeholder.error(f"❌ {ev.get('detail', 'Streaming error')}")
                    return None

        provider = done_meta.get("provider", settings.groq_model)
        latency_ms = done_meta.get("latency_ms", 0)
        if done_meta.get("collaborated") or collaborated:
            final_md = (
                f"*{provider} · {latency_ms}ms*\n\n"
                f"**Step 1 — {done_meta.get('step1_agent') or step1_name}**\n\n"
                f"{step1_text}\n\n"
                f"---\n\n"
                f"**Step 2 — {done_meta.get('step2_agent') or step2_name}**\n\n"
                f"{step2_text}"
            )
        else:
            icon = AGENT_META.get(mode, {}).get("icon", "🤖")
            agent_label = done_meta.get("agent_name") or step1_name
            final_md = f"*{icon} {agent_label} · {provider} · {latency_ms}ms*\n\n{step1_text}"

        placeholder.markdown(final_md)
        return final_md

    except Exception as e:
        placeholder.error(f"❌ {str(e)}")
        return None


def _render_sign_in_sidebar():
    st.markdown("### 🔐 Sign In")
    user_info = st.session_state.get("auth_user")
    if user_info:
        role = "Demo Guest" if user_info.get("is_demo") else ("Owner" if user_info.get("is_owner") else "User")
        st.success(f"Signed in as `{user_info['user_id']}` ({role})")
        if st.button("Sign out", use_container_width=True):
            st.session_state.pop("auth_token", None)
            st.session_state.pop("auth_user", None)
            for key in list(st.session_state.keys()):
                if key.startswith("messages_"):
                    st.session_state.pop(key, None)
            st.rerun()
        return

    token_input = st.text_input("Access Token", type="password", placeholder="Enter your personal access token")
    if st.button("Sign in with token", use_container_width=True):
        if not token_input.strip():
            st.error("Please enter an access token.")
        else:
            st.session_state["auth_token"] = token_input.strip()
            me = api_get("/auth/me", auth=True)
            if isinstance(me, dict) and "user_id" in me:
                st.session_state["auth_user"] = me
                st.rerun()
            else:
                st.session_state.pop("auth_token", None)
                st.error(me.get("error", "Invalid access token."))

    if META.get("features", {}).get("guest_demo_enabled", False):
        if st.button("Continue as Demo Guest", use_container_width=True):
            demo = api_post("/auth/demo")
            if isinstance(demo, dict) and "token" in demo:
                st.session_state["auth_token"] = demo["token"]
                st.session_state["auth_user"] = {
                    "user_id": demo["user_id"],
                    "is_owner": False,
                    "is_demo": True,
                }
                st.rerun()
            else:
                st.error(demo.get("error", "Public demo unavailable."))


def _render_pending_approvals():
    if not st.session_state.get("auth_token"):
        return
    pending = api_get("/approvals", {"status": "pending", "limit": settings.rate_limit.ui_approvals_limit})
    if not isinstance(pending, list) or not pending:
        return

    st.markdown("### ⏳ Pending Approvals")
    for item in pending:
        with st.container(border=True):
            st.markdown(f"**{item['agent'].title()} — {item['action_type']}** (`{item['id'][:8]}`)")
            st.text(item["preview"])
            st.caption(f"Expires: {item.get('expires_at', '')[:19].replace('T', ' ')} UTC")
            c_app, c_can = st.columns(2)
            with c_app:
                if st.button("✅ Approve", key=f"approve_{item['id']}", use_container_width=True):
                    res = api_post(f"/approvals/{item['id']}/approve")
                    if "error" in res:
                        st.error(res["error"])
                    else:
                        st.success(res.get("result_text") or "Approved and executed.")
                    st.rerun()
            with c_can:
                if st.button("❌ Cancel", key=f"cancel_{item['id']}", use_container_width=True):
                    res = api_post(f"/approvals/{item['id']}/cancel")
                    if "error" in res:
                        st.error(res["error"])
                    else:
                        st.info("Action cancelled.")
                    st.rerun()


tab_chat, tab_logs = st.tabs(["💬  Chat", "📊  Logs Dashboard"])

with tab_chat:
    col_side, col_main = st.columns([1, 3])

    with col_side:
        _render_sign_in_sidebar()
        st.markdown("---")
        st.markdown("### 🤖 Agents")
        agent_keys = list(AGENT_META.keys())
        mode = st.radio(
            "Agent",
            agent_keys,
            format_func=lambda x: f"{AGENT_META[x]['icon']}  {AGENT_META[x]['label']}",
            label_visibility="collapsed",
        )
        st.markdown("---")

        if "session_id" not in st.session_state:
            import uuid
            st.session_state.session_id = str(uuid.uuid4())[:8]

        st.caption(f"Session: `{st.session_state.session_id}`")
        st.caption(f"Messages: `{len(st.session_state.get(f'messages_{mode}', []))}/{MAX_MESSAGES}`")

        tz_options = META.get("timezones") or [settings.default_timezone]
        default_tz = META.get("default_timezone", settings.default_timezone)
        default_idx = tz_options.index(default_tz) if default_tz in tz_options else 0
        user_timezone = st.selectbox("Timezone", tz_options, index=default_idx)

        if st.button("🗑️ Clear memory", use_container_width=True, disabled=not bool(st.session_state.get("auth_token"))):
            res = api_delete(f"/memory/{st.session_state.session_id}")
            if isinstance(res, dict) and res.get("partial_failure"):
                st.warning(f"Partial clear failure: {res.get('errors')}")
            for key in list(st.session_state.keys()):
                if key.startswith("messages_"):
                    st.session_state[key] = []
            st.rerun()

        st.markdown("---")
        st.caption("FastAPI backend: healthy ✅" if not api_get("/health", auth=False).get("error") else "FastAPI: unreachable ❌")

    with col_main:
        meta = AGENT_META.get(mode, {"icon": "🤖", "label": mode.title(), "description": ""})
        st.markdown(f"## {meta['icon']} {meta['label']} Mode")
        if meta.get("description"):
            st.caption(meta["description"])
        st.markdown("---")

        if not st.session_state.get("auth_token"):
            st.info("Please sign in with an access token or continue as a Demo Guest in the sidebar to start chatting.")
        else:
            session_key = f"messages_{mode}"
            if session_key not in st.session_state:
                st.session_state[session_key] = []

            for msg in st.session_state[session_key]:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

            _render_pending_approvals()

            if prompt := st.chat_input("Type your message..."):
                st.session_state[session_key].append({"role": "user", "content": prompt})
                st.session_state["_pending"] = prompt
                st.rerun()

            if st.session_state.get("_pending"):
                prompt = st.session_state.pop("_pending")

                with st.chat_message("assistant"):
                    status_box = st.empty()
                    placeholder = st.empty()
                    placeholder.markdown("▋")

                    final_content = render_streaming_chat(
                        {
                            "message":    prompt,
                            "agent_mode": mode,
                            "session_id": st.session_state.session_id,
                            "timezone":   user_timezone,
                        },
                        mode,
                        placeholder,
                        status_placeholder=status_box,
                    )
                    if final_content is not None:
                        st.session_state[session_key].append({
                            "role": "assistant", "content": final_content
                        })

                st.rerun()

with tab_logs:
    st.markdown("## 📊 Logs Dashboard")

    col_r, col_btn = st.columns([5, 1])
    with col_btn:
        if st.button("🔄 Refresh"):
            st.rerun()

    health = api_get("/health", auth=False)
    if isinstance(health, dict) and not health.get("error"):
        services = health.get("services", {})
        c1, c2, c3, c4 = st.columns(4)
        for col, svc, label in [
            (c1, "api",      "API"),
            (c2, "postgres", "PostgreSQL"),
            (c3, "redis",    "Redis"),
            (c4, "qdrant",   "Qdrant"),
        ]:
            svc_status = services.get(svc, "unknown")
            icon = "✅" if svc_status == "ok" else "❌"
            with col:
                st.markdown(f"""<div class="metric-card">
                    <div class="metric-value">{icon}</div>
                    <div class="metric-label">{label}</div>
                </div>""", unsafe_allow_html=True)

    st.markdown("---")
    if not st.session_state.get("auth_token"):
        st.info("Sign in via the Chat sidebar to view your scoped action and error logs.")
    else:
        st.markdown("#### 📋 Your Action Log")
        filter_choices = ["all"] + [k for k in AGENT_META if k not in ("auto", "collaborate")]
        agent_filter = st.selectbox("Filter", filter_choices, label_visibility="collapsed")
        logs = api_get("/logs/actions", {"agent": agent_filter, "limit": settings.rate_limit.ui_action_logs_limit})
        if isinstance(logs, list) and logs:
            df = pd.DataFrame(logs)
            df["timestamp"] = df["timestamp"].str[:16].str.replace("T", " ")
            df["detail"] = df["detail"].str[:80]

            def highlight(row):
                return ["background-color: #fff5f5"] * len(row) if row.get("status") == "error" else [""] * len(row)

            st.dataframe(df.style.apply(highlight, axis=1), use_container_width=True, hide_index=True)
        else:
            st.info("No action logs yet.")

        st.markdown("---")
        st.markdown("#### 🛡️ Your Error & Fallback Log")
        errors = api_get("/logs/errors", {"limit": settings.rate_limit.ui_error_logs_limit})
        if isinstance(errors, list) and errors:
            df_err = pd.DataFrame(errors)
            df_err["timestamp"] = df_err["timestamp"].str[:16].str.replace("T", " ")
            df_err["error"] = df_err["error"].str[:70]
            st.dataframe(df_err, use_container_width=True, hide_index=True)
            unresolved = sum(1 for e in errors if not e.get("resolved"))
            if unresolved == 0:
                st.success(f"✅ All {len(errors)} errors auto-resolved via fallback.")
            else:
                st.warning(f"⚠️ {unresolved} error(s) unresolved.")
        else:
            st.success("✅ No errors logged.")
