from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from contextlib import asynccontextmanager

from config import get_settings
from middleware.rate_limiter import limiter
from routers import chat, admin, ingest
from services.graphiti_service import GraphitiService

settings = get_settings()

# Global Graphiti service instance
graphiti_service: GraphitiService | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager for startup/shutdown."""
    global graphiti_service
    
    # Startup: Initialize Graphiti connection
    print("🚀 Starting TeagAsk API...")
    graphiti_service = GraphitiService()
    await graphiti_service.initialize()
    app.state.graphiti = graphiti_service
    print("✅ Graphiti knowledge graph connected")
    
    yield
    
    # Shutdown: Close connections
    print("🛑 Shutting down TeagAsk API...")
    if graphiti_service:
        await graphiti_service.close()
    print("✅ Connections closed")


app = FastAPI(
    title="TeagAsk API",
    description="AI-powered assistant for Teagasc agricultural knowledge",
    version="1.0.0",
    lifespan=lifespan
)

# Add rate limiter
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_url, "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(chat.router, prefix="/api/chat", tags=["Chat"])
app.include_router(admin.router, prefix="/api/admin", tags=["Admin"])
app.include_router(ingest.router, prefix="/api/ingest", tags=["Ingestion"])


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
    """Health check endpoint."""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug
    )
