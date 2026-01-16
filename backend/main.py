"""
TeagAsk Public API - Chat endpoints for public users.

This API provides only the chat endpoint for public users.
Admin and ingestion operations are handled by the separate admin API.
"""

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from contextlib import asynccontextmanager

from config import get_settings
from middleware.rate_limiter import limiter
from routers import chat
from services.graphiti_service import GraphitiService

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

settings = get_settings()

# Global Graphiti service instance
graphiti_service: GraphitiService | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager for startup/shutdown."""
    global graphiti_service
    
    # Startup: Initialize Graphiti connection
    logger.info("Starting TeagAsk Public API...")
    try:
        graphiti_service = GraphitiService()
        await graphiti_service.initialize()
        app.state.graphiti = graphiti_service
        logger.info("Graphiti knowledge graph connected")
    except Exception as e:
        logger.error(f"Failed to initialize Graphiti: {e}")
        app.state.graphiti = None
    
    yield
    
    # Shutdown: Close connections
    logger.info("Shutting down TeagAsk Public API...")
    if graphiti_service:
        await graphiti_service.close()
    logger.info("Connections closed")


app = FastAPI(
    title="TeagAsk API",
    description="AI-powered assistant for Teagasc agricultural knowledge",
    version="1.0.0",
    lifespan=lifespan
)

# Add rate limiter
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Configure CORS - restricted to frontend URL only
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url, "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],  # Only methods needed for chat
    allow_headers=["Content-Type", "Authorization", "X-Correlation-ID"],
)


# Correlation ID middleware for request tracing
@app.middleware("http")
async def add_correlation_id(request: Request, call_next):
    """Add correlation ID to all requests for tracing."""
    correlation_id = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
    request.state.correlation_id = correlation_id
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = correlation_id
    return response


# Include routers - ONLY chat endpoint for public API
# Admin and ingestion are handled by the separate admin API (backend-admin)
app.include_router(chat.router, prefix="/api/chat", tags=["Chat"])


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "name": "TeagAsk API",
        "version": "1.0.0",
        "description": "AI-powered assistant for Teagasc agricultural knowledge"
    }


@app.get("/health")
async def health_check():
    """
    Health check endpoint that tests dependencies.
    Returns detailed status of each service.
    """
    checks = {
        "graphiti": False,
        "overall": "unhealthy"
    }
    
    graphiti = getattr(app.state, 'graphiti', None)
    if graphiti and graphiti.is_initialized:
        try:
            await graphiti.driver.execute_query("RETURN 1")
            checks["graphiti"] = True
        except Exception:
            pass
    
    checks["overall"] = "healthy" if checks["graphiti"] else "degraded"
    status_code = 200 if checks["overall"] == "healthy" else 503
    return JSONResponse(checks, status_code=status_code)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug
    )
