"""
Ingestion API endpoints for research papers and website content.

Provides endpoints for:
- Scanning and ingesting research papers from OpenAlex
- Crawling and ingesting web pages from Teagasc website
- Detecting new and modified content
- Background task management
"""

from fastapi import APIRouter, Request, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field, field_validator
from typing import Optional, List
from urllib.parse import urlparse
import uuid

from middleware.rate_limiter import limiter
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
    paper_ids: list[str]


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
        description="Content types to crawl (news, publications, event, page, tresearch, daily, etc.). If None, uses: news, publications, event, page, tresearch"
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


# Store for tracking background tasks
ingest_tasks: dict[str, IngestStatus] = {}


# ============== OpenAlex Endpoints ==============

@router.get("/openalex/scan")
@limiter.limit("5/minute")
async def scan_openalex_papers(
    request: Request,
    page: int = 1,
    per_page: int = 25,
    check_existing: bool = False
):
    """
    Scan OpenAlex for Teagasc research papers.
    Rate limited to 5 requests per minute.
    
    Args:
        page: Page number (1-indexed)
        per_page: Number of papers per page (1-200)
        check_existing: If true, mark papers already in database
        
    Returns:
        List of papers with metadata and ingestion status
    """
    # Validate per_page
    per_page = max(1, min(200, per_page))
    
    try:
        openalex_service = OpenAlexService()
        papers = await openalex_service.fetch_teagasc_papers(
            page=page,
            per_page=per_page
        )
        
        # If check_existing is true, mark papers already in database
        existing_ids = set()
        if check_existing:
            graphiti_service: GraphitiService = request.app.state.graphiti
            if graphiti_service and graphiti_service.is_initialized:
                existing_ids = await graphiti_service.get_ingested_paper_ids()
        
        # Add ingested status to each paper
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
    per_page: int = 50
):
    """
    Get papers from OpenAlex that are not yet in the database.
    
    This endpoint fetches papers from OpenAlex and filters out those
    already ingested, returning only new papers.
    
    Args:
        per_page: Number of papers to check (1-200)
        
    Returns:
        List of new papers not yet in database with count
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
        
        # Get total count available
        total_available = await openalex_service.get_total_papers_count()
        
        # Fetch papers from API
        papers = await openalex_service.fetch_teagasc_papers(
            page=1,
            per_page=per_page
        )
        
        # Find new papers not in database
        new_papers = await graphiti_service.find_new_papers(papers)
        
        # Get count of papers in database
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
async def get_openalex_stats(request: Request):
    """
    Get statistics about OpenAlex papers vs database.
    
    Returns:
        Stats including total available, total ingested, etc.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        openalex_service = OpenAlexService()
        
        # Get total available from OpenAlex
        total_available = await openalex_service.get_total_papers_count()
        
        # Get count in database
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
@limiter.limit("2/minute")
async def ingest_openalex_papers(
    request: Request,
    ingest_request: OpenAlexIngestRequest,
    background_tasks: BackgroundTasks
):
    """
    Ingest selected papers from OpenAlex into the knowledge graph.
    Rate limited to 2 requests per minute.
    
    Uses custom entity types for structured extraction of authors,
    institutions, and topics.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    import uuid
    task_id = str(uuid.uuid4())
    
    ingest_tasks[task_id] = IngestStatus(
        task_id=task_id,
        status="pending",
        progress=0,
        total=len(ingest_request.paper_ids),
        message="Starting ingestion..."
    )
    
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
    try:
        ingest_tasks[task_id].status = "running"
        openalex_service = OpenAlexService()
        
        ingested = []
        failed = []
        
        for i, paper_id in enumerate(paper_ids):
            try:
                # Fetch full paper details
                paper = await openalex_service.fetch_paper_details(paper_id)
                
                # Ingest into Graphiti with custom entity types
                await graphiti_service.ingest_research_paper(paper)
                
                ingested.append({
                    "id": paper_id,
                    "title": paper.get("title", "Unknown")[:50]
                })
                
                ingest_tasks[task_id].progress = i + 1
                ingest_tasks[task_id].message = f"Ingested: {paper.get('title', 'Unknown')[:50]}"
            except Exception as e:
                failed.append({
                    "id": paper_id,
                    "error": str(e)[:100]
                })
                ingest_tasks[task_id].message = f"Error with paper {paper_id}: {str(e)[:50]}"
        
        ingest_tasks[task_id].status = "completed"
        ingest_tasks[task_id].message = f"Completed: {len(ingested)} ingested, {len(failed)} failed"
        ingest_tasks[task_id].details = {
            "ingested": ingested,
            "failed": failed,
            "total_ingested": len(ingested),
            "total_failed": len(failed)
        }
    except Exception as e:
        ingest_tasks[task_id].status = "failed"
        ingest_tasks[task_id].message = f"Ingestion failed: {str(e)}"


# ============== Tavily Website Crawler Endpoints ==============

@router.get("/tavily/map")
async def map_teagasc_website(max_urls: int = 500, include_pdfs: bool = True):
    """
    Map the Teagasc website to discover all available URLs.
    Returns a list of all discoverable pages and PDFs.
    """
    max_urls = max(10, min(5000, max_urls))
    
    try:
        tavily_service = TavilyService()
        urls = await tavily_service.map_website(
            url="https://www.teagasc.ie",
            max_urls=max_urls
        )
        
        # Filter to relevant URLs (now returns dict with pages and pdfs)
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
async def get_crawled_pages(request: Request):
    """
    Get a list of all crawled pages currently in the database.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    try:
        pages = await graphiti_service.get_crawled_pages()
        return {
            "total": len(pages),
            "pages": pages
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Error getting crawled pages: {str(e)}"
        )


