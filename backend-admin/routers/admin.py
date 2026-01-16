"""
Admin API endpoints for database management and monitoring.

Provides endpoints for:
- Database statistics
- Episode listing and management
- Graph visualization data
- Entity-filtered queries

All endpoints require Azure AD authentication.
"""

import sys
import os

# Add parent backend to path for service imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'backend'))

from fastapi import APIRouter, Request, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional

from middleware.azure_ad_auth import get_current_user
from services.graphiti_service import GraphitiService

router = APIRouter()


# ============== RESPONSE MODELS ==============

class DatabaseStats(BaseModel):
    """Database statistics model."""
    total_episodes: int
    total_nodes: int
    total_edges: int
    research_papers: int
    website_pages: int


class EpisodeInfo(BaseModel):
    """Episode information model."""
    uuid: str
    name: str
    source_type: str
    created_at: str
    content_preview: str


class PaperStats(BaseModel):
    """Research paper statistics."""
    total_available: int
    total_ingested: int
    remaining: int
    percent_complete: float


class WebsiteStats(BaseModel):
    """Website crawl statistics."""
    total_pages: int
    html_pages: int
    pdf_pages: int


# ============== STATISTICS ENDPOINTS ==============

@router.get("/stats", response_model=DatabaseStats)
async def get_database_stats(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """Get database statistics. Requires authentication."""
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        stats = await graphiti_service.get_stats()
        return DatabaseStats(**stats)
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error fetching stats: {str(e)}"
        )


@router.get("/stats/papers")
async def get_paper_stats(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """
    Get detailed statistics about research papers.
    Requires authentication.
    
    Returns:
        Stats including total available from OpenAlex, total ingested, etc.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        from services.openalex_service import OpenAlexService
        
        openalex_service = OpenAlexService()
        total_available = await openalex_service.get_total_papers_count()
        
        existing_ids = await graphiti_service.get_ingested_paper_ids()
        total_ingested = len(existing_ids)
        
        return {
            "total_available": total_available,
            "total_ingested": total_ingested,
            "remaining": total_available - total_ingested,
            "percent_complete": round((total_ingested / total_available * 100), 1) if total_available > 0 else 0,
            "paper_ids_sample": list(existing_ids)[:10]
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error fetching paper stats: {str(e)}"
        )


@router.get("/stats/website")
async def get_website_stats(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """
    Get detailed statistics about crawled website pages.
    Requires authentication.
    
    Returns:
        Stats including total pages, breakdown by type (HTML/PDF), etc.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        pages = await graphiti_service.get_crawled_pages()
        
        html_count = sum(1 for p in pages if p.get("type", "html") == "html")
        pdf_count = sum(1 for p in pages if p.get("type") == "pdf")
        
        return {
            "total_pages": len(pages),
            "html_pages": html_count,
            "pdf_pages": pdf_count,
            "recent_pages": pages[:5]
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error fetching website stats: {str(e)}"
        )


# ============== EPISODE MANAGEMENT ENDPOINTS ==============

@router.get("/episodes")
async def list_episodes(
    request: Request,
    source_type: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    current_user: dict = Depends(get_current_user)
):
    """
    List all episodes in the database.
    Requires authentication.
    
    Args:
        source_type: Filter by 'research' or 'website'
        limit: Maximum number of episodes to return
        offset: Offset for pagination
        
    Returns:
        List of episodes with metadata
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    # Validate limit
    limit = max(1, min(200, limit))
    
    try:
        episodes = await graphiti_service.list_episodes(
            source_type=source_type,
            limit=limit,
            offset=offset
        )
        
        # Get totals for pagination info
        stats = await graphiti_service.get_stats()
        total = stats.get("research_papers", 0) + stats.get("website_pages", 0)
        if source_type == "research":
            total = stats.get("research_papers", 0)
        elif source_type == "website":
            total = stats.get("website_pages", 0)
        
        return {
            "episodes": episodes,
            "limit": limit,
            "offset": offset,
            "total": total,
            "has_more": len(episodes) == limit
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error listing episodes: {str(e)}"
        )


@router.get("/episodes/research")
async def list_research_episodes(
    request: Request,
    limit: int = 50,
    offset: int = 0,
    current_user: dict = Depends(get_current_user)
):
    """List only research paper episodes. Requires authentication."""
    return await list_episodes(request, source_type="research", limit=limit, offset=offset, current_user=current_user)


@router.get("/episodes/website")
async def list_website_episodes(
    request: Request,
    limit: int = 50,
    offset: int = 0,
    current_user: dict = Depends(get_current_user)
):
    """List only website page episodes. Requires authentication."""
    return await list_episodes(request, source_type="website", limit=limit, offset=offset, current_user=current_user)


@router.delete("/episodes/{episode_uuid}")
async def delete_episode(
    request: Request,
    episode_uuid: str,
    current_user: dict = Depends(get_current_user)
):
    """Delete an episode from the database. Requires authentication."""
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        await graphiti_service.delete_episode(episode_uuid)
        return {"message": f"Episode {episode_uuid} deleted successfully"}
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error deleting episode: {str(e)}"
        )


@router.delete("/episodes/research/{paper_id}")
async def delete_research_paper(
    request: Request,
    paper_id: str,
    current_user: dict = Depends(get_current_user)
):
    """Delete a research paper by OpenAlex ID. Requires authentication."""
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        await graphiti_service.delete_paper_by_id(paper_id)
        return {"message": f"Research paper {paper_id} deleted successfully"}
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error deleting paper: {str(e)}"
        )


# ============== GRAPH VISUALIZATION ENDPOINTS ==============

@router.get("/graph-data")
async def get_graph_visualization_data(
    request: Request,
    limit: int = 100,
    source_type: Optional[str] = None,
    current_user: dict = Depends(get_current_user)
):
    """
    Get graph data for visualization.
    Requires authentication.
    
    Args:
        limit: Maximum number of nodes/edges to return
        source_type: Filter by 'research' or 'website' (not implemented yet)
        
    Returns:
        Dict with nodes and edges for graph visualization
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    limit = max(1, min(500, limit))
    
    try:
        graph_data = await graphiti_service.get_graph_data(limit=limit)
        return graph_data
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error fetching graph data: {str(e)}"
        )


