import ast
import re
from pathlib import Path

SOURCE_TARGETS = ("api", "agents", "auth", "core", "db", "tools", "app.py")
EXCLUDED_FILES = {Path("core/config.py")}

URL_RE = re.compile(r"https?://[^\s\"']+")
SECRET_RE = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{12,}|gsk_[A-Za-z0-9_-]{12,}|tvly-[A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{20,})\b")

SENSITIVE_PARAM_KWS = {
    "timeout",
    "max_tokens",
    "max_output_tokens",
    "temperature",
    "max_retries",
    "reasoning_effort",
    "ttl",
    "max_len",
    "limit",
    "max_results",
}
ALLOWED_NUMERIC_LITERALS = {-1, 0, 1, 2}


def _collect_docstring_nodes(tree: ast.AST) -> set[int]:
    doc_ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            if node.body and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant):
                doc_ids.add(id(node.body[0].value))
    return doc_ids


def _line_has_allow_comment(lines: list[str], lineno: int) -> bool:
    if 1 <= lineno <= len(lines):
        return "# rule0-allow:" in lines[lineno - 1]
    return False


def scan_file(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    tree = ast.parse(text, filename=str(path))
    doc_ids = _collect_docstring_nodes(tree)
    findings: list[str] = []

    for node in ast.walk(tree):
        # 1. String literals containing hardcoded URLs or real secret prefixes
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in doc_ids:
            if _line_has_allow_comment(lines, node.lineno):
                continue
            val = node.value
            if URL_RE.search(val):
                findings.append(f"{path}:{node.lineno}: hardcoded URL literal '{val[:60]}'")
            if SECRET_RE.search(val):
                findings.append(f"{path}:{node.lineno}: hardcoded secret-like literal")

        # 2. Module-level UPPER_CASE constants with numeric or URL literals outside core/config.py
        if isinstance(node, ast.Module):
            for stmt in node.body:
                target_name = None
                val_node = None
                if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                    target_name = stmt.targets[0].id
                    val_node = stmt.value
                elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    target_name = stmt.target.id
                    val_node = stmt.value
                if not target_name or val_node is None:
                    continue
                if _line_has_allow_comment(lines, stmt.lineno):
                    continue
                if target_name.isupper() and isinstance(val_node, ast.Constant) and isinstance(val_node.value, int | float):
                    findings.append(f"{path}:{stmt.lineno}: hardcoded module constant '{target_name} = {val_node.value}'")

        # 3. Tunable keyword args receiving non-trivial numeric/string literals directly
        if isinstance(node, ast.Call):
            if _line_has_allow_comment(lines, node.lineno):
                continue
            for kw in node.keywords:
                if kw.arg in SENSITIVE_PARAM_KWS and isinstance(kw.value, ast.Constant):
                    val = kw.value.value
                    if isinstance(val, int | float) and val not in ALLOWED_NUMERIC_LITERALS:
                        findings.append(f"{path}:{kw.value.lineno}: hardcoded kwarg '{kw.arg}={val}'")

    return findings


def scan_repo(root: Path = Path(".")) -> list[str]:
    findings: list[str] = []
    for target in SOURCE_TARGETS:
        p = root / target
        if p.is_file():
            if Path(target) not in EXCLUDED_FILES:
                findings.extend(scan_file(p))
        elif p.is_dir():
            for py_file in sorted(p.rglob("*.py")):
                rel = py_file.relative_to(root)
                if rel in EXCLUDED_FILES:
                    continue
                findings.extend(scan_file(py_file))
    return findings


if __name__ == "__main__":
    issues = scan_repo()
    if issues:
        print("Rule-0 hardcoding violations detected:")
        for item in issues:
            print(f"  - {item}")
        raise SystemExit(1)
    print("Rule-0 hardcoding check passed (0 violations).")
