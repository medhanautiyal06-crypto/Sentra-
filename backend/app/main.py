"""FastAPI entry point. Run with: uvicorn app.main:app --reload (from backend/)."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import settings

app = FastAPI(title="LifeLink API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    """Simple liveness check used by the dev script, Docker and tests."""
    return {"status": "ok", "demo_speed": settings.DEMO_SPEED}
