"""Aplicación FastAPI del servicio de autenticación."""

from __future__ import annotations

from fastapi import FastAPI

from app.entrypoints.api.v1.error_handlers import register_error_handlers
from app.entrypoints.api.v1.routes.auth_router import router as auth_router
from app.entrypoints.api.v1.routes.internal_router import router as internal_router
from app.entrypoints.api.v1.routes.user_router import router as user_router


def create_app() -> FastAPI:
    """Construye y configura la aplicación FastAPI del servicio."""
    application = FastAPI(title="Medical Center Auth Service", version="1.0.0")
    register_error_handlers(application)
    application.include_router(auth_router)
    application.include_router(user_router)
    application.include_router(internal_router)

    @application.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        """Indica que el proceso del servicio está operativo."""
        return {"status": "ok"}

    return application


app = create_app()
