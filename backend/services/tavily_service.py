import httpx
from typing import Optional, List
import asyncio
from datetime import datetime
import hashlib
import io
import re
import xml.etree.ElementTree as ET

from pypdf import PdfReader

from config import get_settings
from models import WebPage

settings = get_settings()


class TavilyService:
    """Service for crawling Teagasc website using Tavily Map and Crawl APIs."""
    
    def __init__(self):
        self.api_key = settings.tavily_api_key
        self.base_url = "https://api.tavily.com"
        # Lazy-loaded services for topic extraction
        self._openai_service = None
        self._openalex_service = None
    
    def _get_openai_service(self):
        """Lazy load OpenAI service to avoid circular imports."""
        if self._openai_service is None:
            from services.openai_service import OpenAIService
            self._openai_service = OpenAIService()
        return self._openai_service
    
    def _get_openalex_service(self):
        """Lazy load OpenAlex service to avoid circular imports."""
        if self._openalex_service is None:
            from services.openalex_service import OpenAlexService
            self._openalex_service = OpenAlexService()
        return self._openalex_service
    
    async def map_website(
        self,
        url: str = "https://www.teagasc.ie",
        max_urls: int = 5000
    ) -> list[str]:
        """
        Map the entire website structure using Tavily Map API.
        Returns all discoverable URLs from the website.
        
        Args:
            url: Base URL to map
            max_urls: Maximum number of URLs to discover
            
        Returns:
            List of discovered URLs
        """
        if not self.api_key:
            raise ValueError("Tavily API key not configured")
        
        print(f"[TAVILY] Mapping website: {url}")
        
        payload = {
            "api_key": self.api_key,
            "url": url,
            "max_depth": 10,  # Crawl depth
            "max_urls": max_urls,
            "limit": max_urls
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/map",
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=120.0  # Map can take longer
            )
            response.raise_for_status()
            data = response.json()
        
        urls = data.get("urls", [])
        print(f"[TAVILY] Discovered {len(urls)} URLs")
        return urls
    
    async def crawl_urls(
        self,
        urls: list[str],
        max_concurrent: int = 5
    ) -> list[dict]:
        """
        Crawl specific URLs and extract their content using Tavily Extract API.
        
        Args:
            urls: List of URLs to crawl
            max_concurrent: Maximum concurrent extractions
            
        Returns:
            List of page data with content
        """
        if not self.api_key:
            raise ValueError("Tavily API key not configured")
        
        pages = []
        
        # Process in batches
        batch_size = 10  # Tavily Extract supports up to 10 URLs per request
        
        for i in range(0, len(urls), batch_size):
            batch = urls[i:i + batch_size]
            
            try:
                batch_results = await self._extract_batch(batch)
                pages.extend(batch_results)
                print(f"[TAVILY] Extracted {len(pages)}/{len(urls)} pages")
                
                # Small delay between batches
                await asyncio.sleep(0.5)
            except Exception as e:
                print(f"[TAVILY] Error extracting batch: {e}")
                continue
        
        return pages
    
    async def _extract_batch(self, urls: list[str]) -> list[dict]:
        """Extract content from a batch of URLs."""
        payload = {
            "api_key": self.api_key,
            "urls": urls
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/extract",
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=60.0
            )
            response.raise_for_status()
            data = response.json()
        
        results = []
        for result in data.get("results", []):
            content = result.get("raw_content", result.get("text", ""))
            if content:  # Only include pages with content
                results.append({
                    "url": result.get("url", ""),
                    "title": result.get("title", "Untitled"),
                    "content": content,
                    "content_hash": self._hash_content(content),
                    "crawled_at": datetime.now().isoformat()
                })
        
        # Also track failed URLs
        for failed in data.get("failed_results", []):
            print(f"[TAVILY] Failed to extract: {failed.get('url', 'unknown')} - {failed.get('error', 'unknown error')}")
        
        return results
    
    def _hash_content(self, content: str) -> str:
        """Generate a SHA-256 hash of the content for change detection."""
        return hashlib.sha256(content.encode()).hexdigest()
    
    async def _download_and_extract_pdf(self, url: str) -> Optional[dict]:
        """
        Download a PDF and extract its text content.
        
        Args:
            url: URL of the PDF file
            
        Returns:
            Dict with extracted content or None if extraction fails
        """
        try:
            print(f"[TAVILY] Downloading PDF: {url}")
            
            async with httpx.AsyncClient(follow_redirects=True) as client:
                response = await client.get(
                    url,
                    timeout=60.0,
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                    }
                )
                response.raise_for_status()
                
                # Check if it's actually a PDF
                content_type = response.headers.get("content-type", "")
                if "pdf" not in content_type.lower() and not url.lower().endswith(".pdf"):
                    print(f"[TAVILY] URL is not a PDF: {url} (content-type: {content_type})")
                    return None
                
                # Extract text from PDF
                pdf_bytes = io.BytesIO(response.content)
                reader = PdfReader(pdf_bytes)
                
                text_parts = []
                for page_num, page in enumerate(reader.pages):
                    try:
                        text = page.extract_text()
                        if text:
                            text_parts.append(text)
                    except Exception as e:
                        print(f"[TAVILY] Error extracting page {page_num} from {url}: {e}")
                        continue
                
                if not text_parts:
                    print(f"[TAVILY] No text extracted from PDF: {url}")
                    return None
                
                content = "\n\n".join(text_parts)
                # Clean up the content
                content = self._clean_pdf_text(content)
                
                # Try to extract title from PDF metadata or filename
                title = "Untitled PDF"
                if reader.metadata and reader.metadata.title:
                    title = reader.metadata.title
                else:
                    # Extract from URL
                    filename = url.split("/")[-1].split("?")[0]
                    if filename:
                        title = filename.replace(".pdf", "").replace("-", " ").replace("_", " ").title()
                
                print(f"[TAVILY] Extracted {len(content)} chars from PDF: {title}")
                
                return {
                    "url": url,
                    "title": title,
                    "content": content,
                    "content_hash": self._hash_content(content),
                    "crawled_at": datetime.now().isoformat(),
                    "type": "pdf",
                    "page_count": len(reader.pages)
                }
                
        except httpx.HTTPStatusError as e:
            print(f"[TAVILY] HTTP error downloading PDF {url}: {e.response.status_code}")
            return None
        except Exception as e:
            print(f"[TAVILY] Error processing PDF {url}: {e}")
            return None
    
    def _clean_pdf_text(self, text: str) -> str:
        """Clean up extracted PDF text."""
        # Remove excessive whitespace
        text = re.sub(r'\s+', ' ', text)
        # Remove page numbers patterns
        text = re.sub(r'\s*\d+\s*\|\s*Page', '', text)
        text = re.sub(r'Page\s*\d+\s*of\s*\d+', '', text)
        # Restore paragraph breaks (common patterns)
        text = re.sub(r'([.!?])\s+([A-Z])', r'\1\n\n\2', text)
        return text.strip()
    
    async def _extract_pdfs_batch(self, pdf_urls: list[str], max_concurrent: int = 3) -> list[dict]:
        """
        Extract content from multiple PDFs with concurrency control.
        
        Args:
            pdf_urls: List of PDF URLs
            max_concurrent: Max concurrent downloads
            
        Returns:
            List of extracted PDF content
        """
        results = []
        semaphore = asyncio.Semaphore(max_concurrent)
        
        async def download_with_semaphore(url: str):
            async with semaphore:
                return await self._download_and_extract_pdf(url)
        
        tasks = [download_with_semaphore(url) for url in pdf_urls]
        
        for completed in asyncio.as_completed(tasks):
            try:
                result = await completed
                if result:
                    results.append(result)
            except Exception as e:
                print(f"[TAVILY] Error in PDF batch: {e}")
        
        return results
    
    async def crawl_website_full(
        self,
        url: str = "https://www.teagasc.ie",
        max_urls: int = 500,
        include_pdfs: bool = True,
        max_pdfs: int = 200,
        progress_callback=None
    ) -> dict:
        """
        Full website crawl: Map all URLs then extract content from pages and PDFs.
        
        Args:
            url: Base URL to crawl
            max_urls: Maximum HTML pages to process
            include_pdfs: Whether to also extract PDFs
            max_pdfs: Maximum PDFs to process
            progress_callback: Optional callback for progress updates
            
        Returns:
            Dict with crawl results and metadata
        """
        if not self.api_key:
            raise ValueError("Tavily API key not configured")
        
        # Step 1: Map the website
        if progress_callback:
            progress_callback("mapping", 0, 0, "Discovering pages and PDFs...")
        
        # Get more URLs to ensure we have enough after filtering
        all_urls = await self.map_website(url, max_urls=max(max_urls, max_pdfs) * 3)
        
        # Filter to relevant URLs - now separates pages and PDFs
        filtered = self._filter_urls(all_urls, max_urls, include_pdfs=include_pdfs)
        page_urls = filtered["pages"]
        pdf_urls = filtered["pdfs"][:max_pdfs] if include_pdfs else []
        
        total_to_process = len(page_urls) + len(pdf_urls)
        
        if progress_callback:
            progress_callback(
                "mapping_complete", 
                0, 
                total_to_process, 
                f"Found {len(page_urls)} pages and {len(pdf_urls)} PDFs"
            )
        
        print(f"[TAVILY] Processing {len(page_urls)} pages and {len(pdf_urls)} PDFs")
        
        # Step 2: Extract content from HTML pages
        pages = []
        batch_size = 10
        
        for i in range(0, len(page_urls), batch_size):
            batch = page_urls[i:i + batch_size]
            
            try:
                batch_results = await self._extract_batch(batch)
                # Mark as HTML type
                for result in batch_results:
                    result["type"] = "html"
                pages.extend(batch_results)
                
                if progress_callback:
                    progress_callback(
                        "extracting_pages", 
                        len(pages), 
                        total_to_process, 
                        f"Extracted {len(pages)}/{len(page_urls)} pages"
                    )
                
                await asyncio.sleep(0.3)  # Rate limiting
            except Exception as e:
                print(f"[TAVILY] Page batch error: {e}")
                continue
        
        # Step 3: Extract content from PDFs
        pdf_content = []
        if pdf_urls:
            if progress_callback:
                progress_callback(
                    "extracting_pdfs", 
                    len(pages), 
                    total_to_process, 
                    f"Extracting {len(pdf_urls)} PDFs..."
                )
            
            # Process PDFs in smaller batches with concurrency control
            pdf_batch_size = 5
            for i in range(0, len(pdf_urls), pdf_batch_size):
                batch = pdf_urls[i:i + pdf_batch_size]
                batch_results = await self._extract_pdfs_batch(batch, max_concurrent=3)
                pdf_content.extend(batch_results)
                
                if progress_callback:
                    progress_callback(
                        "extracting_pdfs", 
                        len(pages) + len(pdf_content), 
                        total_to_process, 
                        f"Extracted {len(pdf_content)}/{len(pdf_urls)} PDFs"
                    )
                
                print(f"[TAVILY] Extracted {len(pdf_content)}/{len(pdf_urls)} PDFs")
        
        # Combine all content
        all_content = pages + pdf_content
        
        return {
            "total_discovered": len(all_urls),
            "total_pages_filtered": len(page_urls),
            "total_pdfs_filtered": len(pdf_urls),
            "total_pages_extracted": len(pages),
            "total_pdfs_extracted": len(pdf_content),
            "total_extracted": len(all_content),
            "pages": all_content,
            "crawled_at": datetime.now().isoformat()
        }
    
    def _filter_urls(self, urls: list[str], max_urls: int, include_pdfs: bool = True) -> dict:
        """
        Filter URLs to relevant content pages and PDFs.
        
        Args:
            urls: Raw list of discovered URLs
            max_urls: Maximum URLs per type
            include_pdfs: Whether to include PDF URLs
            
        Returns:
            Dict with 'pages' and 'pdfs' lists
        """
        # Extensions to exclude (images, media, etc.)
        exclude_extensions = {
            '.jpg', '.jpeg', '.png', '.gif', '.svg', '.webp', '.ico',
            '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx',
            '.zip', '.tar', '.gz', '.rar', '.7z',
            '.mp3', '.mp4', '.avi', '.mov', '.wmv', '.flv',
            '.css', '.js', '.xml', '.rss', '.atom', '.json'
        }
        
        # Patterns to exclude
        exclude_patterns = [
            '/wp-content/uploads/',
            '/wp-includes/',
            '/feed/',
            '/author/',
            '/tag/',
            '/cdn-cgi/',
            '/assets/',
            '/static/',
            '/cache/',
            '/print/',
        ]
        
        pages = []
        pdfs = []
        seen = set()
        
        for url in urls:
            url_lower = url.lower()
            
            # Skip if already seen (normalize)
            normalized = url.split('?')[0].split('#')[0].rstrip('/')
            if normalized in seen:
                continue
            seen.add(normalized)
            
            # Must be a teagasc.ie URL
            if 'teagasc.ie' not in url_lower:
                continue
            
            # Skip excluded patterns
            if any(pattern in url_lower for pattern in exclude_patterns):
                continue
            
            # Handle PDFs separately
            if url_lower.endswith('.pdf'):
                if include_pdfs and len(pdfs) < max_urls:
                    pdfs.append(url)
                continue
            
            # Skip other excluded extensions
            if any(url_lower.endswith(ext) for ext in exclude_extensions):
                continue
            
            # Skip URLs with query params (often duplicates) but keep clean URLs
            if '?' in url:
                continue
            
            if len(pages) < max_urls:
                pages.append(url)
        
        return {
            "pages": pages,
            "pdfs": pdfs
        }
    
    async def search_website(
        self,
        query: str,
        max_results: int = 20
    ) -> list[dict]:
        """
        Search the Teagasc website for specific content.
        
        Args:
            query: Search query
            max_results: Maximum results to return
            
        Returns:
            List of matching pages
        """
        if not self.api_key:
            raise ValueError("Tavily API key not configured")
        
        payload = {
            "api_key": self.api_key,
            "query": f"site:teagasc.ie {query}",
            "search_depth": "advanced",
            "max_results": max_results,
            "include_raw_content": True,
            "include_answer": False
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/search",
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=60.0
            )
            response.raise_for_status()
            data = response.json()
        
        pages = []
        for result in data.get("results", []):
            content = result.get("raw_content", result.get("content", ""))
            pages.append({
                "url": result.get("url", ""),
                "title": result.get("title", "Untitled"),
                "content": content,
                "content_hash": self._hash_content(content) if content else "",
                "score": result.get("score", 0),
                "crawled_at": datetime.now().isoformat()
            })
        
        return pages
    
    # Legacy method for backwards compatibility
    async def crawl_website(
        self,
        start_url: str = "https://www.teagasc.ie",
        max_pages: int = 100
    ) -> list[dict]:
        """
        Legacy crawl method using search queries.
        For full website crawl, use crawl_website_full() instead.
        """
        result = await self.crawl_website_full(start_url, max_pages)
        return result.get("pages", [])
    
    async def extract_page(self, url: str) -> dict:
        """
        Extract content from a specific URL.
        
        Args:
            url: URL to extract content from
            
        Returns:
            Page content and metadata
        """
        if not self.api_key:
            raise ValueError("Tavily API key not configured")
        
        results = await self._extract_batch([url])
        if results:
            return results[0]
        
        return {
            "url": url, 
            "title": "Unknown", 
            "content": "", 
            "content_hash": "",
            "crawled_at": datetime.now().isoformat()
        }
    
    # ============== TOPIC EXTRACTION METHODS ==============
    
    async def extract_topics_for_page(
        self,
        page: dict,
        match_to_openalex: bool = True
    ) -> dict:
        """
        Extract topics from a crawled page using OpenAI and optionally match to OpenAlex.
        
        Args:
            page: Page dict with url, title, content
            match_to_openalex: Whether to match extracted topics to OpenAlex taxonomy
            
        Returns:
            Page dict with extracted_topics and matched_topic_ids added
        """
        content = page.get("content", "")
        title = page.get("title", "")
        
        if not content:
            return page
        
        openai_service = self._get_openai_service()
        
        # Extract topics using OpenAI
        print(f"[TAVILY] Extracting topics for: {title[:50]}...")
        extracted_topics = await openai_service.extract_topics(
            content=content,
            title=title,
            max_topics=5
        )
        
        # Store extracted topic names
        page["extracted_topics"] = [t.get("name", "") for t in extracted_topics if t.get("name")]
        page["extracted_topics_full"] = extracted_topics
        page["matched_topic_ids"] = []
        page["topic_matches"] = []
        
        if not extracted_topics:
            print(f"[TAVILY] No topics extracted for: {title[:50]}")
            return page
        
        print(f"[TAVILY] Extracted {len(extracted_topics)} topics: {[t.get('name', '') for t in extracted_topics]}")
        
        # Match to OpenAlex if requested
        if match_to_openalex and extracted_topics:
            page = await self._match_page_topics_to_openalex(page, extracted_topics)
        
        return page
    
    async def _match_page_topics_to_openalex(
        self,
        page: dict,
        extracted_topics: List[dict]
    ) -> dict:
        """
        Match extracted topics to OpenAlex topics using search + semantic similarity.
        
        Args:
            page: Page dict to update
            extracted_topics: Topics extracted via OpenAI
            
        Returns:
            Updated page dict with matched_topic_ids
        """
        openai_service = self._get_openai_service()
        openalex_service = self._get_openalex_service()
        
        matched_ids = []
        topic_matches = []
        
        for topic in extracted_topics:
            topic_name = topic.get("name", "")
            if not topic_name:
                continue
            
            # Search OpenAlex for candidate topics
            try:
                candidates = await openalex_service.search_topics(topic_name, per_page=5)
                
                if candidates:
                    # Use embedding matching to find best match
                    matches = await openai_service.match_topics_to_openalex(
                        [topic],
                        candidates,
                        threshold=0.5
                    )
                    
                    if matches:
                        best_match = matches[0]
                        matched_id = best_match.get("matched_openalex_id")
                        if matched_id:
                            matched_ids.append(matched_id)
                            topic_matches.append(best_match)
                            print(f"[TAVILY] Matched '{topic_name}' -> '{best_match.get('matched_openalex_name')}' (score: {best_match.get('match_score', 0):.2f})")
                    else:
                        # Fall back to first search result if no embedding match
                        first_candidate = candidates[0]
                        matched_ids.append(first_candidate.get("openalex_id"))
                        topic_matches.append({
                            "extracted_topic": topic_name,
                            "matched_openalex_id": first_candidate.get("openalex_id"),
                            "matched_openalex_name": first_candidate.get("name"),
                            "match_score": 0.5,
                            "match_method": "search_fallback"
                        })
                        print(f"[TAVILY] Fallback match '{topic_name}' -> '{first_candidate.get('name')}'")
                        
            except Exception as e:
                print(f"[TAVILY] Error matching topic '{topic_name}': {e}")
                continue
        
        page["matched_topic_ids"] = list(set(matched_ids))  # Deduplicate
        page["topic_matches"] = topic_matches
        
        return page
    
    async def extract_page_with_topics(self, url: str) -> dict:
        """
        Extract a page and its topics in one call.
        
        Args:
            url: URL to extract
            
        Returns:
            Page dict with content and topics
        """
        page = await self.extract_page(url)
        if page.get("content"):
            page = await self.extract_topics_for_page(page, match_to_openalex=True)
        return page
    
    def page_to_webpage_entity(self, page: dict) -> WebPage:
        """
        Convert a page dict to a WebPage Pydantic model.
        
        Args:
            page: Page dict from crawl/extract
            
        Returns:
            WebPage entity instance
        """
        return WebPage(
            url=page.get("url", ""),
            title=page.get("title", "Untitled"),
            content=page.get("content", ""),
            content_hash=page.get("content_hash", ""),
            crawled_at=page.get("crawled_at", datetime.now().isoformat()),
            page_type=page.get("type", "html"),
            extracted_topics=page.get("extracted_topics", []),
            matched_topic_ids=page.get("matched_topic_ids", []),
            page_count=page.get("page_count")
        )
    
    async def crawl_and_extract_topics(
        self,
        url: str = "https://www.teagasc.ie",
        max_urls: int = 100,
        include_pdfs: bool = True,
        max_pdfs: int = 50,
        extract_topics: bool = True,
        progress_callback=None
    ) -> dict:
        """
        Full crawl with topic extraction for each page.
        
        Args:
            url: Base URL to crawl
            max_urls: Max HTML pages
            include_pdfs: Whether to include PDFs
            max_pdfs: Max PDFs to process
            extract_topics: Whether to extract and match topics
            progress_callback: Progress callback function
            
        Returns:
            Crawl results with topic-enriched pages
        """
        # First do the regular crawl
        result = await self.crawl_website_full(
            url=url,
            max_urls=max_urls,
            include_pdfs=include_pdfs,
            max_pdfs=max_pdfs,
            progress_callback=progress_callback
        )
        
        if not extract_topics:
            return result
        
        # Extract topics for each page
        pages = result.get("pages", [])
        enriched_pages = []
        
        for i, page in enumerate(pages):
            if progress_callback:
                progress_callback(
                    "extracting_topics",
                    i + 1,
                    len(pages),
                    f"Extracting topics: {page.get('title', 'Unknown')[:40]}..."
                )
            
            try:
                enriched = await self.extract_topics_for_page(page, match_to_openalex=True)
                enriched_pages.append(enriched)
            except Exception as e:
                print(f"[TAVILY] Error extracting topics for {page.get('url')}: {e}")
                enriched_pages.append(page)
            
            # Small delay to avoid rate limits
            if i > 0 and i % 5 == 0:
                await asyncio.sleep(1)
        
        result["pages"] = enriched_pages
        result["topics_extracted"] = True
        
        return result
    
    # ============== SITEMAP-BASED CRAWLING ==============
    
    async def fetch_sitemap_urls(
        self,
        sitemap_url: str = "https://teagasc.ie/sitemap_index.xml",
        include_types: Optional[List[str]] = None
    ) -> List[str]:
        """
        Fetch URLs from Teagasc sitemap.
        
        Based on the sitemap structure from https://teagasc.ie/sitemap_index.xml, which includes:
        - post-sitemap.xml: Blog posts
        - page-sitemap.xml: Static pages  
        - event-sitemap.xml: Events
        - publications-sitemap.xml: Research publications
        - news-sitemap.xml: News articles
        - tresearch-sitemap.xml: TResearch articles
        - daily-sitemap.xml: Daily updates
        - staffdirectory-sitemap.xml: Staff profiles
        
        Args:
            sitemap_url: Main sitemap URL
            include_types: List of sitemap types to include (e.g., ["news", "publications", "event"])
                          If None, includes: news, publications, event, page, tresearch
            
        Returns:
            List of URLs from selected sitemaps
        """
        print(f"[TAVILY] Fetching sitemap from: {sitemap_url}")
        
        # Default to key content types
        if include_types is None:
            include_types = ["news", "publications", "event", "page", "tresearch"]
        
        async with httpx.AsyncClient() as client:
            # Fetch main sitemap index
            response = await client.get(sitemap_url, timeout=30.0)
            response.raise_for_status()
            
            # Parse XML
            root = ET.fromstring(response.content)
            
            # Extract individual sitemap URLs
            namespace = {'ns': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
            sitemap_locs = root.findall('.//ns:loc', namespace)
            
            sitemap_urls = []
            for loc in sitemap_locs:
                sitemap_loc = loc.text
                # Filter by type if specified
                if any(type_filter in sitemap_loc for type_filter in include_types):
                    sitemap_urls.append(sitemap_loc)
            
            print(f"[TAVILY] Found {len(sitemap_urls)} sitemaps matching filters: {include_types}")
            
            # Fetch URLs from each sitemap
            all_urls = []
            for sitemap_loc in sitemap_urls:
                try:
                    sitemap_response = await client.get(sitemap_loc, timeout=30.0)
                    sitemap_response.raise_for_status()
                    
                    sitemap_root = ET.fromstring(sitemap_response.content)
                    url_locs = sitemap_root.findall('.//ns:loc', namespace)
                    
                    urls = [loc.text for loc in url_locs if loc.text]
                    all_urls.extend(urls)
                    print(f"[TAVILY] Extracted {len(urls)} URLs from {sitemap_loc.split('/')[-1]}")
                    
                except Exception as e:
                    print(f"[TAVILY] Error fetching sitemap {sitemap_loc}: {e}")
                    continue
            
            print(f"[TAVILY] Total URLs from sitemaps: {len(all_urls)}")
            return all_urls
    
    async def crawl_from_sitemap(
        self,
        sitemap_url: str = "https://teagasc.ie/sitemap_index.xml",
        include_types: Optional[List[str]] = None,
        max_pages: int = 500,
        extract_topics: bool = True,
        progress_callback=None
    ) -> dict:
        """
        Crawl Teagasc website using sitemap URLs with topic extraction.
        
        This method:
        1. Fetches URLs from the sitemap (filtered by type)
        2. Extracts content from each page
        3. Extracts topics using OpenAI
        4. Matches topics to OpenAlex taxonomy
        5. Returns enriched pages ready for knowledge graph ingestion
        
        Args:
            sitemap_url: Main sitemap index URL
            include_types: Content types to include (news, publications, event, page, tresearch, etc.)
            max_pages: Maximum pages to process
            extract_topics: Whether to extract and match topics
            progress_callback: Optional progress callback
            
        Returns:
            Dict with crawl results including topic-enriched pages
        """
        if not self.api_key:
            raise ValueError("Tavily API key not configured")
        
        # Step 1: Get URLs from sitemap
        if progress_callback:
            progress_callback("fetching_sitemap", 0, 0, "Fetching sitemap URLs...")
        
        urls = await self.fetch_sitemap_urls(sitemap_url, include_types)
        
        # Limit to max_pages
        if len(urls) > max_pages:
            print(f"[TAVILY] Limiting to {max_pages} of {len(urls)} URLs")
            urls = urls[:max_pages]
        
        if progress_callback:
            progress_callback(
                "sitemap_fetched",
                0,
                len(urls),
                f"Found {len(urls)} URLs from sitemap"
            )
        
        # Step 2: Extract content from pages
        pages = []
        batch_size = 10
        
        for i in range(0, len(urls), batch_size):
            batch = urls[i:i + batch_size]
            
            try:
                batch_results = await self._extract_batch(batch)
                # Mark as HTML and add sitemap metadata
                for result in batch_results:
                    result["type"] = "html"
                    result["source"] = "sitemap"
                pages.extend(batch_results)
                
                if progress_callback:
                    progress_callback(
                        "extracting_pages",
                        len(pages),
                        len(urls),
                        f"Extracted {len(pages)}/{len(urls)} pages"
                    )
                
                print(f"[TAVILY] Extracted {len(pages)}/{len(urls)} pages from sitemap")
                await asyncio.sleep(0.3)  # Rate limiting
                
            except Exception as e:
                print(f"[TAVILY] Error extracting sitemap batch: {e}")
                continue
        
        # Step 3: Extract topics for each page
        if extract_topics:
            enriched_pages = []
            
            for i, page in enumerate(pages):
                if progress_callback:
                    progress_callback(
                        "extracting_topics",
                        i + 1,
                        len(pages),
                        f"Extracting topics: {page.get('title', 'Unknown')[:40]}..."
                    )
                
                try:
                    enriched = await self.extract_topics_for_page(page, match_to_openalex=True)
                    enriched_pages.append(enriched)
                except Exception as e:
                    print(f"[TAVILY] Error extracting topics for {page.get('url')}: {e}")
                    enriched_pages.append(page)
                
                # Rate limiting
                if i > 0 and i % 5 == 0:
                    await asyncio.sleep(1)
            
            pages = enriched_pages
        
        return {
            "source": "sitemap",
            "sitemap_url": sitemap_url,
            "content_types": include_types,
            "total_urls": len(urls),
            "total_extracted": len(pages),
            "pages": pages,
            "topics_extracted": extract_topics,
            "crawled_at": datetime.now().isoformat()
        }