@router.post("/tavily/scan-changes")
@limiter.limit("1/minute")
async def scan_for_changes(
    request: Request,
    scan_request: TavilyScanRequest,
    background_tasks: BackgroundTasks
):
    """
    Scan the website and compare against database to detect changes.
    Rate limited to 1 request per minute.
    Returns new, updated, and unchanged pages.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    import uuid
    task_id = str(uuid.uuid4())
    
    ingest_tasks[task_id] = IngestStatus(
        task_id=task_id,
        status="pending",
        progress=0,
        total=0,
        message="Starting change scan..."
    )
    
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
    """Background task for scanning changes (pages and PDFs)."""
    try:
        ingest_tasks[task_id].status = "running"
        ingest_tasks[task_id].message = "Mapping website..."
        
        tavily_service = TavilyService()
        
        # Crawl the website
        def progress_callback(stage, progress, total, message):
            ingest_tasks[task_id].progress = progress
            ingest_tasks[task_id].total = total
            ingest_tasks[task_id].message = message
        
        result = await tavily_service.crawl_website_full(
            url="https://www.teagasc.ie",
            max_urls=max_pages,
            include_pdfs=include_pdfs,
            max_pdfs=max_pdfs,
            progress_callback=progress_callback
        )
        
        pages = result.get("pages", [])
        
        ingest_tasks[task_id].message = "Comparing against database..."
        
        # Compare with database
        changes = await graphiti_service.check_for_changes(pages)
        
        ingest_tasks[task_id].status = "completed"
        ingest_tasks[task_id].message = (
            f"Scan complete: {changes['summary']['new_count']} new, "
            f"{changes['summary']['updated_count']} updated, "
            f"{changes['summary']['unchanged_count']} unchanged"
        )
        ingest_tasks[task_id].details = {
            "new": [{"url": p["url"], "title": p["title"], "type": p.get("type", "html")} for p in changes["new"]],
            "updated": [{"url": p["url"], "title": p["title"], "type": p.get("type", "html")} for p in changes["updated"]],
            "unchanged_count": changes["summary"]["unchanged_count"],
            "total_in_database": changes["summary"]["total_in_database"],
            "pages_scanned": result.get("total_pages_extracted", 0),
            "pdfs_scanned": result.get("total_pdfs_extracted", 0)
        }
        
    except Exception as e:
        ingest_tasks[task_id].status = "failed"
        ingest_tasks[task_id].message = f"Scan failed: {str(e)}"
        print(f"Change scan failed: {e}")
        import traceback
        traceback.print_exc()


@router.post("/tavily/crawl")
@limiter.limit("1/minute")
async def start_tavily_crawl(
    request: Request,
    crawl_request: TavilyCrawlRequest,
    background_tasks: BackgroundTasks
):
    """
    Start a full crawl of teagasc.ie using Tavily Map + Extract APIs.
    Rate limited to 1 request per minute.
    This will discover all pages and extract their content.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    import uuid
    task_id = str(uuid.uuid4())
    
    ingest_tasks[task_id] = IngestStatus(
        task_id=task_id,
        status="pending",
        progress=0,
        total=crawl_request.max_pages,
        message="Starting crawl..."
    )
    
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
    """Background task for crawling and ingesting website (pages and PDFs)."""
    try:
        ingest_tasks[task_id].status = "running"
        tavily_service = TavilyService()
        
        crawled_pages = []
        
        # Progress callback
        def progress_callback(stage, progress, total, message):
            ingest_tasks[task_id].progress = progress
            ingest_tasks[task_id].total = total
            ingest_tasks[task_id].message = message
        
        # Crawl the website (pages + PDFs)
        ingest_tasks[task_id].message = "Discovering pages and PDFs..."
        result = await tavily_service.crawl_website_full(
            url="https://www.teagasc.ie",
            max_urls=max_pages,
            include_pdfs=include_pdfs,
            max_pdfs=max_pdfs,
            progress_callback=progress_callback
        )
        
        pages = result.get("pages", [])
        
        if not pages:
            ingest_tasks[task_id].status = "completed"
            ingest_tasks[task_id].message = "No pages found to ingest"
            return
        
        # Check for changes
        ingest_tasks[task_id].message = "Checking for new/updated pages..."
        changes = await graphiti_service.check_for_changes(pages)
        
        # Only ingest new and updated pages
        pages_to_ingest = changes["new"] + changes["updated"]
        
        if not pages_to_ingest:
            ingest_tasks[task_id].status = "completed"
            ingest_tasks[task_id].message = f"No new or updated pages. {changes['summary']['unchanged_count']} pages unchanged."
            ingest_tasks[task_id].details = {
                "crawled": len(pages),
                "new": 0,
                "updated": 0,
                "unchanged": changes["summary"]["unchanged_count"]
            }
            return
        
        ingest_tasks[task_id].total = len(pages_to_ingest)
        ingest_tasks[task_id].message = f"Ingesting {len(pages_to_ingest)} pages..."
        
        # Ingest pages
        ingested_count = 0
        for i, page in enumerate(pages_to_ingest):
            try:
                if not page.get("content"):
                    continue
                
                # Delete old version if updating
                if page in changes["updated"]:
                    await graphiti_service.delete_page_by_url(page["url"])
                
                # Ingest page with custom entity types
                await graphiti_service.ingest_website_page(page)
                ingested_count += 1
                crawled_pages.append({
                    "url": page["url"],
                    "title": page["title"],
                    "type": page.get("type", "html"),
                    "status": "updated" if page in changes["updated"] else "new"
                })
                
                ingest_tasks[task_id].progress = i + 1
                ingest_tasks[task_id].message = f"Ingested ({ingested_count}): {page.get('title', 'Unknown')[:40]}"
                
            except Exception as e:
                print(f"Error ingesting page {page.get('url')}: {e}")
                ingest_tasks[task_id].message = f"Error: {str(e)[:50]}"
        
        ingest_tasks[task_id].status = "completed"
        ingest_tasks[task_id].message = (
            f"Completed! Ingested {ingested_count} items "
            f"({changes['summary']['new_count']} new, {changes['summary']['updated_count']} updated)"
        )
        ingest_tasks[task_id].details = {
            "crawled": len(pages),
            "ingested": ingested_count,
            "new": changes["summary"]["new_count"],
            "updated": changes["summary"]["updated_count"],
            "unchanged": changes["summary"]["unchanged_count"],
            "pages_extracted": result.get("total_pages_extracted", 0),
            "pdfs_extracted": result.get("total_pdfs_extracted", 0),
            "pages": crawled_pages
        }
        
    except Exception as e:
        ingest_tasks[task_id].status = "failed"
        ingest_tasks[task_id].message = f"Crawl failed: {str(e)}"
        print(f"Crawl task failed: {e}")
        import traceback
        traceback.print_exc()


