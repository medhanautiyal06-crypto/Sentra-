"""Settings read from environment variables, with defaults that work locally.

Keeping all env vars in one place means the rest of the code never calls
os.environ directly, which makes it easier to see what can be configured.
"""
import os
from pathlib import Path

# Repo root: backend/app/settings.py -> parents[2]
REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"
DATA_DIR = REPO_ROOT / "data"

# SQLite by default. Any SQLAlchemy URL works, e.g.
# postgresql+psycopg://user:pass@host/lifelink, so the DB stays swappable.
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{REPO_ROOT / 'lifelink.db'}")

# DEMO_SPEED shrinks every acceptance-flow timer, e.g. 10 makes a 90 s timeout
# last 9 s. 1 means real time.
DEMO_SPEED = float(os.environ.get("DEMO_SPEED", "1"))

# Public OSRM demo server: no live traffic, and rate-limited.
OSRM_URL = os.environ.get("OSRM_URL", "https://router.project-osrm.org")

# Origins the React dev server and the Docker frontend are served from.
CORS_ORIGINS = os.environ.get(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",")

# Set OSRM_ENABLED=0 to always use the fallback estimate (tests do this, so
# they never depend on the network).
OSRM_ENABLED = os.environ.get("OSRM_ENABLED", "1") not in ("0", "false", "no")
