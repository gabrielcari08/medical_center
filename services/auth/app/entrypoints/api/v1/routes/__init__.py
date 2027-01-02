"""Rutas HTTP de registro e inicio de sesión."""

from app.entrypoints.api.v1.routes.internal_router import router as internal_router

__all__ = ["internal_router"]
