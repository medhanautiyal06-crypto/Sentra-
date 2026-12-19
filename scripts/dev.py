"""One-command local run without Docker: starts FastAPI and the Vite dev server.

Usage (from the repo root):
    python scripts/dev.py

It installs nothing by itself. First-time setup is in the README:
    pip install -r backend/requirements.txt
    npm --prefix frontend install
Press Ctrl+C once to stop both servers.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    env = os.environ.copy()
    env.setdefault("DEMO_SPEED", "10")  # the demo runs fast unless told otherwise

    # sys.executable = the same Python (and venv) that runs this script.
    backend = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--reload", "--port", "8000"],
        cwd=ROOT / "backend",
        env=env,
    )
    # On Windows npm is a .cmd file, so look it up instead of hard-coding "npm".
    npm = shutil.which("npm") or "npm"
    frontend = subprocess.Popen([npm, "run", "dev"], cwd=ROOT / "frontend", env=env)

    print("\nLifeLink running:  frontend http://localhost:5173   API http://localhost:8000/health\n")
    try:
        backend.wait()
        frontend.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for proc in (backend, frontend):
            if proc.poll() is None:
                proc.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
