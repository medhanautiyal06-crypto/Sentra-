"""Reset the database to the seed data (deletes demo changes).

Usage (from repo root):
    python scripts/load_db.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.db import Base, SessionLocal, engine  # noqa: E402
from app.seed_loader import load_hospitals  # noqa: E402

if __name__ == "__main__":
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        count = load_hospitals(session, reset=True)
    print(f"loaded {count} hospitals (capabilities are simulated)")
