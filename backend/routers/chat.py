from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel
from typing import Optional

from middleware.rate_limiter import limiter
from services.graphiti_service import GraphitiService
from services.openai_service import OpenAIService

router = APIRouter()


class ChatRequest(BaseModel):
    """Chat request model."""
    message: str
    conversation_id: Optional[str] = None


class Citation(BaseModel):
    """Citation model for sources."""
    title: str
    source_type: str  # "research_paper" or "website"
    url: Optional[str] = None
    snippet: str


class ChatResponse(BaseModel):
    """Chat response model."""
    response: str
    citations: list[Citation]
    conversation_id: str


@router.post("/", response_model=ChatResponse)
@limiter.limit("20/minute")
async def chat(request: Request, chat_request: ChatRequest):
    """
    Process a chat message and return AI response with citations.
    Rate limited to 20 requests per minute per IP.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        # Search the knowledge graph for relevant context
        search_results = await graphiti_service.search(
            query=chat_request.message,
            num_results=10
        )
        
        # Generate response using OpenAI with retrieved context
        openai_service = OpenAIService()
        response_data = await openai_service.generate_response(
            query=chat_request.message,
            context=search_results,
            conversation_id=chat_request.conversation_id
        )
        
        return ChatResponse(
            response=response_data["response"],
            citations=response_data["citations"],
            conversation_id=response_data["conversation_id"]
        )
        
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error processing chat request: {str(e)}"
        )


@router.get("/rate-limit-status")
@limiter.limit("60/minute")
async def get_rate_limit_status(request: Request):
    """Get current rate limit status for the requesting IP."""
    return {
        "limit": "20 requests per minute",
        "message": "Rate limit information"
    }