# ============== SEARCH ENDPOINTS ==============

@router.get("/search")
async def search_knowledge_graph(
    request: Request,
    q: str,
    source_type: Optional[str] = None,
    limit: int = 10,
    current_user: dict = Depends(get_current_user)
):
    """
    Search the knowledge graph.
    Requires authentication.
    
    Args:
        q: Search query
        source_type: Filter by 'research' or 'website'
        limit: Maximum number of results
        
    Returns:
        Search results from the knowledge graph
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    if not q or len(q.strip()) < 2:
        raise HTTPException(
            status_code=400,
            detail="Search query must be at least 2 characters"
        )
    
    limit = max(1, min(50, limit))
    
    try:
        results = await graphiti_service.search(
            query=q.strip(),
            num_results=limit,
            source_type=source_type
        )
        
        return {
            "query": q,
            "results": results,
            "total": len(results),
            "source_type": source_type
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Search error: {str(e)}"
        )


# ============== HEALTH & STATUS ENDPOINTS ==============

@router.get("/health")
async def admin_health_check(request: Request):
    """
    Check the health of the admin services.
    Public endpoint - no authentication required.
    
    Returns:
        Health status of Graphiti and database connections
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    graphiti_ok = graphiti_service is not None and graphiti_service.is_initialized
    
    return {
        "status": "healthy" if graphiti_ok else "degraded",
        "graphiti_initialized": graphiti_ok,
        "services": {
            "graphiti": "ok" if graphiti_ok else "not_initialized"
        }
    }


# ============== GRAPH VERIFICATION ENDPOINTS ==============

@router.get("/verify/structure")
async def verify_graph_structure(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """
    Analyze and verify the graph structure.
    Requires authentication.
    
    Returns detailed breakdown of entity types, edge types, and connectivity
    to verify that custom Pydantic relationships are working correctly.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        analysis = await graphiti_service.analyze_graph_structure()
        return analysis
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error analyzing graph structure: {str(e)}"
        )


@router.get("/verify/paper-relationships")
async def verify_paper_relationships(
    request: Request,
    paper_title: Optional[str] = None,
    current_user: dict = Depends(get_current_user)
):
    """
    Verify that a specific paper has all expected relationships.
    Requires authentication.
    
    Shows connections to authors, institutions, topics, SDGs, etc.
    to verify custom entity types are working.
    
    Args:
        paper_title: Optional paper title to inspect. If None, inspects first paper.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        verification = await graphiti_service.verify_paper_relationships(paper_title)
        return verification
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error verifying paper relationships: {str(e)}"
        )


@router.get("/verify/topics")
async def verify_topic_hierarchy(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """
    Get sample topics and their hierarchies.
    Requires authentication.
    
    Verifies that the OpenAlex topic hierarchy (domain → field → subfield → topic)
    is properly represented in the graph.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        topics = await graphiti_service.get_topic_hierarchy_sample()
        return {
            "topics": topics,
            "total": len(topics)
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error getting topic hierarchy: {str(e)}"
        )


@router.get("/verify/entity-types")
async def get_entity_types_info(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """
    Get information about custom entity types configured in the system.
    Requires authentication.
    
    Shows the Pydantic models defined for Topic, Paper, Author, etc.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        info = graphiti_service.get_entity_types_info()
        return info
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error getting entity types: {str(e)}"
        )


@router.get("/verify/relationships-raw")
async def get_raw_relationships(
    request: Request,
    limit: int = 50,
    current_user: dict = Depends(get_current_user)
):
    """
    Get raw relationships from the graph to see what Graphiti actually created.
    Requires authentication.
    
    Shows the actual edge names and entity connections without categorization.
    Useful for debugging and verifying that relationships are being created.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    limit = max(1, min(200, int(limit)))
    
    try:
        if not graphiti_service.driver:
            raise HTTPException(status_code=503, detail="Database driver not available")
        
        # Get raw relationships from papers to entities using parameterized query
        query = """
            MATCH (paper:Episodic)-[r:RELATES_TO]->(entity:Entity)
            WHERE paper.group_id = $group_id
            RETURN 
                paper.name as paper_title,
                type(r) as edge_type,
                r.name as edge_name,
                r.fact as fact,
                entity.name as entity_name
            ORDER BY paper.name
            LIMIT $limit
        """
        
        records, _, _ = await graphiti_service.driver.execute_query(
            query,
            parameters={"group_id": "research_papers", "limit": limit}
        )
        
        relationships = []
        for record in records or []:
            relationships.append({
                "paper": record.get("paper_title", "")[:80],
                "edge_type": record.get("edge_type", ""),
                "edge_name": record.get("edge_name", ""),
                "entity": record.get("entity_name", ""),
                "fact": record.get("fact", "")[:100] if record.get("fact") else None
            })
        
        # Group by edge name for summary
        edge_name_counts = {}
        for rel in relationships:
            edge_name = rel["edge_name"]
            if edge_name:
                edge_name_counts[edge_name] = edge_name_counts.get(edge_name, 0) + 1
        
        return {
            "relationships": relationships,
            "total": len(relationships),
            "edge_name_summary": dict(sorted(edge_name_counts.items(), key=lambda x: x[1], reverse=True))
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error getting raw relationships: {str(e)}"
        )
