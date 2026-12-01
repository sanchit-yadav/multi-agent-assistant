import os
import httpx
import streamlit as st
import pandas as pd

API_URL = os.getenv("API_URL", "http://localhost:8000")

st.set_page_config(
    page_title = "Multi-Agent Assistant — Enterprise",
    page_icon  = "🤖",
    layout     = "wide",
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

AGENT_META = {
    "auto":        {"icon": "✨", "label": "Auto-Route"},
    "collaborate": {"icon": "🤝", "label": "Collaborate"},
    "email":       {"icon": "📧", "label": "Email"},
    "research":    {"icon": "🔍", "label": "Research"},
    "calendar":    {"icon": "📅", "label": "Calendar"},
    "travel":      {"icon": "✈️", "label": "Travel"},
}

MAX_MESSAGES = 20


def api_post(endpoint: str, payload: dict) -> dict:
    try:
        r = httpx.post(f"{API_URL}{endpoint}", json=payload, timeout=60)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as e:
        detail = e.response.json().get("detail", str(e))
        return {"error": detail}
    except Exception as e:
        return {"error": str(e)}


def api_get(endpoint: str, params: dict = None) -> list | dict:
    try:
        r = httpx.get(f"{API_URL}{endpoint}", params=params or {}, timeout=30)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        return {"error": str(e)}


tab_chat, tab_logs = st.tabs(["💬  Chat", "📊  Logs Dashboard"])

# ══════════════════════════════════════════════════════════════════════════════
# CHAT TAB
# ══════════════════════════════════════════════════════════════════════════════
with tab_chat:
    col_side, col_main = st.columns([1, 3])

    with col_side:
        st.markdown("### 🤖 Agents")
        mode = st.radio(
            "Agent", list(AGENT_META.keys()),
            format_func=lambda x: f"{AGENT_META[x]['icon']}  {AGENT_META[x]['label']}",
            label_visibility="collapsed",
        )
        st.markdown("---")

        if "session_id" not in st.session_state:
            import uuid
            st.session_state.session_id = str(uuid.uuid4())[:8]

        st.caption(f"Session: `{st.session_state.session_id}`")
        st.caption(f"Messages: `{len(st.session_state.get(f'messages_{mode}', []))}/{MAX_MESSAGES}`")

        if st.button("🗑️ Clear memory", use_container_width=True):
            api_get(f"/memory/{st.session_state.session_id}", {})
            st.session_state[f"messages_{mode}"] = []
            st.rerun()

        st.markdown("---")
        st.caption("FastAPI backend: healthy ✅" if not api_get("/health").get("error") else "FastAPI: unreachable ❌")

    with col_main:
        meta = AGENT_META[mode]
        st.markdown(f"## {meta['icon']} {meta['label']} Mode")
        if mode == "collaborate":
            st.caption("Two agents may collaborate — one researches, the other acts.")
        elif mode == "auto":
            st.caption("LangGraph routes to the best agent automatically.")
        st.markdown("---")

        session_key = f"messages_{mode}"
        if session_key not in st.session_state:
            st.session_state[session_key] = []

        for msg in st.session_state[session_key]:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        if prompt := st.chat_input("Type your message..."):
            st.session_state[session_key].append({"role": "user", "content": prompt})
            st.session_state["_pending"] = prompt
            st.rerun()

        if st.session_state.get("_pending"):
            prompt = st.session_state.pop("_pending")

            with st.chat_message("assistant"):
                placeholder = st.empty()
                placeholder.markdown("▋")

                result = api_post("/chat", {
                    "message":    prompt,
                    "agent_mode": mode,
                    "session_id": st.session_state.session_id,
                })

                if "error" in result:
                    placeholder.error(f"❌ {result['error']}")
                    st.session_state[session_key].append({
                        "role": "assistant", "content": f"❌ {result['error']}"
                    })
                elif result.get("collaborated"):
                    content = (
                        f"**Step 1 — {result['step1_agent']}**\n\n"
                        f"{result['reply'].split('Step 2')[0] if 'Step 2' in result['reply'] else result['reply']}\n\n"
                        f"**Step 2 — {result['step2_agent']}**\n\n"
                        f"{result['reply']}"
                    )
                    placeholder.markdown(content)
                    st.session_state[session_key].append({"role": "assistant", "content": content})
                else:
                    label = f"*{AGENT_META.get(mode, {}).get('icon', '🤖')} {result.get('agent_name', '')} · {result.get('latency_ms', 0)}ms*\n\n"
                    placeholder.markdown(label + result["reply"])
                    st.session_state[session_key].append({
                        "role": "assistant", "content": label + result["reply"]
                    })

            st.rerun()

# ══════════════════════════════════════════════════════════════════════════════
# LOGS DASHBOARD TAB
# ══════════════════════════════════════════════════════════════════════════════
with tab_logs:
    st.markdown("## 📊 Logs Dashboard")

    col_r, col_btn = st.columns([5, 1])
    with col_btn:
        if st.button("🔄 Refresh"):
            st.rerun()

    health = api_get("/health")
    if not health.get("error"):
        services = health.get("services", {})
        c1, c2, c3, c4 = st.columns(4)
        for col, svc, label in [
            (c1, "api",      "API"),
            (c2, "postgres", "PostgreSQL"),
            (c3, "redis",    "Redis"),
            (c4, "qdrant",   "Qdrant"),
        ]:
            status = services.get(svc, "unknown")
            icon   = "✅" if status == "ok" else "❌"
            with col:
                st.markdown(f"""<div class="metric-card">
                    <div class="metric-value">{icon}</div>
                    <div class="metric-label">{label}</div>
                </div>""", unsafe_allow_html=True)

    st.markdown("---")

    st.markdown("#### 📋 Action Log")
    agent_filter = st.selectbox(
        "Filter", ["all", "email", "research", "calendar", "travel"],
        label_visibility="collapsed"
    )
    logs = api_get("/logs/actions", {"agent": agent_filter, "limit": 50})
    if isinstance(logs, list) and logs:
        df = pd.DataFrame(logs)
        df["timestamp"] = df["timestamp"].str[:16].str.replace("T", " ")
        df["detail"]    = df["detail"].str[:80]

        def highlight(row):
            return ["background-color: #fff5f5"] * len(row) if row.get("status") == "error" else [""] * len(row)

        st.dataframe(df.style.apply(highlight, axis=1), use_container_width=True, hide_index=True)
    else:
        st.info("No action logs yet.")

    st.markdown("---")
    st.markdown("#### 🛡️ Error & Fallback Log")
    errors = api_get("/logs/errors", {"limit": 30})
    if isinstance(errors, list) and errors:
        df_err = pd.DataFrame(errors)
        df_err["timestamp"] = df_err["timestamp"].str[:16].str.replace("T", " ")
        df_err["error"]     = df_err["error"].str[:70]
        st.dataframe(df_err, use_container_width=True, hide_index=True)
        unresolved = sum(1 for e in errors if not e.get("resolved"))
        if unresolved == 0:
            st.success(f"✅ All {len(errors)} errors auto-resolved via fallback.")
        else:
            st.warning(f"⚠️ {unresolved} error(s) unresolved.")
    else:
        st.success("✅ No errors logged.")
