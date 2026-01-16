import httpx
import logging
from typing import Optional, List
import io

from config import get_settings
from utils.retry import retry_with_backoff, fetch_with_retry

settings = get_settings()
logger = logging.getLogger(__name__)

# Teagasc institution ID in OpenAlex
TEAGASC_INSTITUTION_ID = "i141766778"


class OpenAlexService:
    """Service for fetching research papers from OpenAlex API."""
    
    def __init__(self):
        self.base_url = "https://api.openalex.org"
        self.mailto = "teagask@example.com"  # For polite pool access
        self.timeout = getattr(settings, 'openalex_timeout', 30)
        # Cache for topics to avoid redundant API calls
        self._topic_cache: dict = {}
    
    @retry_with_backoff(
        max_retries=3,
        retryable_exceptions=(httpx.HTTPError, httpx.TimeoutException)
    )
    async def fetch_teagasc_papers(
        self,
        page: int = 1,
        per_page: int = 25,
        sort: str = "cited_by_count:desc"
    ) -> list[dict]:
        """
        Fetch Teagasc research papers from OpenAlex.
        
        Only returns papers that have an abstract available.
        
        Args:
            page: Page number
            per_page: Results per page
            sort: Sort order
            
        Returns:
            List of paper metadata with topics, authors, institutions
        """
        params = {
            "page": page,
            "per_page": per_page,
            # Filter: Teagasc affiliation, open access, AND has abstract
            "filter": f"authorships.institutions.lineage:{TEAGASC_INSTITUTION_ID},open_access.is_oa:true,has_abstract:true",
            "sort": sort,
            "mailto": self.mailto
        }
        
        logger.debug(f"Fetching papers from OpenAlex: page={page}, per_page={per_page}")
        
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.base_url}/works",
                params=params,
                timeout=self.timeout
            )
            response.raise_for_status()
            data = response.json()
        
        papers = []
        for work in data.get("results", []):
            papers.append(self._parse_work(work))
        
        logger.info(f"Fetched {len(papers)} papers from OpenAlex")
        return papers
    
    @retry_with_backoff(
        max_retries=3,
        retryable_exceptions=(httpx.HTTPError, httpx.TimeoutException)
    )
    async def fetch_paper_details(self, paper_id: str) -> dict:
        """
        Fetch detailed information about a specific paper.
        
        Args:
            paper_id: OpenAlex work ID
            
        Returns:
            Paper details including full text if available
        """
        logger.debug(f"Fetching paper details for {paper_id}")
        
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.base_url}/works/{paper_id}",
                params={"mailto": self.mailto},
                timeout=self.timeout
            )
            response.raise_for_status()
            work = response.json()
        
        paper = self._parse_work(work)
        
        # Note: PDF text extraction is disabled for performance.
        # Graphiti will work with the abstract and metadata instead.
        # To enable: uncomment the code below (warning: very slow)
        
        paper["full_text"] = ""  # Skip PDF extraction for performance
        
        logger.debug(f"Fetched paper: {paper.get('title', 'Unknown')[:50]}")
        return paper
    
    def _parse_work(self, work: dict) -> dict:
        """
        Parse OpenAlex work into standardized format with full topic hierarchy.
        
        Extracts:
        - Authors with ORCID and institutions
        - Institutions with OpenAlex IDs
        - Topics with full hierarchy (domain, field, subfield)
        - SDG (Sustainable Development Goals)
        - PDF URL from best_oa_location
        """
        # Get authors with full details
        authors = []
        all_institutions = {}  # Deduplicate institutions
        
        for i, authorship in enumerate(work.get("authorships", [])):
            author_data = authorship.get("author", {})
            author_id = author_data.get("id", "").replace("https://openalex.org/", "")
            
            # Get institutions for this author
            author_institutions = []
            author_institution_ids = []
            for inst in authorship.get("institutions", []):
                inst_id = inst.get("id", "").replace("https://openalex.org/", "")
                inst_name = inst.get("display_name", "")
                if inst_id:
                    author_institution_ids.append(inst_id)
                    author_institutions.append(inst_name)
                    # Add to global institution dict
                    if inst_id not in all_institutions:
                        all_institutions[inst_id] = {
                            "openalex_id": inst_id,
                            "name": inst_name,
                            "ror_id": inst.get("ror"),
                            "country": inst.get("country_code"),
                            "type": inst.get("type"),
                            "lineage_ids": [
                                lid.replace("https://openalex.org/", "") 
                                for lid in inst.get("lineage", [])
                            ]
                        }
            
            authors.append({
                "openalex_id": author_id,
                "name": author_data.get("display_name", "Unknown"),
                "orcid": author_data.get("orcid"),
                "institution_ids": author_institution_ids,
                "institutions": author_institutions,
                "position": i,
                "is_corresponding": authorship.get("is_corresponding", False)
            })
        
        # Get best PDF URL from best_oa_location
        pdf_url = None
        oa = work.get("open_access", {})
        oa_status = oa.get("oa_status", "closed")
        
        # Try best_oa_location first for direct PDF
        best_oa = work.get("best_oa_location", {})
        if best_oa:
            pdf_url = best_oa.get("pdf_url")
            if not pdf_url:
                # Fall back to landing page URL
                pdf_url = best_oa.get("landing_page_url")
        
        # Fallback to oa_url if no best_oa_location
        if not pdf_url and oa.get("is_oa"):
            pdf_url = oa.get("oa_url")
        
        # Get abstract
        abstract = ""
        if work.get("abstract_inverted_index"):
            abstract = self._reconstruct_abstract(work["abstract_inverted_index"])
        
        # Get topics with full hierarchy
        topics = []
        topic_ids = []
        primary_topic_id = None
        
        # Parse primary_topic
        primary_topic = work.get("primary_topic", {})
        if primary_topic:
            primary_topic_id = primary_topic.get("id", "").replace("https://openalex.org/", "")
            topic_data = self._parse_topic(primary_topic)
            if topic_data:
                topics.append(topic_data)
                topic_ids.append(primary_topic_id)
        
        # Parse additional topics
        for topic in work.get("topics", []):
            topic_id = topic.get("id", "").replace("https://openalex.org/", "")
            if topic_id and topic_id not in topic_ids:
                topic_data = self._parse_topic(topic)
                if topic_data:
                    topics.append(topic_data)
                    topic_ids.append(topic_id)
        
        # Get SDGs (Sustainable Development Goals)
        sdgs = []
        sdg_ids = []
        for sdg in work.get("sustainable_development_goals", []):
            sdg_id = sdg.get("id", "").replace("https://metadata.un.org/sdg/", "sdg-")
            sdgs.append({
                "id": sdg_id,
                "display_name": sdg.get("display_name", ""),
                "score": sdg.get("score", 0)
            })
            sdg_ids.append(sdg_id)
        
        return {
            "id": work.get("id", "").replace("https://openalex.org/", ""),
            "title": work.get("title", "Untitled"),
            "abstract": abstract,
            "authors": authors,
            "institutions": list(all_institutions.values()),
            "institution_ids": list(all_institutions.keys()),
            "publication_date": work.get("publication_date", ""),
            "publication_year": work.get("publication_year"),
            "doi": work.get("doi", ""),
            "pdf_url": pdf_url,
            "oa_status": oa_status,
            "is_oa": oa.get("is_oa", False),
            "cited_by_count": work.get("cited_by_count", 0),
            "type": work.get("type", ""),
            "source": work.get("primary_location", {}).get("source", {}).get("display_name", ""),
            # Topic data
            "topics": topics,
            "topic_ids": topic_ids,
            "primary_topic_id": primary_topic_id,
            # Legacy concepts (keeping for backwards compatibility)
            "concepts": [
                {"name": c.get("display_name", ""), "score": c.get("score", 0)}
                for c in work.get("concepts", [])[:5]
            ],
            # SDGs
            "sdgs": sdgs,
            "sdg_ids": sdg_ids,
        }
    
    def _parse_topic(self, topic: dict) -> Optional[dict]:
        """
        Parse a topic object with its full hierarchy.
        
        Args:
            topic: OpenAlex topic object
            
        Returns:
            Parsed topic dict with hierarchy info
        """
        if not topic:
            return None
        
        topic_id = topic.get("id", "").replace("https://openalex.org/", "")
        
        # Get hierarchy info
        domain = topic.get("domain", {})
        field = topic.get("field", {})
        subfield = topic.get("subfield", {})
        
        return {
            "openalex_id": topic_id,
            "name": topic.get("display_name", ""),
            "score": topic.get("score", 0),
            # Hierarchy
            "domain_id": domain.get("id", "").replace("https://openalex.org/", "") if domain else None,
            "domain_name": domain.get("display_name") if domain else None,
            "field_id": field.get("id", "").replace("https://openalex.org/", "") if field else None,
            "field_name": field.get("display_name") if field else None,
            "subfield_id": subfield.get("id", "").replace("https://openalex.org/", "") if subfield else None,
            "subfield_name": subfield.get("display_name") if subfield else None,
        }
    
    def _reconstruct_abstract(self, inverted_index: dict) -> str:
        """Reconstruct abstract from OpenAlex inverted index format."""
        if not inverted_index:
            return ""
        
        # Build word position mapping
        word_positions = []
        for word, positions in inverted_index.items():
            for pos in positions:
                word_positions.append((pos, word))
        
        # Sort by position and join
        word_positions.sort(key=lambda x: x[0])
        return " ".join(word for _, word in word_positions)
    
    async def _extract_pdf_text(self, pdf_url: str) -> str:
        """Extract text content from a PDF URL."""
        try:
            from pypdf import PdfReader
            
            async with httpx.AsyncClient() as client:
                response = await client.get(pdf_url, timeout=60.0, follow_redirects=True)
                response.raise_for_status()
            
            # Read PDF
            pdf_reader = PdfReader(io.BytesIO(response.content))
            
            text_parts = []
            for page in pdf_reader.pages:
                text = page.extract_text()
                if text:
                    text_parts.append(text)
            
            full_text = "\n\n".join(text_parts)
            
            # Limit text length to avoid token limits
            max_chars = 50000
            if len(full_text) > max_chars:
                full_text = full_text[:max_chars] + "\n\n[Text truncated...]"
            
            return full_text
            
        except Exception as e:
            logger.warning(f"PDF extraction error for {pdf_url}: {e}")
            return ""
    
    @retry_with_backoff(
        max_retries=3,
        retryable_exceptions=(httpx.HTTPError, httpx.TimeoutException)
    )
    async def search_papers(
        self,
        query: str,
        page: int = 1,
        per_page: int = 25
    ) -> list[dict]:
        """
        Search for Teagasc papers matching a query.
        
        Only returns papers with abstracts available.
        
        Args:
            query: Search query
            page: Page number
            per_page: Results per page
            
        Returns:
            List of matching papers with full topic hierarchy
        """
        params = {
            "page": page,
            "per_page": per_page,
            "filter": f"authorships.institutions.lineage:{TEAGASC_INSTITUTION_ID},open_access.is_oa:true,has_abstract:true",
            "search": query,
            "mailto": self.mailto
        }
        
        logger.debug(f"Searching OpenAlex for: {query}")
        
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.base_url}/works",
                params=params,
                timeout=self.timeout
            )
            response.raise_for_status()
            data = response.json()
        
        papers = []
        for work in data.get("results", []):
            papers.append(self._parse_work(work))
        
        return papers
    
    @retry_with_backoff(
        max_retries=3,
        retryable_exceptions=(httpx.HTTPError, httpx.TimeoutException)
    )
    async def get_total_papers_count(self) -> int:
        """Get total count of available Teagasc papers with abstracts."""
        params = {
            "filter": f"authorships.institutions.lineage:{TEAGASC_INSTITUTION_ID},open_access.is_oa:true,has_abstract:true",
            "per_page": 1,
            "mailto": self.mailto
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.base_url}/works",
                params=params,
                timeout=self.timeout
            )
            response.raise_for_status()
            data = response.json()
        
        count = data.get("meta", {}).get("count", 0)
        logger.debug(f"Total Teagasc papers count: {count}")
        return count
    
    @retry_with_backoff(
        max_retries=3,
        retryable_exceptions=(httpx.HTTPError, httpx.TimeoutException)
    )
    async def search_topics(self, query: str, per_page: int = 10) -> List[dict]:
        """
        Search OpenAlex topics by name/keywords.
        
        Used to match extracted topics from Tavily content to OpenAlex topics.
        
        Args:
            query: Topic search query
            per_page: Max results to return
            
        Returns:
            List of matching topic objects with hierarchy
        """
        params = {
            "search": query,
            "per_page": per_page,
            "mailto": self.mailto
        }
        
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{self.base_url}/topics",
                params=params,
                timeout=self.timeout
            )
            response.raise_for_status()
            data = response.json()
        
        topics = []
        for topic in data.get("results", []):
            topics.append(self._parse_topic_full(topic))
        
        return topics
    
    async def get_topic_by_id(self, topic_id: str) -> Optional[dict]:
        """
        Fetch a specific topic by its OpenAlex ID.
        
        Args:
            topic_id: OpenAlex topic ID (e.g., T12345)
            
        Returns:
            Topic object with full hierarchy, or None if not found
        """
        # Check cache first
        if topic_id in self._topic_cache:
            return self._topic_cache[topic_id]
        
        # Normalize ID
        if not topic_id.startswith("https://"):
            topic_id = f"https://openalex.org/{topic_id}"
        
        async with httpx.AsyncClient() as client:
            try:
                response = await client.get(
                    f"{self.base_url}/topics/{topic_id.replace('https://openalex.org/', '')}",
                    params={"mailto": self.mailto},
                    timeout=self.timeout
                )
                response.raise_for_status()
                topic = response.json()
                
                parsed = self._parse_topic_full(topic)
                # Cache the result
                self._topic_cache[parsed["openalex_id"]] = parsed
                return parsed
            except Exception as e:
                logger.warning(f"Error fetching topic {topic_id}: {e}")
                return None
    
    def _parse_topic_full(self, topic: dict) -> dict:
        """
        Parse a full topic object from the topics endpoint.
        
        Args:
            topic: Raw OpenAlex topic object
            
        Returns:
            Parsed topic with hierarchy and keywords
        """
        topic_id = topic.get("id", "").replace("https://openalex.org/", "")
        
        # Get hierarchy info
        domain = topic.get("domain", {})
        field = topic.get("field", {})
        subfield = topic.get("subfield", {})
        
        return {
            "openalex_id": topic_id,
            "name": topic.get("display_name", ""),
            "description": topic.get("description", ""),
            "keywords": topic.get("keywords", []),
            "works_count": topic.get("works_count", 0),
            "cited_by_count": topic.get("cited_by_count", 0),
            # Hierarchy
            "domain_id": domain.get("id", "").replace("https://openalex.org/", "") if domain else None,
            "domain_name": domain.get("display_name") if domain else None,
            "field_id": field.get("id", "").replace("https://openalex.org/", "") if field else None,
            "field_name": field.get("display_name") if field else None,
            "subfield_id": subfield.get("id", "").replace("https://openalex.org/", "") if subfield else None,
            "subfield_name": subfield.get("display_name") if subfield else None,
            # Wikidata
            "wikidata_id": topic.get("ids", {}).get("wikidata"),
        }