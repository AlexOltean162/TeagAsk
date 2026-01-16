"""Routers package for admin backend."""
from .admin import router as admin_router
from .ingest import router as ingest_router

__all__ = ["admin_router", "ingest_router"]
