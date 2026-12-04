from pathlib import Path
from unittest.mock import patch

import httpx
import yaml


def test_dockerfiles_non_root_pinned_and_healthchecked():
    api_df = Path("Dockerfile").read_text(encoding="utf-8")
    assert "USER appuser" in api_df
    assert "HEALTHCHECK" in api_df
    assert ":latest" not in api_df

    web_df = Path("frontend/Dockerfile").read_text(encoding="utf-8")
    assert "USER nextjs" in web_df
    assert "HEALTHCHECK" in web_df
    assert "npm run check:secrets" in web_df
    assert ":latest" not in web_df


def test_compose_hardened_limits_readonly_no_default_secrets():
    compose_raw = Path("docker-compose.yml").read_text(encoding="utf-8")
    assert ":latest" not in compose_raw
    assert "APP_SECRET_KEY:?Set APP_SECRET_KEY" in compose_raw
    assert "POSTGRES_PASSWORD:?Set POSTGRES_PASSWORD" in compose_raw

    parsed = yaml.safe_load(compose_raw)
    services = parsed["services"]

    for svc_name in ("api", "web", "ui", "postgres", "redis", "qdrant"):
        svc = services[svc_name]
        assert "healthcheck" in svc, f"{svc_name} missing healthcheck"
        assert "no-new-privileges:true" in svc.get("security_opt", []), f"{svc_name} missing no-new-privileges"
        assert "mem_limit" in svc, f"{svc_name} missing mem_limit"
        assert "cpus" in svc, f"{svc_name} missing cpus"
        assert "pids_limit" in svc, f"{svc_name} missing pids_limit"

    for stateless_name in ("api", "web", "ui", "redis"):
        svc = services[stateless_name]
        assert svc.get("read_only") is True, f"{stateless_name} should set read_only: true"
        assert "ALL" in svc.get("cap_drop", []), f"{stateless_name} should drop ALL capabilities"


def test_frontend_security_headers_and_csp_configured():
    next_cfg = Path("frontend/next.config.ts").read_text(encoding="utf-8")
    for hdr in ("X-Frame-Options", "X-Content-Type-Options", "Referrer-Policy", "Strict-Transport-Security"):
        assert hdr in next_cfg

    proxy_ts = Path("frontend/src/proxy.ts").read_text(encoding="utf-8")
    assert "Content-Security-Policy" in proxy_ts
    assert "frame-ancestors 'none'" in proxy_ts
    assert "object-src 'none'" in proxy_ts


def test_ci_and_dependabot_security_controls():
    dep = yaml.safe_load(Path(".github/dependabot.yml").read_text(encoding="utf-8"))
    ecosystems = {u["package-ecosystem"] for u in dep["updates"]}
    assert {"pip", "npm", "docker", "github-actions"} <= ecosystems

    ci = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
    for token in (
        "pip-audit",
        "npm audit",
        "aquasecurity/trivy-action",
        "npm run check:secrets",
        "uv run alembic check",
        "docker-compose-e2e",
        "scripts.e2e_fullstack_smoke",
    ):
        assert token in ci


def test_e2e_fullstack_smoke_script_logic_with_mocked_http():
    from scripts.e2e_fullstack_smoke import run_fullstack_smoke

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "api.mock":
            if path == "/health/ready":
                return httpx.Response(200, json={"status": "ok", "env": "test", "services": {"api": "ok"}})
            if path == "/meta":
                return httpx.Response(200, json={"app_name": "TestApp", "app_tagline": "Tag", "agents": [{"key": "research"}]})
            if path == "/auth/demo" and request.method == "POST":
                return httpx.Response(200, json={"token": "demo-tok", "user_id": "demo_1"})
            if path == "/auth/me":
                return httpx.Response(200, json={"user_id": "demo_1", "is_demo": True, "is_owner": False})
            if path in ("/sessions", "/approvals", "/usage/caps", "/metrics/summary", "/logs/actions"):
                return httpx.Response(200, json={})
            if path == "/account" and request.method == "DELETE":
                return httpx.Response(200, json={"partial_failure": False, "deleted": {}, "errors": {}})
        elif request.url.host == "web.mock":
            if path == "/":
                return httpx.Response(
                    200,
                    text="<html><title>TestApp</title><body>Tag</body></html>",
                    headers={
                        "Content-Security-Policy": "default-src 'self'",
                        "X-Frame-Options": "DENY",
                        "X-Content-Type-Options": "nosniff",
                    },
                )
            if path == "/app":
                return httpx.Response(307, headers={"Location": "/login?next=/app"})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    orig_client = httpx.Client

    def client_factory(*args, **kwargs):
        kwargs["transport"] = transport
        return orig_client(*args, **kwargs)

    with patch("scripts.e2e_fullstack_smoke.httpx.Client", side_effect=client_factory):
        res = run_fullstack_smoke("http://api.mock", "http://web.mock", wait_seconds=5)
    assert res["api_status"] == "ok"
    assert res["web_status"] == "ok"
