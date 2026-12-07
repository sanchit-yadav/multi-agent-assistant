"""Automated end-to-end smoke check for live Docker Compose or local API + Web stacks."""

from __future__ import annotations

import argparse
import sys
import time

import httpx


def wait_for_ready(client: httpx.Client, url: str, timeout_seconds: int = 60) -> httpx.Response:
    deadline = time.monotonic() + timeout_seconds
    last_err: str | Exception | None = None
    while time.monotonic() < deadline:
        try:
            resp = client.get(url)
            if resp.status_code == 200:
                return resp
            last_err = f"HTTP {resp.status_code}: {resp.text[:300]}"
        except Exception as exc:
            last_err = exc
        time.sleep(2)
    raise RuntimeError(f"Timed out waiting for {url} (last error: {last_err})")


def run_fullstack_smoke(api_url: str, web_url: str, *, wait_seconds: int = 60) -> dict[str, str]:
    api_base = api_url.rstrip("/")
    web_base = web_url.rstrip("/")

    with httpx.Client(timeout=15.0, follow_redirects=False) as client:
        # 1. API readiness + all dependencies
        ready_resp = wait_for_ready(client, f"{api_base}/health/ready?strict=true", timeout_seconds=wait_seconds)
        ready = ready_resp.json()
        if ready.get("status") != "ok":
            raise AssertionError(f"Expected /health/ready status='ok', got {ready}")

        # 2. Public /meta endpoint
        meta_resp = client.get(f"{api_base}/meta")
        meta_resp.raise_for_status()
        meta = meta_resp.json()
        if not meta.get("app_name") or not meta.get("agents"):
            raise AssertionError(f"Invalid /meta payload: {meta}")

        # 3. Frontend landing page + security headers + /app route guard
        web_home = wait_for_ready(client, f"{web_base}/", timeout_seconds=wait_seconds)
        if meta["app_name"] not in web_home.text and meta["app_tagline"] not in web_home.text:
            raise AssertionError("Landing page did not render backend /meta branding dynamically.")
        for hdr in ("content-security-policy", "x-frame-options", "x-content-type-options"):
            if hdr not in {k.lower() for k in web_home.headers}:
                raise AssertionError(f"Missing security header '{hdr}' on frontend response.")

        app_unauth = client.get(f"{web_base}/app")
        if app_unauth.status_code not in (302, 303, 307, 308):
            raise AssertionError(f"Expected /app to redirect unauthenticated user, got {app_unauth.status_code}")

        # 4. Guest demo flow + user-scoped APIs + account deletion
        demo_resp = client.post(f"{api_base}/auth/demo")
        demo_resp.raise_for_status()
        token = demo_resp.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        me_resp = client.get(f"{api_base}/auth/me", headers=headers)
        me_resp.raise_for_status()
        if me_resp.json().get("is_demo") is not True:
            raise AssertionError(f"Expected guest session is_demo=True, got {me_resp.json()}")

        for ep in ("/sessions", "/approvals", "/usage/caps", "/metrics/summary", "/logs/actions"):
            ep_resp = client.get(f"{api_base}{ep}", headers=headers)
            ep_resp.raise_for_status()

        del_resp = client.delete(f"{api_base}/account", headers=headers)
        del_resp.raise_for_status()
        if del_resp.json().get("partial_failure"):
            raise AssertionError(f"Account cleanup reported partial failure: {del_resp.json()}")

    return {
        "api_status": str(ready["status"]),
        "app_name": str(meta["app_name"]),
        "agents": str(len(meta["agents"])),
        "web_status": "ok",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify live full-stack API + Next.js + DB containers end-to-end")
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")  # rule0-allow: CLI default local API URL
    parser.add_argument("--web-url", default="http://127.0.0.1:3000")  # rule0-allow: CLI default local Web URL
    parser.add_argument("--wait-seconds", type=int, default=60)
    args = parser.parse_args()
    summary = run_fullstack_smoke(args.api_url, args.web_url, wait_seconds=args.wait_seconds)
    print(f"Full-stack E2E smoke passed: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