@router.post("/tavily/ingest-urls")
@limiter.limit("2/minute")
async def ingest_specific_urls(
    request: Request,
    ingest_request: TavilyIngestRequest,
    background_tasks: BackgroundTasks
):
    """
    Ingest specific URLs into the knowledge graph.
    Rate limited to 2 requests per minute.
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    import uuid
    task_id = str(uuid.uuid4())
    
    ingest_tasks[task_id] = IngestStatus(
        task_id=task_id,
        status="pending",
        progress=0,
        total=len(ingest_request.urls),
        message="Starting URL ingestion..."
    )
    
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
    try:
        ingest_tasks[task_id].status = "running"
        tavily_service = TavilyService()
        
        ingested = []
        
        for i, url in enumerate(urls):
            try:
                # Extract page content
                ingest_tasks[task_id].message = f"Extracting: {url[:50]}..."
                page = await tavily_service.extract_page(url)
                
                if not page.get("content"):
                    ingest_tasks[task_id].message = f"No content found: {url[:50]}"
                    continue
                
                # Ingest into Graphiti with custom entity types
                await graphiti_service.ingest_website_page(page)
                ingested.append({"url": url, "title": page.get("title", "")})
                
                ingest_tasks[task_id].progress = i + 1
                ingest_tasks[task_id].message = f"Ingested: {page.get('title', 'Unknown')[:40]}"
                
            except Exception as e:
                print(f"Error with URL {url}: {e}")
                ingest_tasks[task_id].message = f"Error with {url[:30]}: {str(e)[:30]}"
        
        ingest_tasks[task_id].status = "completed"
        ingest_tasks[task_id].message = f"Completed! Ingested {len(ingested)} of {len(urls)} URLs"
        ingest_tasks[task_id].details = {"ingested": ingested}
        
    except Exception as e:
        ingest_tasks[task_id].status = "failed"
        ingest_tasks[task_id].message = f"Ingestion failed: {str(e)}"


@router.post("/tavily/crawl-sitemap")
@limiter.limit("1/minute")
async def start_sitemap_crawl(
    request: Request,
    crawl_request: TavilySitemapCrawlRequest,
    background_tasks: BackgroundTasks
):
    """
    Start a comprehensive crawl of Teagasc.ie using their sitemap.
    Rate limited to 1 request per minute.
    
    This endpoint:
    1. Fetches URLs from the Teagasc sitemap (filtered by content type)
    2. Extracts content from each page
    3. Extracts topics using OpenAI
    4. Matches topics to OpenAlex research topics
    5. Optionally ingests into the knowledge graph
    
    Content types available from the Teagasc sitemap:
    - news: News articles
    - publications: Research publications
    - event: Upcoming events
    - page: Static informational pages
    - tresearch: TResearch journal articles
    - daily: Daily updates
    - post: Blog posts
    - staffdirectory: Staff profiles
    
    The crawled content will be linked to existing research paper topics in the graph.
    
    Example:
        POST /api/ingest/tavily/crawl-sitemap
        {
            "content_types": ["news", "publications", "event"],
            "max_pages": 300,
            "extract_topics": true,
            "ingest_to_graph": true
        }
    """
    graphiti_service: GraphitiService = request.app.state.graphiti
    
    if not graphiti_service or not graphiti_service.is_initialized:
        raise HTTPException(
            status_code=503,
            detail="Knowledge graph service not available"
        )
    
    # Create task
    task_id = str(uuid.uuid4())
    ingest_tasks[task_id] = IngestStatus(
        task_id=task_id,
        status="pending",
        progress=0,
        total=crawl_request.max_pages,
        message="Queued sitemap crawl..."
    )
    
    # Start background task
    background_tasks.add_task(
        _crawl_sitemap_task,
        task_id,
        crawl_request.content_types,
        crawl_request.max_pages,
        crawl_request.extract_topics,
        crawl_request.ingest_to_graph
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
    ingest_to_graph: bool
):
    """Background task for sitemap-based crawling with topic extraction and ingestion."""
    try:
        from main import app
        graphiti_service: GraphitiService = app.state.graphiti
        tavily_service = TavilyService()
        
        ingest_tasks[task_id].status = "running"
        ingest_tasks[task_id].message = "Fetching sitemap URLs..."
        
        # Progress callback
        def progress_callback(stage: str, current: int, total: int, message: str):
            if task_id in ingest_tasks:
                ingest_tasks[task_id].progress = current
                ingest_tasks[task_id].total = total if total > 0 else max_pages
                ingest_tasks[task_id].message = message
        
        # Crawl from sitemap with topic extraction
        result = await tavily_service.crawl_from_sitemap(
            sitemap_url="https://teagasc.ie/sitemap_index.xml",
            include_types=content_types,
            max_pages=max_pages,
            extract_topics=extract_topics,
            progress_callback=progress_callback
        )
        
        pages = result.get("pages", [])
        
        # Ingest to graph if requested
        if ingest_to_graph and pages:
            ingest_tasks[task_id].message = "Ingesting pages into knowledge graph..."
            ingested_pages = []
            
            for i, page in enumerate(pages):
                try:
                    await graphiti_service.ingest_website_page(page)
                    ingested_pages.append({
                        "url": page.get("url"),
                        "title": page.get("title"),
                        "topics": page.get("extracted_topics", []),
                        "matched_topics": len(page.get("matched_topic_ids", []))
                    })
                    
                    ingest_tasks[task_id].progress = i + 1
                    ingest_tasks[task_id].message = f"Ingested: {page.get('title', 'Unknown')[:50]}"
                    
                except Exception as e:
                    print(f"[SITEMAP] Error ingesting page {page.get('url')}: {e}")
                    continue
            
            result["ingested_pages"] = ingested_pages
            result["total_ingested"] = len(ingested_pages)
        
        # Complete task
        ingest_tasks[task_id].status = "completed"
        ingest_tasks[task_id].progress = len(pages)
        ingest_tasks[task_id].total = len(pages)
        ingest_tasks[task_id].message = (
            f"Completed! Crawled {len(pages)} pages. "
            + (f"Ingested {result.get('total_ingested', 0)} into graph." if ingest_to_graph else "")
        )
        ingest_tasks[task_id].details = {
            "source": "sitemap",
            "content_types": content_types or ["news", "publications", "event", "page", "tresearch"],
            "total_extracted": len(pages),
            "total_ingested": result.get("total_ingested", 0) if ingest_to_graph else 0,
            "topics_extracted": extract_topics,
            "sample_pages": ingested_pages[:10] if ingest_to_graph and pages else pages[:10]
        }
        
    except Exception as e:
        ingest_tasks[task_id].status = "failed"
        ingest_tasks[task_id].message = f"Sitemap crawl failed: {str(e)}"
        print(f"[SITEMAP] Crawl task failed: {e}")
        import traceback
        traceback.print_exc()


@router.delete("/tavily/page")
async def delete_crawled_page(request: Request, url: str):
    """
    Delete a crawled page from the database by URL.
    """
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
async def get_ingest_status(task_id: str):
    """Get the status of an ingestion task."""
    if task_id not in ingest_tasks:
        raise HTTPException(
            status_code=404,
            detail=f"Task {task_id} not found"
        )
    
    return ingest_tasks[task_id]


@router.get("/tasks")
async def list_ingest_tasks():
    """List all ingestion tasks."""
    return {"tasks": list(ingest_tasks.values())}


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: str):
    """Delete a completed task from the task list."""
    if task_id not in ingest_tasks:
        raise HTTPException(
            status_code=404,
            detail=f"Task {task_id} not found"
        )
    
    task = ingest_tasks[task_id]
    if task.status == "running":
        raise HTTPException(
            status_code=400,
            detail="Cannot delete a running task"
        )
    
    del ingest_tasks[task_id]
    return {"message": f"Task {task_id} deleted"}


@router.delete("/tasks")
async def clear_completed_tasks():
    """Clear all completed/failed tasks."""
    to_delete = [
        task_id for task_id, task in ingest_tasks.items()
        if task.status in ["completed", "failed"]
    ]
    
    for task_id in to_delete:
        del ingest_tasks[task_id]
    
    return {"message": f"Cleared {len(to_delete)} tasks"}
