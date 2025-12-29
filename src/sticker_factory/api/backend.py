from __future__ import annotations

from fastapi import FastAPI
from ..config import Settings, ensure_dirs
from .routes import router

def create_app() -> FastAPI:
    s = Settings()
    ensure_dirs(s)

    app = FastAPI(title="Sticker Factory Backend")
    app.include_router(router)
    return app

app = create_app()
