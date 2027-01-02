"""Aplicación FastAPI del servicio de usuarios."""

from __future__ import annotations

from fastapi import FastAPI

from services.users.app.entrypoints.api.v1.error_handlers import (
    register_error_handlers,
)
from services.users.app.entrypoints.api.v1.routes import patient_router


def create_app() -> FastAPI:
    """Construye y configura la aplicación FastAPI del servicio."""
    application = FastAPI(title="Medical Center Users Service", version="1.0.0")
    register_error_handlers(application)
    application.include_router(patient_router)

    @application.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        """Indica que el proceso del servicio está operativo."""
        return {"status": "ok"}

    return application


app = create_app()
