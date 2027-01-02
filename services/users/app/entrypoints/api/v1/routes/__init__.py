"""Routers HTTP del servicio de usuarios."""

from services.users.app.entrypoints.api.v1.routes.patient_router import patient_router

__all__ = ["patient_router"]
