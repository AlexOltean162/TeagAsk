"""
Ingestion API endpoints for research papers and website content.

Admin-only endpoints that require Azure AD authentication:
- Scanning and ingesting research papers from OpenAlex
- Crawling and ingesting web pages from Teagasc website
- Detecting new and modified content
- Background task management
"""

import sys
import os
import uuid

# Add parent backend to path for service imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'backend'))

from fastapi import APIRouter, Request, HTTPException, BackgroundTasks, Depends
from pydantic import BaseModel, Field, field_validator
from typing import Optional, List
from urllib.parse import urlparse

from middleware.azure_ad_auth import get_current_user
from services.task_store import get_task_store, TaskStore
from services.graphiti_service import GraphitiService
from services.openalex_service import OpenAlexService
from services.tavily_service import TavilyService

router = APIRouter()

# Allowed domains for URL ingestion (security: prevent SSRF)
ALLOWED_DOMAINS = {"teagasc.ie", "www.teagasc.ie"}


def validate_url(url: str) -> bool:
    """Validate that a URL is from an allowed domain and uses http/https."""
    try:
        parsed = urlparse(url)
        return (
            parsed.scheme in ("http", "https") and 
            parsed.netloc.lower() in ALLOWED_DOMAINS
        )
    except Exception:
        return False


# ============== REQUEST MODELS ==============

class OpenAlexScanRequest(BaseModel):
    """Request model for OpenAlex scan."""
    page: int = 1
    per_page: int = Field(default=25, ge=1, le=200, description="Papers per page (1-200)")


class OpenAlexIngestRequest(BaseModel):
    """Request model for ingesting specific papers."""
    paper_ids: list[str] = Field(..., min_length=1, max_length=50)


class TavilyCrawlRequest(BaseModel):
    """Request model for Tavily crawl."""
    max_pages: int = Field(default=100, ge=10, le=1000, description="Max HTML pages (10-1000)")
    include_pdfs: bool = True
    max_pdfs: int = Field(default=50, ge=0, le=500, description="Max PDFs (0-500)")


class TavilyMapRequest(BaseModel):
    """Request model for mapping the website."""
    max_urls: int = Field(default=500, ge=10, le=5000)


class TavilyIngestRequest(BaseModel):
    """Request model for ingesting specific URLs."""
    urls: list[str] = Field(..., min_length=1, max_length=50, description="URLs to ingest (max 50)")
    
    @field_validator('urls')
    @classmethod
    def validate_urls(cls, urls: list[str]) -> list[str]:
        """Validate all URLs are from allowed domains."""
        for url in urls:
            if not validate_url(url):
                raise ValueError(f"URL not allowed: {url}. Only teagasc.ie URLs are permitted.")
        return urls


class TavilyScanRequest(BaseModel):
    """Request model for scanning changes."""
    max_pages: int = Field(default=200, ge=10, le=1000)
    include_pdfs: bool = True
    max_pdfs: int = Field(default=50, ge=0, le=500)


class TavilySitemapCrawlRequest(BaseModel):
    """Request model for sitemap-based crawl with topic extraction."""
    content_types: Optional[List[str]] = Field(
        default=None,
        description="Content types to crawl (news, publications, event, page, tresearch, daily, etc.)."
    )
    max_pages: int = Field(default=500, ge=10, le=2000, description="Max pages to crawl (10-2000)")
    extract_topics: bool = Field(default=True, description="Extract topics and match to OpenAlex")
    ingest_to_graph: bool = Field(default=True, description="Ingest crawled pages into knowledge graph")


class IngestStatus(BaseModel):
    """Ingestion status model."""
    task_id: str
    status: str  # "pending", "running", "completed", "failed"
    progress: int
    total: int
    message: str
    details: Optional[dict] = None


# ============== OpenAlex Endpoints ==============

