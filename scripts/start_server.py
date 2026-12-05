"""Container entrypoint: applies Alembic migrations and launches Uvicorn on PORT."""

from __future__ import annotations

import os
import subprocess
import sys


def main() -> None:
    port = os.environ.get("PORT", "8000").strip() or "8000"
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    os.execvp(
        "uvicorn",
        ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", port],
    )


if __name__ == "__main__":
    main()
