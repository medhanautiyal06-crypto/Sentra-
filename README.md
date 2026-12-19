# LifeLink (Sentra-)

Hackathon proof of concept for the **Emergency Care that Saves Crash Victims** theme.
It routes road-crash patients to a hospital that can actually treat their injuries,
and warns that hospital before the patient arrives.

> Work in progress. The full README (8 required sections) is written in the final phase.
> Hospital capabilities are **simulated**. Not for clinical use.

## Quick start (no Docker)

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r backend/requirements.txt
npm --prefix frontend install
python scripts/dev.py
```

Frontend: http://localhost:5173 · API health: http://localhost:8000/health

## With Docker

```bash
docker compose up --build
```

## Tests

```bash
cd backend
python -m pytest -q
```
