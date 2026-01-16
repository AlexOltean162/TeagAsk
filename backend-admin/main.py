"""
TeagAsk Admin API - Authenticated backend for administrative operations.

This is a separate API server for admin-only operations that require
Azure AD authentication. It runs on a different port from the public API.
"""

import sys
import os
import logging
import uuid

# Add parent backend to path for service imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))

from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

from config import get_admin_settings
from services.graphiti_service import GraphitiService
from services.task_store import get_task_store
from routers import admin_router, ingest_router

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

settings = get_admin_settings()

# Rate limiter
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["100/minute"]  # More restrictive for admin
)

# Global Graphiti service instance
graphiti_service: GraphitiService | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager for startup/shutdown."""
    global graphiti_service
    
    logger.info("Starting TeagAsk Admin API...")
    
    # Initialize Graphiti
    try:
        graphiti_service = GraphitiService()
        await graphiti_service.initialize()
        app.state.graphiti = graphiti_service
        logger.info("Graphiti service initialized")
    except Exception as e:
        logger.error(f"Failed to initialize Graphiti: {e}")
        app.state.graphiti = None
    
    # Initialize Redis task store
    try:
        task_store = await get_task_store()
        app.state.task_store = task_store
        logger.info("Task store initialized")
    except Exception as e:
        logger.warning(f"Task store not available: {e}")
        app.state.task_store = None
    
    yield
    
    # Cleanup
    logger.info("Shutting down TeagAsk Admin API...")
    if graphiti_service:
        await graphiti_service.close()


app = FastAPI(
    title="TeagAsk Admin API",
    description="Authenticated admin API for TeagAsk agricultural knowledge management",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
)

# Add rate limiter
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Configure CORS for admin frontend
# In production, this should be restricted to the admin frontend domain
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3001",  # Local admin frontend
        "http://localhost:3000",  # Local dev
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["*"],
)


# Correlation ID middleware
@app.middleware("http")
async def add_correlation_id(request: Request, call_next):
    """Add correlation ID to all requests for tracing."""
    correlation_id = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
    request.state.correlation_id = correlation_id
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = correlation_id
    return response


# Include routers
app.include_router(admin_router, prefix="/api/admin", tags=["Admin"])
app.include_router(ingest_router, prefix="/api/ingest", tags=["Ingestion"])


@app.get("/health")
async def health_check():
    """
    Health check endpoint that tests dependencies.
    This endpoint does not require authentication.
    """
    checks = {
        "graphiti": False,
        "task_store": False,
        "overall": "unhealthy"
    }
    
    graphiti = getattr(app.state, 'graphiti', None)
    if graphiti and graphiti.is_initialized:
        try:
            await graphiti.driver.execute_query("RETURN 1")
            checks["graphiti"] = True
        except Exception:
            pass
    
    task_store = getattr(app.state, 'task_store', None)
    if task_store:
        try:
            # Try a simple operation
            await task_store._redis.ping()
            checks["task_store"] = True
        except Exception:
            pass
    
    # Determine overall health
    if checks["graphiti"]:
        checks["overall"] = "healthy" if checks["task_store"] else "degraded"
    
    status_code = 200 if checks["overall"] == "healthy" else 503
    return JSONResponse(checks, status_code=status_code)


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "name": "TeagAsk Admin API",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs" if settings.debug else "disabled",
        "health": "/health",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug
    )
