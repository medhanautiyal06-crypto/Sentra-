"""Test setup: use a throwaway SQLite file so tests never touch lifelink.db."""
import os
import sys
import tempfile
from pathlib import Path

# Must run before `app` is imported, because app.db reads DATABASE_URL at import.
_tmp = Path(tempfile.mkdtemp()) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.as_posix()}"
os.environ["OSRM_ENABLED"] = "0"  # tests never call the real OSRM server

# Make scripts/ importable for tests of the seed script.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

# Make tests/helpers.py importable as `helpers`.
sys.path.insert(0, str(Path(__file__).resolve().parent))
