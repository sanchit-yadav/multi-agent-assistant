import argparse
from pathlib import Path

from core.config import Settings

DOCS_PATH = Path("docs/CONFIGURATION.md")


def _format_type(annotation) -> str:
    if hasattr(annotation, "__name__"):
        return annotation.__name__
    return str(annotation).replace("typing.", "")


def _format_default(field, extra: dict) -> str:
    if field.is_required():
        return "`(required)`"
    if extra.get("secret"):
        val = repr(field.default)
        return "`(empty)`" if val in ("''", '""') else "`(dev placeholder only)`"
    val = str(field.default)
    if len(val) > 48:
        val = val[:45] + "..."
    return f"`{val}`"


def render_config_markdown() -> str:
    lines: list[str] = [
        "# Configuration Reference",
        "",
        "> Auto-generated from `core/config.py` (`Settings.model_fields`). Do not edit manually; run `uv run python -m scripts.generate_config_docs`.",
        "",
        "## Rules",
        "",
        "- **Backend:** One Pydantic `Settings` source loaded from `.env` and environment variables.",
        "- **Frontend (`NEXT_PUBLIC_*`):** Only public non-secret URLs and public keys (`NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`) may enter browser code.",
        "- **Fail-fast:** Missing required keys or weak/default secrets outside `APP_ENV=development|test` raise `ConfigError` at startup.",
        "",
        "| Variable | Group | Type | Default | Requirement | Sensitivity | Example | Purpose / Impact |",
        "|---|---|---|---|---|---|---|---|",
    ]

    for name, field in Settings.model_fields.items():
        extra = field.json_schema_extra or {}
        env_var = name.upper()
        group = extra.get("group", "general")
        ftype = _format_type(field.annotation)
        default_str = _format_default(field, extra)
        req_hint = extra.get("required_hint", "Required" if field.is_required() else "Optional")
        sensitivity = "Secret" if extra.get("secret") else "Public"
        example = str(extra.get("example", "")).replace("|", "\\|")
        if len(example) > 42:
            example = example[:39] + "..."
        impact = str(extra.get("impact", "")).replace("|", "\\|")
        lines.append(
            f"| `{env_var}` | `{group}` | `{ftype}` | {default_str} | {req_hint} | {sensitivity} | `{example}` | {impact} |"
        )

    lines.append("")
    return "\n".join(lines)


def check_docs_in_sync() -> tuple[bool, str]:
    expected = render_config_markdown()
    if not DOCS_PATH.exists():
        return False, f"{DOCS_PATH} does not exist. Run `uv run python -m scripts.generate_config_docs`."
    actual = DOCS_PATH.read_text(encoding="utf-8")
    if actual != expected:
        return False, f"{DOCS_PATH} is out of date with core/config.py. Run `uv run python -m scripts.generate_config_docs`."
    return True, "docs/CONFIGURATION.md matches core/config.py"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate or verify docs/CONFIGURATION.md from Settings")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if docs/CONFIGURATION.md drifted")
    args = parser.parse_args()

    if args.check:
        ok, msg = check_docs_in_sync()
        print(msg)
        raise SystemExit(0 if ok else 1)

    DOCS_PATH.parent.mkdir(parents=True, exist_ok=True)
    DOCS_PATH.write_text(render_config_markdown(), encoding="utf-8")
    print(f"Generated {DOCS_PATH}")