@router.get("/openalex/scan")
async def scan_openalex_papers(
    request: Request,
    page: int = 1,
    per_page: int = 25,
    check_existing: bool = False,
    current_user: dict = Depends(get_current_user)
):
    """
    Scan OpenAlex for Teagasc research papers.
    Requires authentication.
    
    Args:
        page: Page number (1-indexed)
        per_page: Number of papers per page (1-200)
        check_existing: If true, mark papers already in database
        
    Returns:
        List of papers with metadata and ingestion status
    """
    per_page = max(1, min(200, per_page))
    
    try:
        openalex_service = OpenAlexService()
        papers = await openalex_service.fetch_teagasc_papers(
            page=page,
            per_page=per_page
        )
        
        existing_ids = set()
        if check_existing:
            graphiti_service: GraphitiService = request.app.state.graphiti
            if graphiti_service and graphiti_service.is_initialized:
                existing_ids = await graphiti_service.get_ingested_paper_ids()
        
        for paper in papers:
            paper["is_ingested"] = paper.get("id", "") in existing_ids
        
        return {
            "papers": papers,
            "page": page,
            "per_page": per_page,
            "total_returned": len(papers),
            "existing_count": len([p for p in papers if p.get("is_ingested", False)])
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error scanning OpenAlex: {str(e)}"
        )


@router.get("/openalex/new-papers")
async def get_new_papers(
    request: Request,
    per_page: int = 50,
    current_user: dict = Depends(get_current_user)
):
    """
    Get papers from OpenAlex that are not yet in the database.
    Requires authentication.
    """
    per_page = max(1, min(200, per_page))
    
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        openalex_service = OpenAlexService()
        total_available = await openalex_service.get_total_papers_count()
        papers = await openalex_service.fetch_teagasc_papers(page=1, per_page=per_page)
        new_papers = await graphiti_service.find_new_papers(papers)
        existing_ids = await graphiti_service.get_ingested_paper_ids()
        
        return {
            "new_papers": new_papers,
            "new_count": len(new_papers),
            "checked_count": len(papers),
            "total_available": total_available,
            "total_in_database": len(existing_ids),
            "message": f"Found {len(new_papers)} new papers out of {len(papers)} checked"
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error checking for new papers: {str(e)}"
        )


@router.get("/openalex/stats")
async def get_openalex_stats(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """
    Get statistics about OpenAlex papers vs database.
    Requires authentication.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        openalex_service = OpenAlexService()
        total_available = await openalex_service.get_total_papers_count()
        existing_ids = await graphiti_service.get_ingested_paper_ids()
        
        return {
            "total_available": total_available,
            "total_ingested": len(existing_ids),
            "remaining": total_available - len(existing_ids),
            "percent_complete": round((len(existing_ids) / total_available * 100), 1) if total_available > 0 else 0
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error getting stats: {str(e)}"
        )


@router.post("/openalex/ingest")
async def ingest_openalex_papers(
    request: Request,
    ingest_request: OpenAlexIngestRequest,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(get_current_user)
):
    """
    Ingest selected papers from OpenAlex into the knowledge graph.
    Requires authentication.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    task_id = str(uuid.uuid4())
    task_store = await get_task_store()
    
    await task_store.save_task(task_id, {
        "task_id": task_id,
        "status": "pending",
        "progress": 0,
        "total": len(ingest_request.paper_ids),
        "message": "Starting ingestion...",
        "user": current_user.get("email"),
    })
    
    background_tasks.add_task(
        _ingest_papers_task,
        task_id,
        ingest_request.paper_ids,
        graphiti_service
    )
    
    return {"task_id": task_id, "message": "Ingestion started"}


async def _ingest_papers_task(
    task_id: str,
    paper_ids: list[str],
    graphiti_service: GraphitiService
):
    """Background task for ingesting papers."""
    task_store = await get_task_store()
    
    try:
        await task_store.save_task(task_id, {
            "status": "running",
            "progress": 0,
            "total": len(paper_ids),
            "message": "Fetching paper details..."
        })
        
        openalex_service = OpenAlexService()
        
        ingested = []
        failed = []
        
        for i, paper_id in enumerate(paper_ids):
            try:
                paper = await openalex_service.fetch_paper_details(paper_id)
                await graphiti_service.ingest_research_paper(paper)
                
                ingested.append({
                    "id": paper_id,
                    "title": paper.get("title", "Unknown")[:50]
                })
                
                await task_store.update_task_progress(
                    task_id, i + 1, len(paper_ids),
                    f"Ingested: {paper.get('title', 'Unknown')[:50]}"
                )
            except Exception as e:
                failed.append({"id": paper_id, "error": str(e)[:100]})
        
        await task_store.mark_task_completed(task_id, {
            "ingested": ingested,
            "failed": failed,
            "total_ingested": len(ingested),
            "total_failed": len(failed)
        })
    except Exception as e:
        await task_store.mark_task_failed(task_id, str(e))


# ============== Tavily Website Crawler Endpoints ==============

@router.get("/tavily/map")
async def map_teagasc_website(
    max_urls: int = 500,
    include_pdfs: bool = True,
    current_user: dict = Depends(get_current_user)
):
    """
    Map the Teagasc website to discover all available URLs.
    Requires authentication.
    """
    max_urls = max(10, min(5000, max_urls))
    
    try:
        tavily_service = TavilyService()
        urls = await tavily_service.map_website(
            url="https://www.teagasc.ie",
            max_urls=max_urls
        )
        
        filtered = tavily_service._filter_urls(urls, max_urls, include_pdfs=include_pdfs)
        
        return {
            "total_discovered": len(urls),
            "total_pages": len(filtered["pages"]),
            "total_pdfs": len(filtered["pdfs"]),
            "pages": filtered["pages"],
            "pdfs": filtered["pdfs"]
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error mapping website: {str(e)}"
        )


@router.get("/tavily/pages")
async def get_crawled_pages(
    request: Request,
    current_user: dict = Depends(get_current_user)
):
    """
    Get a list of all crawled pages currently in the database.
    Requires authentication.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        pages = await graphiti_service.get_crawled_pages()
        return {"total": len(pages), "pages": pages}
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error getting crawled pages: {str(e)}"
        )


@router.post("/tavily/scan-changes")
async def scan_for_changes(
    request: Request,
    scan_request: TavilyScanRequest,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(get_current_user)
):
    """
    Scan the website and compare against database to detect changes.
    Requires authentication.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    task_id = str(uuid.uuid4())
    task_store = await get_task_store()
    
    await task_store.save_task(task_id, {
        "task_id": task_id,
        "status": "pending",
        "progress": 0,
        "total": 0,
        "message": "Starting change scan...",
        "user": current_user.get("email"),
    })
    
    background_tasks.add_task(
        _scan_changes_task,
        task_id,
        scan_request.max_pages,
        scan_request.include_pdfs,
        scan_request.max_pdfs,
        graphiti_service
    )
    
    return {"task_id": task_id, "message": "Change scan started"}


async def _scan_changes_task(
    task_id: str,
    max_pages: int,
    include_pdfs: bool,
    max_pdfs: int,
    graphiti_service: GraphitiService
):
    """Background task for scanning changes."""
    task_store = await get_task_store()
    
    try:
        await task_store.save_task(task_id, {
            "status": "running",
            "progress": 0,
            "total": 0,
            "message": "Mapping website..."
        })
        
        tavily_service = TavilyService()
        
        async def progress_callback(stage, progress, total, message):
            await task_store.update_task_progress(task_id, progress, total, message)
        
        result = await tavily_service.crawl_website_full(
            url="https://www.teagasc.ie",
            max_urls=max_pages,
            include_pdfs=include_pdfs,
            max_pdfs=max_pdfs,
            progress_callback=None  # Will update progress differently for async
        )
        
        pages = result.get("pages", [])
        changes = await graphiti_service.check_for_changes(pages)
        
        await task_store.mark_task_completed(task_id, {
            "new": [{"url": p["url"], "title": p["title"]} for p in changes["new"]],
            "updated": [{"url": p["url"], "title": p["title"]} for p in changes["updated"]],
            "unchanged_count": changes["summary"]["unchanged_count"],
            "total_in_database": changes["summary"]["total_in_database"],
        })
    except Exception as e:
        await task_store.mark_task_failed(task_id, str(e))


@router.post("/tavily/crawl")
async def start_tavily_crawl(
    request: Request,
    crawl_request: TavilyCrawlRequest,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(get_current_user)
):
    """
    Start a full crawl of teagasc.ie using Tavily Map + Extract APIs.
    Requires authentication.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    task_id = str(uuid.uuid4())
    task_store = await get_task_store()
    
    await task_store.save_task(task_id, {
        "task_id": task_id,
        "status": "pending",
        "progress": 0,
        "total": crawl_request.max_pages,
        "message": "Starting crawl...",
        "user": current_user.get("email"),
    })
    
    background_tasks.add_task(
        _crawl_website_task,
        task_id,
        crawl_request.max_pages,
        crawl_request.include_pdfs,
        crawl_request.max_pdfs,
        graphiti_service
    )
    
    return {"task_id": task_id, "message": "Crawl started"}


async def _crawl_website_task(
    task_id: str,
    max_pages: int,
    include_pdfs: bool,
    max_pdfs: int,
    graphiti_service: GraphitiService
):
    """Background task for crawling and ingesting website."""
    task_store = await get_task_store()
    
    try:
        await task_store.save_task(task_id, {
            "status": "running",
            "progress": 0,
            "total": max_pages,
            "message": "Discovering pages..."
        })
        
        tavily_service = TavilyService()
        
        result = await tavily_service.crawl_website_full(
            url="https://www.teagasc.ie",
            max_urls=max_pages,
            include_pdfs=include_pdfs,
            max_pdfs=max_pdfs,
            progress_callback=None
        )
        
        pages = result.get("pages", [])
        
        if not pages:
            await task_store.mark_task_completed(task_id, {
                "crawled": 0,
                "ingested": 0,
                "message": "No pages found to ingest"
            })
            return
        
        changes = await graphiti_service.check_for_changes(pages)
        pages_to_ingest = changes["new"] + changes["updated"]
        
        if not pages_to_ingest:
            await task_store.mark_task_completed(task_id, {
                "crawled": len(pages),
                "new": 0,
                "updated": 0,
                "unchanged": changes["summary"]["unchanged_count"]
            })
            return
        
        ingested_count = 0
        crawled_pages = []
        
        for i, page in enumerate(pages_to_ingest):
            try:
                if not page.get("content"):
                    continue
                
                if page in changes["updated"]:
                    await graphiti_service.delete_page_by_url(page["url"])
                
                await graphiti_service.ingest_website_page(page)
                ingested_count += 1
                crawled_pages.append({
                    "url": page["url"],
                    "title": page["title"],
                    "status": "updated" if page in changes["updated"] else "new"
                })
                
                await task_store.update_task_progress(
                    task_id, i + 1, len(pages_to_ingest),
                    f"Ingested: {page.get('title', 'Unknown')[:40]}"
                )
            except Exception as e:
                continue
        
        await task_store.mark_task_completed(task_id, {
            "crawled": len(pages),
            "ingested": ingested_count,
            "new": changes["summary"]["new_count"],
            "updated": changes["summary"]["updated_count"],
            "unchanged": changes["summary"]["unchanged_count"],
            "pages": crawled_pages
        })
    except Exception as e:
        await task_store.mark_task_failed(task_id, str(e))


@router.post("/tavily/ingest-urls")
async def ingest_specific_urls(
    request: Request,
    ingest_request: TavilyIngestRequest,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(get_current_user)
):
    """
    Ingest specific URLs into the knowledge graph.
    Requires authentication.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    task_id = str(uuid.uuid4())
    task_store = await get_task_store()
    
    await task_store.save_task(task_id, {
        "task_id": task_id,
        "status": "pending",
        "progress": 0,
        "total": len(ingest_request.urls),
        "message": "Starting URL ingestion...",
        "user": current_user.get("email"),
    })
    
    background_tasks.add_task(
        _ingest_urls_task,
        task_id,
        ingest_request.urls,
        graphiti_service
    )
    
    return {"task_id": task_id, "message": "URL ingestion started"}


async def _ingest_urls_task(
    task_id: str,
    urls: list[str],
    graphiti_service: GraphitiService
):
    """Background task for ingesting specific URLs."""
    task_store = await get_task_store()
    
    try:
        await task_store.save_task(task_id, {
            "status": "running",
            "progress": 0,
            "total": len(urls),
            "message": "Extracting content..."
        })
        
        tavily_service = TavilyService()
        ingested = []
        
        for i, url in enumerate(urls):
            try:
                page = await tavily_service.extract_page(url)
                
                if not page.get("content"):
                    continue
                
                await graphiti_service.ingest_website_page(page)
                ingested.append({"url": url, "title": page.get("title", "")})
                
                await task_store.update_task_progress(
                    task_id, i + 1, len(urls),
                    f"Ingested: {page.get('title', 'Unknown')[:40]}"
                )
            except Exception:
                continue
        
        await task_store.mark_task_completed(task_id, {"ingested": ingested})
    except Exception as e:
        await task_store.mark_task_failed(task_id, str(e))


@router.post("/tavily/crawl-sitemap")
async def start_sitemap_crawl(
    request: Request,
    crawl_request: TavilySitemapCrawlRequest,
    background_tasks: BackgroundTasks,
    current_user: dict = Depends(get_current_user)
):
    """
    Start a comprehensive crawl of Teagasc.ie using their sitemap.
    Requires authentication.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    task_id = str(uuid.uuid4())
    task_store = await get_task_store()
    
    await task_store.save_task(task_id, {
        "task_id": task_id,
        "status": "pending",
        "progress": 0,
        "total": crawl_request.max_pages,
        "message": "Queued sitemap crawl...",
        "user": current_user.get("email"),
    })
    
    background_tasks.add_task(
        _crawl_sitemap_task,
        task_id,
        crawl_request.content_types,
        crawl_request.max_pages,
        crawl_request.extract_topics,
        crawl_request.ingest_to_graph,
        graphiti_service
    )
    
    return {
        "task_id": task_id,
        "message": f"Sitemap crawl started for content types: {crawl_request.content_types or 'default'}",
        "content_types": crawl_request.content_types or ["news", "publications", "event", "page", "tresearch"]
    }


async def _crawl_sitemap_task(
    task_id: str,
    content_types: Optional[List[str]],
    max_pages: int,
    extract_topics: bool,
    ingest_to_graph: bool,
    graphiti_service: GraphitiService
):
    """Background task for sitemap-based crawling."""
    task_store = await get_task_store()
    
    try:
        await task_store.save_task(task_id, {
            "status": "running",
            "progress": 0,
            "total": max_pages,
            "message": "Fetching sitemap URLs..."
        })
        
        tavily_service = TavilyService()
        
        result = await tavily_service.crawl_from_sitemap(
            sitemap_url="https://teagasc.ie/sitemap_index.xml",
            include_types=content_types,
            max_pages=max_pages,
            extract_topics=extract_topics,
            progress_callback=None
        )
        
        pages = result.get("pages", [])
        ingested_pages = []
        
        if ingest_to_graph and pages:
            for i, page in enumerate(pages):
                try:
                    await graphiti_service.ingest_website_page(page)
                    ingested_pages.append({
                        "url": page.get("url"),
                        "title": page.get("title"),
                        "topics": page.get("extracted_topics", [])
                    })
                    
                    await task_store.update_task_progress(
                        task_id, i + 1, len(pages),
                        f"Ingested: {page.get('title', 'Unknown')[:50]}"
                    )
                except Exception:
                    continue
        
        await task_store.mark_task_completed(task_id, {
            "source": "sitemap",
            "content_types": content_types or ["news", "publications", "event", "page", "tresearch"],
            "total_extracted": len(pages),
            "total_ingested": len(ingested_pages) if ingest_to_graph else 0,
            "sample_pages": ingested_pages[:10] if ingest_to_graph else pages[:10]
        })
    except Exception as e:
        await task_store.mark_task_failed(task_id, str(e))


@router.delete("/tavily/page")
async def delete_crawled_page(
    request: Request,
    url: str,
    current_user: dict = Depends(get_current_user)
):
    """
    Delete a crawled page from the database by URL.
    Requires authentication.
    """
    # Validate URL is from allowed domain
    if not validate_url(url):
        raise HTTPException(
            status_code=400,
            detail=f"URL not allowed: {url}. Only teagasc.ie URLs can be deleted."
        )
    
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        await graphiti_service.delete_page_by_url(url)
        return {"message": f"Page deleted: {url}"}
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error deleting page: {str(e)}"
        )


# ============== Task Management Endpoints ==============

@router.get("/status/{task_id}")
async def get_ingest_status(
    task_id: str,
    current_user: dict = Depends(get_current_user)
):
    """Get the status of an ingestion task. Requires authentication."""
    task_store = await get_task_store()
    task = await task_store.get_task(task_id)
    
    if not task:
        raise HTTPException(
            status_code=404,
            detail=f"Task {task_id} not found"
        )
    
    return task


@router.get("/tasks")
async def list_ingest_tasks(
    current_user: dict = Depends(get_current_user)
):
    """List all ingestion tasks. Requires authentication."""
    task_store = await get_task_store()
    tasks = await task_store.list_tasks()
    
    return {
        "tasks": tasks,
        "total": len(tasks)
    }


@router.delete("/tasks/{task_id}")
async def delete_task(
    task_id: str,
    current_user: dict = Depends(get_current_user)
):
    """Delete a task from the store. Requires authentication."""
    task_store = await get_task_store()
    await task_store.delete_task(task_id)
    return {"message": f"Task {task_id} deleted"}
