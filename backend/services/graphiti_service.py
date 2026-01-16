"""
Graphiti Service for managing knowledge graph operations.

This service provides an interface to the Graphiti knowledge graph with
FalkorDB as the backend for research papers and web pages.

Implements custom entity types for:
- Topics (central entity from OpenAlex taxonomy)
- Papers (research papers with abstracts)
- Authors and Institutions
- WebPages (Tavily scraped content with extracted topics)
- SDGs (Sustainable Development Goals)
"""

import logging
from datetime import datetime
from typing import Optional, List, Dict
import uuid

from graphiti_core import Graphiti
from graphiti_core.nodes import EpisodeType
from graphiti_core.llm_client import OpenAIClient, LLMConfig
from graphiti_core.embedder import OpenAIEmbedder, OpenAIEmbedderConfig
from graphiti_core.driver.falkordb_driver import FalkorDriver

from config import get_settings
from models import (
    Topic, TopicLevel, SDG, Author, Institution, Paper, WebPage,
    ExtractedTopic, ENTITY_TYPES, EdgeType, EDGE_TYPES, EDGE_TYPE_SPECS, EDGE_TYPE_MAP
)

settings = get_settings()
logger = logging.getLogger(__name__)

# Group IDs for organizing episodes
GROUP_RESEARCH_PAPERS = "research_papers"
GROUP_WEBSITE_PAGES = "website_pages"
GROUP_TOPICS = "topics"
GROUP_AUTHORS = "authors"
GROUP_INSTITUTIONS = "institutions"


class GraphitiService:
    """Service for managing Graphiti knowledge graph operations."""
    
    def __init__(self):
        self.graphiti: Optional[Graphiti] = None
        self.driver = None
        self.is_initialized = False
    
    async def initialize(self):
        """Initialize connection to Graphiti with FalkorDB."""
        try:
            # Configure LLM client for Graphiti
            llm_client = OpenAIClient(
                config=LLMConfig(
                    api_key=settings.openai_api_key,
                    model="gpt-5-mini-2025-08-07",
                )
            )
            
            # Configure embedder
            embedder = OpenAIEmbedder(
                config=OpenAIEmbedderConfig(
                    api_key=settings.openai_api_key,
                )
            )
            
            # Create FalkorDB driver
            falkor_driver = FalkorDriver(
                host=settings.falkordb_host,
                port=settings.falkordb_port,
                database=settings.falkordb_database,
            )
            
            # Initialize Graphiti with the FalkorDB driver
            self.graphiti = Graphiti(
                llm_client=llm_client,
                embedder=embedder,
                graph_driver=falkor_driver,
            )
            
            # Store driver reference
            self.driver = self.graphiti.driver
            
            # Build indices for better performance
            await self.graphiti.build_indices_and_constraints()
            
            self.is_initialized = True
            logger.info("Graphiti initialized with FalkorDB successfully")
        except Exception as e:
            logger.error(f"Failed to initialize Graphiti: {e}", exc_info=True)
            self.is_initialized = False
            raise
    
    async def close(self):
        """Close Graphiti connection."""
        if self.graphiti:
            await self.graphiti.close()
            self.is_initialized = False
    
    # ============== SEARCH METHODS ==============
    
    async def search(
        self,
        query: str,
        num_results: int = 10,
        source_type: Optional[str] = None
    ) -> list[dict]:
        """
        Search the knowledge graph for relevant information.
        
        Uses Graphiti's hybrid search (semantic + BM25) with optional
        filtering by source type.
        
        Args:
            query: Search query
            num_results: Number of results to return
            source_type: Optional filter - 'research' or 'website'
            
        Returns:
            List of relevant context items
        """
        if not self.graphiti:
            raise RuntimeError("Graphiti not initialized")
        
        try:
            # Determine group_ids based on source type filter
            group_ids = None
            if source_type == "research":
                group_ids = [GROUP_RESEARCH_PAPERS]
            elif source_type == "website":
                group_ids = [GROUP_WEBSITE_PAGES]
            
            # Perform hybrid search
            results = await self.graphiti.search(
                query,
                num_results=num_results,
                group_ids=group_ids
            )
            
            # Format results for use in RAG
            formatted_results = []
            for result in results:
                formatted_results.append({
                    "uuid": str(result.uuid) if hasattr(result, 'uuid') else str(uuid.uuid4()),
                    "content": result.fact if hasattr(result, 'fact') else str(result),
                    "name": result.name if hasattr(result, 'name') else "Unknown",
                    "source_type": self._determine_source_type(result),
                    "score": getattr(result, 'score', 0.0),
                    "group_id": getattr(result, 'group_id', None),
                })
            
            return formatted_results
        except Exception as e:
            logger.error(f"Search error: {e}", exc_info=True)
            return []
    
    def _determine_source_type(self, result) -> str:
        """Determine the source type from a search result."""
        group_id = getattr(result, 'group_id', None)
        if group_id == GROUP_RESEARCH_PAPERS:
            return "research"
        elif group_id == GROUP_WEBSITE_PAGES:
            return "website"
        
        # Fallback to checking source_description
        source_desc = getattr(result, 'source_description', '')
        if 'openalex:' in source_desc or 'Research' in source_desc:
            return "research"
        elif 'teagasc.ie' in source_desc or 'Website' in source_desc:
            return "website"
        
        return "unknown"
    
    # ============== RESEARCH PAPER INGESTION ==============
    
    async def ingest_research_paper(self, paper: dict):
        """
        Ingest a research paper into the knowledge graph.
        
        Args:
            paper: Paper data from OpenAlex
        """
        if not self.graphiti:
            raise RuntimeError("Graphiti not initialized")
        
        # Prepare paper content
        title = paper.get("title", "Untitled")
        logger.info(f"Ingesting research paper: {title[:60]}...")
        
        abstract = paper.get("abstract", "")
        publication_date = paper.get("publication_date", datetime.now().isoformat())
        doi = paper.get("doi", "")
        openalex_id = paper.get("id", "")
        
        logger.debug(f"Paper abstract: {len(abstract)} chars")
        
        # Format content for entity extraction
        episode_content = self._format_paper_content(paper)
        
        logger.debug(f"Episode content prepared: {len(episode_content)} chars total")
        
        # Parse publication date
        try:
            ref_time = datetime.fromisoformat(publication_date.replace('Z', '+00:00'))
        except Exception:
            ref_time = datetime.now()
        
        # Add episode to Graphiti WITH CUSTOM ENTITY/EDGE TYPES
        await self.graphiti.add_episode(
            name=title,
            episode_body=episode_content,
            source=EpisodeType.text,
            reference_time=ref_time,
            source_description=f"openalex:{openalex_id}|doi:{doi}" if doi else f"openalex:{openalex_id}",
            group_id=GROUP_RESEARCH_PAPERS,
            # CRITICAL: Pass custom types for proper entity/edge extraction
            entity_types=ENTITY_TYPES,
            edge_types=EDGE_TYPES,
            edge_type_map=EDGE_TYPE_MAP,
        )
        logger.info(f"Research paper episode added: {title[:50]}")
    
    def _format_paper_content(self, paper: dict) -> str:
        """
        Format paper data into structured content for entity extraction.
        
        Uses the enhanced OpenAlex data including full topic hierarchy,
        SDGs, PDF links, and detailed author/institution information.
        """
        title = paper.get("title", "Untitled")
        abstract = paper.get("abstract", "")
        authors = paper.get("authors", [])
        publication_date = paper.get("publication_date", "")
        publication_year = paper.get("publication_year", "")
        doi = paper.get("doi", "")
        pdf_url = paper.get("pdf_url", "")
        source = paper.get("source", "")
        cited_by = paper.get("cited_by_count", 0)
        paper_type = paper.get("type", "")
        openalex_id = paper.get("id", "")
        
        # Get topics with hierarchy
        topics = paper.get("topics", [])
        primary_topic_id = paper.get("primary_topic_id", "")
        
        # Get SDGs
        sdgs = paper.get("sdgs", [])
        
        # Build author string with affiliations and ORCID
        author_lines = []
        all_institutions = set()
        for i, author in enumerate(authors, 1):
            name = author.get("name", "Unknown")
            orcid = author.get("orcid", "")
            institutions = author.get("institutions", [])
            is_corresponding = author.get("is_corresponding", False)
            
            author_str = f"{i}. {name}"
            if orcid:
                author_str += f" (ORCID: {orcid})"
            if is_corresponding:
                author_str += " [Corresponding Author]"
            if institutions:
                author_str += f" - Affiliations: {', '.join(institutions)}"
                all_institutions.update(institutions)
            author_lines.append(author_str)
        
        # Build topic hierarchy string
        topic_lines = []
        for topic in topics[:5]:  # Top 5 topics
            topic_name = topic.get("name", "")
            domain = topic.get("domain_name", "")
            field = topic.get("field_name", "")
            subfield = topic.get("subfield_name", "")
            score = topic.get("score", 0)
            
            hierarchy_parts = [p for p in [domain, field, subfield, topic_name] if p]
            hierarchy_str = " > ".join(hierarchy_parts)
            
            is_primary = topic.get("openalex_id") == primary_topic_id
            primary_marker = " [PRIMARY]" if is_primary else ""
            
            topic_lines.append(f"- {hierarchy_str}{primary_marker} (relevance: {score:.2f})")
        
        # Build SDG string
        sdg_lines = []
        for sdg in sdgs:
            sdg_name = sdg.get("display_name", "")
            sdg_score = sdg.get("score", 0)
            sdg_lines.append(f"- {sdg_name} (relevance: {sdg_score:.2f})")
        
        # Build institutions list
        institutions_list = list(all_institutions)
        
        content = f"""RESEARCH PAPER

OpenAlex ID: {openalex_id}
Title: {title}
Type: {paper_type if paper_type else 'Article'}

Authors:
{chr(10).join(author_lines) if author_lines else 'Not specified'}

Institutions:
{chr(10).join(['- ' + inst for inst in institutions_list]) if institutions_list else 'Not specified'}

Publication Date: {publication_date} ({publication_year})
Journal/Source: {source if source else 'Not specified'}
DOI: {doi if doi else 'Not available'}
PDF Link: {pdf_url if pdf_url else 'Not available'}
Citations: {cited_by}

Abstract:
{abstract if abstract else 'No abstract available.'}

Research Topics (OpenAlex Taxonomy):
{chr(10).join(topic_lines) if topic_lines else 'Not specified'}

Sustainable Development Goals:
{chr(10).join(sdg_lines) if sdg_lines else 'Not classified'}
"""
        return content.strip()
    
    def paper_to_entity(self, paper: dict) -> Paper:
        """
        Convert OpenAlex paper data to a Paper entity model.
        
        Args:
            paper: Paper dict from OpenAlexService
            
        Returns:
            Paper Pydantic model instance
        """
        return Paper(
            openalex_id=paper.get("id", ""),
            title=paper.get("title", "Untitled"),
            abstract=paper.get("abstract", ""),
            doi=paper.get("doi"),
            pdf_url=paper.get("pdf_url"),
            publication_date=paper.get("publication_date"),
            publication_year=paper.get("publication_year"),
            type=paper.get("type"),
            source_name=paper.get("source"),
            oa_status=paper.get("oa_status"),
            is_oa=paper.get("is_oa", True),
            cited_by_count=paper.get("cited_by_count", 0),
            author_ids=[a.get("openalex_id", "") for a in paper.get("authors", [])],
            institution_ids=paper.get("institution_ids", []),
            topic_ids=paper.get("topic_ids", []),
            primary_topic_id=paper.get("primary_topic_id"),
            sdg_ids=paper.get("sdg_ids", [])
        )
    
    def topic_to_entity(self, topic: dict) -> Topic:
        """
        Convert OpenAlex topic data to a Topic entity model.
        
        Args:
            topic: Topic dict from OpenAlexService
            
        Returns:
            Topic Pydantic model instance
        """
        return Topic(
            openalex_id=topic.get("openalex_id"),
            name=topic.get("name", ""),
            level=TopicLevel.TOPIC,
            description=topic.get("description"),
            keywords=topic.get("keywords", []),
            domain_id=topic.get("domain_id"),
            domain_name=topic.get("domain_name"),
            field_id=topic.get("field_id"),
            field_name=topic.get("field_name"),
            subfield_id=topic.get("subfield_id"),
            subfield_name=topic.get("subfield_name"),
            wikidata_id=topic.get("wikidata_id")
        )
    
    # ============== WEBSITE PAGE INGESTION ==============
    
    async def ingest_website_page(self, page: dict):
        """
        Ingest a website page into the knowledge graph.
        
        Args:
            page: Page data from Tavily (must include url, title, content, content_hash)
        """
        if not self.graphiti:
            raise RuntimeError("Graphiti not initialized")
        
        title = page.get("title", "Untitled Page")
        content = page.get("content", "")
        url = page.get("url", "")
        content_hash = page.get("content_hash", "")
        crawled_at = page.get("crawled_at", datetime.now().isoformat())
        page_type = page.get("type", "html")
        
        logger.info(f"Ingesting website page: {title[:50]}...")
        
        # Format content for entity extraction
        episode_content = self._format_webpage_content(page)
        
        logger.debug(f"Content length: {len(episode_content)} chars")
        
        # Add episode to Graphiti WITH CUSTOM ENTITY/EDGE TYPES
        await self.graphiti.add_episode(
            name=title,
            episode_body=episode_content,
            source=EpisodeType.text,
            reference_time=datetime.now(),
            source_description=f"teagasc.ie|{url}|{content_hash}|{page_type}",
            group_id=GROUP_WEBSITE_PAGES,
            # CRITICAL: Pass custom types for proper entity/edge extraction
            entity_types=ENTITY_TYPES,
            edge_types=EDGE_TYPES,
            edge_type_map=EDGE_TYPE_MAP,
        )
        logger.info(f"Website page added: {url}")
    
    def _format_webpage_content(self, page: dict) -> str:
        """
        Format webpage data into structured content for entity extraction.
        
        Includes extracted topics and their matched OpenAlex topics for
        better entity/relationship extraction by Graphiti.
        """
        title = page.get("title", "Untitled")
        content = page.get("content", "")
        url = page.get("url", "")
        page_type = page.get("type", "html")
        
        # Get extracted topics
        extracted_topics = page.get("extracted_topics", [])
        topic_matches = page.get("topic_matches", [])
        matched_topic_ids = page.get("matched_topic_ids", [])
        
        content_label = "PDF Document Content" if page_type == "pdf" else "Web Page Content"
        
        # Build topics section
        topics_section = ""
        if extracted_topics or topic_matches:
            topic_lines = []
            
            # If we have full match info
            if topic_matches:
                for match in topic_matches:
                    extracted = match.get("extracted_topic", "")
                    matched_name = match.get("matched_openalex_name", "")
                    matched_id = match.get("matched_openalex_id", "")
                    score = match.get("match_score", 0)
                    
                    if matched_name:
                        topic_lines.append(f"- {extracted} → {matched_name} (OpenAlex: {matched_id}, score: {score:.2f})")
                    else:
                        topic_lines.append(f"- {extracted}")
            else:
                # Just extracted topic names
                for topic in extracted_topics:
                    topic_lines.append(f"- {topic}")
            
            if topic_lines:
                topics_section = f"""
Identified Topics:
{chr(10).join(topic_lines)}

Linked OpenAlex Topic IDs: {', '.join(matched_topic_ids) if matched_topic_ids else 'None'}
"""
        
        formatted = f"""TEAGASC WEBSITE {content_label.upper()}

Title: {title}
URL: {url}
Type: {page_type.upper()}
{topics_section}
Content:
{content}
"""
        return formatted.strip()
    
    def webpage_to_entity(self, page: dict) -> WebPage:
        """
        Convert Tavily page data to a WebPage entity model.
        
        Args:
            page: Page dict from TavilyService
            
        Returns:
            WebPage Pydantic model instance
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
    
    # ============== DATABASE QUERY METHODS ==============
    
    async def get_crawled_pages(self) -> list[dict]:
        """Get all crawled website pages from the database."""
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        try:
            # Use parameterized query to prevent injection
            query = """
                MATCH (e:Episodic) 
                WHERE e.group_id = $group_id OR e.source_description STARTS WITH 'teagasc.ie|'
                RETURN e.uuid as uuid, e.name as name, e.source_description as source_description,
                       e.created_at as created_at, e.group_id as group_id
                ORDER BY e.created_at DESC
            """
            records, _, _ = await self.driver.execute_query(
                query, 
                parameters={"group_id": GROUP_WEBSITE_PAGES}
            )
            
            pages = []
            for record in records or []:
                source_desc = record.get("source_description", "")
                parts = source_desc.split("|")
                
                # Parse new format: teagasc.ie|url|hash|type
                url = parts[1] if len(parts) > 1 else ""
                content_hash = parts[2] if len(parts) > 2 else ""
                page_type = parts[3] if len(parts) > 3 else "html"
                
                pages.append({
                    "uuid": record.get("uuid", ""),
                    "title": record.get("name", ""),
                    "url": url,
                    "content_hash": content_hash,
                    "crawled_at": str(record.get("created_at", "")),
                    "type": page_type,
                })
            
            return pages
        except Exception as e:
            logger.error(f"Error getting crawled pages: {e}")
            return []
    
    async def get_crawled_urls_with_hashes(self) -> dict[str, str]:
        """Get a mapping of crawled URLs to their content hashes."""
        pages = await self.get_crawled_pages()
        return {page["url"]: page["content_hash"] for page in pages if page["url"]}
    
    async def get_ingested_paper_ids(self) -> set[str]:
        """
        Get all OpenAlex IDs of papers currently in the database.
        
        Returns:
            Set of OpenAlex work IDs (e.g., {'W2741809807', 'W3045823418'})
        """
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        try:
            query = """
                MATCH (e:Episodic) 
                WHERE e.group_id = $group_id OR e.source_description STARTS WITH 'openalex:'
                RETURN e.source_description as source_description
            """
            records, _, _ = await self.driver.execute_query(
                query,
                parameters={"group_id": GROUP_RESEARCH_PAPERS}
            )
            
            paper_ids = set()
            for record in records or []:
                source_desc = record.get("source_description", "")
                # Parse format: openalex:W123|doi:10.xxx or just openalex:W123
                if source_desc.startswith("openalex:"):
                    # Extract the ID part
                    id_part = source_desc.split("|")[0]  # Get openalex:W123
                    openalex_id = id_part.replace("openalex:", "")
                    paper_ids.add(openalex_id)
            
            return paper_ids
        except Exception as e:
            logger.error(f"Error getting ingested paper IDs: {e}")
            return set()
    
    async def find_new_papers(self, papers_from_api: list[dict]) -> list[dict]:
        """
        Compare API results against database to find new papers.
        
        Args:
            papers_from_api: List of papers from OpenAlex API
            
        Returns:
            List of papers not yet in the database
        """
        existing_ids = await self.get_ingested_paper_ids()
        
        new_papers = []
        for paper in papers_from_api:
            paper_id = paper.get("id", "")
            if paper_id and paper_id not in existing_ids:
                new_papers.append(paper)
        
        return new_papers
    
    async def check_for_changes(self, new_pages: list[dict]) -> dict:
        """
        Compare new pages against existing database to detect changes.
        
        Args:
            new_pages: List of newly crawled pages with content_hash
            
        Returns:
            Dict with new, updated, and unchanged page lists
        """
        existing_hashes = await self.get_crawled_urls_with_hashes()
        
        new_urls = []
        updated_urls = []
        unchanged_urls = []
        
        for page in new_pages:
            url = page.get("url", "")
            new_hash = page.get("content_hash", "")
            
            if not url:
                continue
            
            if url not in existing_hashes:
                new_urls.append(page)
            elif existing_hashes[url] != new_hash:
                updated_urls.append(page)
            else:
                unchanged_urls.append(page)
        
        return {
            "new": new_urls,
            "updated": updated_urls,
            "unchanged": unchanged_urls,
            "summary": {
                "new_count": len(new_urls),
                "updated_count": len(updated_urls),
                "unchanged_count": len(unchanged_urls),
                "total_in_database": len(existing_hashes)
            }
        }
    
    async def delete_page_by_url(self, url: str):
        """Delete a website page episode by URL."""
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        # Use parameterized query to prevent injection
        query = "MATCH (e:Episodic) WHERE e.source_description CONTAINS $url DETACH DELETE e"
        await self.driver.execute_query(query, parameters={"url": url})
    
    async def delete_paper_by_id(self, openalex_id: str):
        """Delete a research paper episode by OpenAlex ID."""
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        # Use parameterized query to prevent injection
        prefix = f"openalex:{openalex_id}"
        query = "MATCH (e:Episodic) WHERE e.source_description STARTS WITH $prefix DETACH DELETE e"
        await self.driver.execute_query(query, parameters={"prefix": prefix})
    
    # ============== STATISTICS METHODS ==============
    
    async def get_stats(self) -> dict:
        """Get statistics about the knowledge graph."""
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        try:
            total_episodes = 0
            total_nodes = 0
            total_edges = 0
            research_papers = 0
            website_pages = 0
            
            # Count total episodes
            try:
                records, _, _ = await self.driver.execute_query(
                    "MATCH (e:Episodic) RETURN count(e) as count"
                )
                if records and len(records) > 0:
                    total_episodes = records[0].get("count", 0)
            except Exception:
                pass
            
            # Count entity nodes
            try:
                records, _, _ = await self.driver.execute_query(
                    "MATCH (n:Entity) RETURN count(n) as count"
                )
                if records and len(records) > 0:
                    total_nodes = records[0].get("count", 0)
            except Exception:
                pass
            
            # Count edges/relationships
            try:
                records, _, _ = await self.driver.execute_query(
                    "MATCH ()-[r:RELATES_TO]->() RETURN count(r) as count"
                )
                if records and len(records) > 0:
                    total_edges = records[0].get("count", 0)
            except Exception:
                pass
            
            # Count research papers (by group_id or source_description)
            try:
                query = """
                    MATCH (e:Episodic) 
                    WHERE e.group_id = $group_id OR e.source_description STARTS WITH 'openalex:'
                    RETURN count(e) as count
                """
                records, _, _ = await self.driver.execute_query(
                    query,
                    parameters={"group_id": GROUP_RESEARCH_PAPERS}
                )
                if records and len(records) > 0:
                    research_papers = records[0].get("count", 0)
            except Exception:
                pass
            
            # Count website pages (by group_id or source_description)
            try:
                query = """
                    MATCH (e:Episodic) 
                    WHERE e.group_id = $group_id OR e.source_description STARTS WITH 'teagasc.ie|'
                    RETURN count(e) as count
                """
                records, _, _ = await self.driver.execute_query(
                    query,
                    parameters={"group_id": GROUP_WEBSITE_PAGES}
                )
                if records and len(records) > 0:
                    website_pages = records[0].get("count", 0)
            except Exception:
                pass
            
            return {
                "total_episodes": total_episodes,
                "total_nodes": total_nodes,
                "total_edges": total_edges,
                "research_papers": research_papers,
                "website_pages": website_pages
            }
        except Exception as e:
            logger.error(f"Stats error: {e}")
            return {
                "total_episodes": 0,
                "total_nodes": 0,
                "total_edges": 0,
                "research_papers": 0,
                "website_pages": 0
            }
    
    async def list_episodes(
        self,
        source_type: Optional[str] = None,
        limit: int = 50,
        offset: int = 0
    ) -> list[dict]:
        """List episodes in the database."""
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        # Ensure limit is a safe integer
        limit = max(1, min(500, int(limit)))
        offset = max(0, int(offset))
        
        try:
            if source_type == "research":
                query = """
                    MATCH (e:Episodic) 
                    WHERE e.group_id = $group_id OR e.source_description STARTS WITH 'openalex:'
                    RETURN e.uuid as uuid, e.name as name, e.source_description as source_description, 
                           e.created_at as created_at, e.content as content, e.group_id as group_id
                    ORDER BY e.created_at DESC
                    SKIP $offset LIMIT $limit
                """
                params = {"group_id": GROUP_RESEARCH_PAPERS, "limit": limit, "offset": offset}
            elif source_type == "website":
                query = """
                    MATCH (e:Episodic) 
                    WHERE e.group_id = $group_id OR e.source_description STARTS WITH 'teagasc.ie|'
                    RETURN e.uuid as uuid, e.name as name, e.source_description as source_description,
                           e.created_at as created_at, e.content as content, e.group_id as group_id
                    ORDER BY e.created_at DESC
                    SKIP $offset LIMIT $limit
                """
                params = {"group_id": GROUP_WEBSITE_PAGES, "limit": limit, "offset": offset}
            else:
                query = """
                    MATCH (e:Episodic) 
                    RETURN e.uuid as uuid, e.name as name, e.source_description as source_description,
                           e.created_at as created_at, e.content as content, e.group_id as group_id
                    ORDER BY e.created_at DESC
                    SKIP $offset LIMIT $limit
                """
                params = {"limit": limit, "offset": offset}
            
            records, _, _ = await self.driver.execute_query(query, parameters=params)
            
            episodes = []
            for record in records or []:
                source_desc = record.get("source_description", "")
                group_id = record.get("group_id", "")
                content = record.get("content", "") or ""
                
                # Determine source type
                if group_id == GROUP_RESEARCH_PAPERS or source_desc.startswith("openalex:"):
                    ep_source_type = "research"
                elif group_id == GROUP_WEBSITE_PAGES or source_desc.startswith("teagasc.ie|"):
                    ep_source_type = "website"
                else:
                    ep_source_type = "unknown"
                
                episodes.append({
                    "uuid": record.get("uuid", ""),
                    "name": record.get("name", ""),
                    "source_type": ep_source_type,
                    "created_at": str(record.get("created_at", "")),
                    "content_preview": content[:200] + "..." if len(content) > 200 else content
                })
            
            return episodes
        except Exception as e:
            logger.error(f"List episodes error: {e}", exc_info=True)
            return []
    
    async def delete_episode(self, episode_uuid: str):
        """Delete an episode from the database."""
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        # Use parameterized query to prevent injection
        query = "MATCH (e:Episodic {uuid: $uuid}) DETACH DELETE e"
        await self.driver.execute_query(query, parameters={"uuid": episode_uuid})
    
    async def get_graph_data(self, limit: int = 100) -> dict:
        """Get graph data for visualization."""
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        # Ensure limit is a safe integer
        limit = max(1, min(1000, int(limit)))
        
        try:
            # Get nodes with parameterized limit
            node_records, _, _ = await self.driver.execute_query(
                "MATCH (n:Entity) RETURN n.uuid as uuid, n.name as name, labels(n) as labels LIMIT $limit",
                parameters={"limit": limit}
            )
            
            nodes = []
            for record in node_records or []:
                labels = record.get("labels", [])
                node_type = labels[0] if labels else "entity"
                nodes.append({
                    "id": record.get("uuid", ""),
                    "label": record.get("name", ""),
                    "type": node_type
                })
            
            # Get edges with parameterized limit
            edge_records, _, _ = await self.driver.execute_query(
                """
                MATCH (a:Entity)-[r:RELATES_TO]->(b:Entity) 
                RETURN a.uuid as source, b.uuid as target, r.name as label, type(r) as rel_type
                LIMIT $limit
                """,
                parameters={"limit": limit}
            )
            
            edges = []
            for record in edge_records or []:
                edges.append({
                    "source": record.get("source", ""),
                    "target": record.get("target", ""),
                    "label": record.get("label", record.get("rel_type", "relates_to"))
                })
            
            return {"nodes": nodes, "edges": edges}
        except Exception as e:
            logger.error(f"Graph data error: {e}", exc_info=True)
            return {"nodes": [], "edges": []}
    
    # ============== STRUCTURED ENTITY METHODS ==============
    
    async def ingest_website_page_with_topics(self, page: dict):
        """
        Ingest a website page with topic extraction enabled.
        
        This method extracts topics from the page content using OpenAI,
        matches them to OpenAlex topics, and then ingests the enriched
        page into the knowledge graph.
        
        Args:
            page: Page dict from TavilyService
        """
        from services.tavily_service import TavilyService
        
        tavily_service = TavilyService()
        
        # Extract and match topics if not already done
        if not page.get("extracted_topics"):
            page = await tavily_service.extract_topics_for_page(page, match_to_openalex=True)
        
        # Ingest the enriched page
        await self.ingest_website_page(page)
    
    def get_entity_types_info(self) -> dict:
        """
        Get information about the custom entity types in use.
        
        Returns:
            Dict with entity type names and their field definitions
        """
        return {
            "entity_types": list(ENTITY_TYPES.keys()),
            "edge_types": [e.value for e in EdgeType],
            "edge_specs": EDGE_TYPE_SPECS,
            "groups": {
                "research_papers": GROUP_RESEARCH_PAPERS,
                "website_pages": GROUP_WEBSITE_PAGES,
                "topics": GROUP_TOPICS,
                "authors": GROUP_AUTHORS,
                "institutions": GROUP_INSTITUTIONS,
            }
        }
    
    async def get_topics_in_database(self) -> List[dict]:
        """
        Get all topics currently in the knowledge graph.
        
        Returns:
            List of topic dicts extracted from entity nodes
        """
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        try:
            # Query for entity nodes that appear to be topics
            # Topics are typically connected via HAS_TOPIC edges
            query = """
                MATCH (t:Entity)
                WHERE t.name CONTAINS 'Topic' OR t.name CONTAINS 'topic'
                   OR exists((t)<-[:RELATES_TO {name: 'HAS_TOPIC'}]-())
                RETURN t.uuid as uuid, t.name as name, properties(t) as props
                LIMIT 500
            """
            records, _, _ = await self.driver.execute_query(query)
            
            topics = []
            for record in records or []:
                topics.append({
                    "uuid": record.get("uuid", ""),
                    "name": record.get("name", ""),
                    "properties": record.get("props", {})
                })
            
            return topics
        except Exception as e:
            logger.error(f"Error getting topics: {e}")
            return []
    
    async def search_by_topic(
        self,
        topic_name: str,
        num_results: int = 10
    ) -> List[dict]:
        """
        Search for papers and pages related to a specific topic.
        
        Args:
            topic_name: Topic name to search for
            num_results: Max results to return
            
        Returns:
            List of related content items
        """
        if not self.graphiti:
            raise RuntimeError("Graphiti not initialized")
        
        # Use Graphiti search with topic-focused query
        query = f"research about {topic_name} topic"
        
        return await self.search(query, num_results=num_results)
    
    # ============== GRAPH INSPECTION & VALIDATION ==============
    
    async def analyze_graph_structure(self) -> dict:
        """
        Analyze the graph structure to verify relationships are working.
        
        Returns detailed breakdown of entity types, edge types, and connectivity.
        """
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        try:
            analysis = {
                "entity_types": {},
                "edge_types": {},
                "connectivity": {},
                "samples": {}
            }
            
            # 1. Count entity types by analyzing their relationships
            # Entities are categorized based on incoming/outgoing edge types
            
            # Get all entities with their relationships
            entity_query = """
                MATCH (e:Entity)
                OPTIONAL MATCH (paper:Episodic)-[r:RELATES_TO]->(e)
                WHERE paper.group_id = 'research_papers'
                RETURN 
                    e.uuid as uuid,
                    e.name as name,
                    collect(DISTINCT r.name) as incoming_relationships
                LIMIT 500
            """
            entity_records, _, _ = await self.driver.execute_query(entity_query)
            
            # Categorize entities based on relationships
            entity_categories = {
                "authors": set(),
                "institutions": set(),
                "topics": set(),
                "concepts": set(),
                "sdgs": set(),
                "other": set()
            }
            
            entity_samples = {
                "authors": [],
                "institutions": [],
                "topics": [],
                "concepts": [],
                "sdgs": []
            }
            
            for record in entity_records or []:
                name = record.get("name", "")
                uuid = record.get("uuid", "")
                relationships = record.get("incoming_relationships", [])
                
                # Join all relationship names into one string for easier matching
                rel_string = " ".join([str(r).lower() if r else "" for r in relationships])
                
                categorized = False
                
                # Categorize based on relationship types
                if any(keyword in rel_string for keyword in ["author", "written", "co-author", "coauthor"]):
                    entity_categories["authors"].add(uuid)
                    if len(entity_samples["authors"]) < 5:
                        entity_samples["authors"].append({"name": name, "relationships": relationships[:3]})
                    categorized = True
                
                if any(keyword in rel_string for keyword in ["institution", "affiliation", "university", "laboratory"]):
                    entity_categories["institutions"].add(uuid)
                    if len(entity_samples["institutions"]) < 5:
                        entity_samples["institutions"].append({"name": name, "relationships": relationships[:3]})
                    categorized = True
                
                if any(keyword in rel_string for keyword in ["topic", "research area", "field", "domain"]):
                    entity_categories["topics"].add(uuid)
                    if len(entity_samples["topics"]) < 5:
                        entity_samples["topics"].append({"name": name, "relationships": relationships[:3]})
                    categorized = True
                
                if any(keyword in rel_string for keyword in ["sdg", "sustainable development goal", "goal"]):
                    entity_categories["sdgs"].add(uuid)
                    if len(entity_samples["sdgs"]) < 5:
                        entity_samples["sdgs"].append({"name": name, "relationships": relationships[:3]})
                    categorized = True
                
                if any(keyword in rel_string for keyword in ["concept", "method", "measure", "analysis", "technique"]):
                    entity_categories["concepts"].add(uuid)
                    if len(entity_samples["concepts"]) < 5:
                        entity_samples["concepts"].append({"name": name, "relationships": relationships[:3]})
                    categorized = True
                
                # Also check entity name patterns for topics/institutions
                name_lower = name.lower()
                if not categorized:
                    if any(keyword in name_lower for keyword in ["university", "institute", "college", "teagasc", "laboratory", "school"]):
                        entity_categories["institutions"].add(uuid)
                        if len(entity_samples["institutions"]) < 5:
                            entity_samples["institutions"].append({"name": name, "note": "matched by name pattern"})
                        categorized = True
                
                if not categorized:
                    entity_categories["other"].add(uuid)
            
            analysis["entity_types"] = {
                "authors": len(entity_categories["authors"]),
                "institutions": len(entity_categories["institutions"]),
                "topics": len(entity_categories["topics"]),
                "concepts": len(entity_categories["concepts"]),
                "sdgs": len(entity_categories["sdgs"]),
                "other": len(entity_categories["other"]),
                "total": len(entity_records)
            }
            
            analysis["entity_samples"] = entity_samples
            
            # 2. Count edge types
            edge_query = """
                MATCH ()-[r]->()
                RETURN type(r) as rel_type, r.name as rel_name, count(*) as count
                ORDER BY count DESC
            """
            edge_records, _, _ = await self.driver.execute_query(edge_query)
            
            edge_breakdown = {}
            for record in edge_records or []:
                rel_type = record.get("rel_type", "UNKNOWN")
                rel_name = record.get("rel_name", "")
                count = record.get("count", 0)
                
                if rel_name:
                    edge_breakdown[f"{rel_type}:{rel_name}"] = count
                else:
                    edge_breakdown[rel_type] = count
            
            analysis["edge_types"] = edge_breakdown
            
            # 3. Check connectivity patterns (papers to topics, authors, etc.)
            connectivity_checks = []
            
            # Check for paper-to-topic relationships
            paper_topic_query = """
                MATCH (paper:Episodic)-[r:RELATES_TO]->(topic:Entity)
                WHERE paper.group_id = 'research_papers' 
                  AND (topic.name CONTAINS 'topic' OR topic.name CONTAINS 'Topic')
                RETURN count(DISTINCT paper) as papers_with_topics, count(DISTINCT topic) as unique_topics
            """
            try:
                records, _, _ = await self.driver.execute_query(paper_topic_query)
                if records:
                    connectivity_checks.append({
                        "type": "papers_to_topics",
                        "papers_with_topics": records[0].get("papers_with_topics", 0),
                        "unique_topics": records[0].get("unique_topics", 0)
                    })
            except Exception:
                pass
            
            # Check for paper-to-author relationships
            paper_author_query = """
                MATCH (paper:Episodic)-[r:RELATES_TO]->(author:Entity)
                WHERE paper.group_id = 'research_papers'
                  AND (r.name CONTAINS 'author' OR r.name CONTAINS 'written')
                RETURN count(DISTINCT paper) as papers_with_authors, count(DISTINCT author) as unique_authors
            """
            try:
                records, _, _ = await self.driver.execute_query(paper_author_query)
                if records:
                    connectivity_checks.append({
                        "type": "papers_to_authors",
                        "papers_with_authors": records[0].get("papers_with_authors", 0),
                        "unique_authors": records[0].get("unique_authors", 0)
                    })
            except Exception:
                pass
            
            analysis["connectivity"] = connectivity_checks
            
            # 4. Get sample entities and their relationships
            sample_query = """
                MATCH (paper:Episodic)-[r:RELATES_TO]->(entity:Entity)
                WHERE paper.group_id = 'research_papers'
                RETURN 
                    paper.name as paper_title,
                    r.name as relationship,
                    entity.name as entity_name,
                    type(r) as rel_type
                LIMIT 20
            """
            sample_records, _, _ = await self.driver.execute_query(sample_query)
            
            samples = []
            for record in sample_records or []:
                samples.append({
                    "paper": record.get("paper_title", "")[:80],
                    "relationship": record.get("relationship", ""),
                    "entity": record.get("entity_name", "")[:50],
                    "rel_type": record.get("rel_type", "")
                })
            
            analysis["samples"] = samples
            
            return analysis
            
        except Exception as e:
            logger.error(f"Error analyzing graph: {e}", exc_info=True)
            return {"error": str(e)}
    
    async def verify_paper_relationships(self, paper_title: str = None) -> dict:
        """
        Verify that a specific paper has all expected relationships.
        
        Args:
            paper_title: Optional paper title to inspect. If None, inspects first paper.
            
        Returns:
            Dict with paper info and all its relationships
        """
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        try:
            # Find a paper using parameterized query
            if paper_title:
                paper_query = """
                    MATCH (p:Episodic)
                    WHERE p.group_id = $group_id AND p.name CONTAINS $title
                    RETURN p.uuid as uuid, p.name as name, p.source_description as source_desc
                    LIMIT 1
                """
                paper_records, _, _ = await self.driver.execute_query(
                    paper_query,
                    parameters={"group_id": GROUP_RESEARCH_PAPERS, "title": paper_title[:50]}
                )
            else:
                paper_query = """
                    MATCH (p:Episodic)
                    WHERE p.group_id = $group_id
                    RETURN p.uuid as uuid, p.name as name, p.source_description as source_desc
                    LIMIT 1
                """
                paper_records, _, _ = await self.driver.execute_query(
                    paper_query,
                    parameters={"group_id": GROUP_RESEARCH_PAPERS}
                )
            
            if not paper_records:
                return {"error": "No research papers found"}
            
            paper = paper_records[0]
            paper_uuid = paper.get("uuid", "")
            
            # Get all relationships for this paper using parameterized query
            rel_query = """
                MATCH (p:Episodic {uuid: $uuid})-[r:RELATES_TO]->(e:Entity)
                RETURN 
                    r.name as relationship_name,
                    r.fact as fact,
                    e.name as entity_name,
                    e.entity_type as entity_type,
                    labels(e) as labels
                ORDER BY r.name
            """
            
            rel_records, _, _ = await self.driver.execute_query(
                rel_query,
                parameters={"uuid": paper_uuid}
            )
            
            # Categorize relationships
            relationships = {
                "authors": [],
                "institutions": [],
                "topics": [],
                "sdgs": [],
                "concepts": [],
                "other": []
            }
            
            for record in rel_records or []:
                rel_name = record.get("relationship_name", "").lower()
                entity_name = record.get("entity_name", "")
                fact = record.get("fact", "")
                
                rel_info = {
                    "relationship": record.get("relationship_name", ""),
                    "entity": entity_name,
                    "fact": fact[:100] if fact else ""
                }
                
                # Categorize
                if "author" in rel_name or "written" in rel_name or "published" in rel_name:
                    relationships["authors"].append(rel_info)
                elif "institution" in rel_name or "affiliation" in rel_name or "university" in entity_name.lower():
                    relationships["institutions"].append(rel_info)
                elif "topic" in rel_name or "topic" in entity_name.lower() or "research" in rel_name:
                    relationships["topics"].append(rel_info)
                elif "sdg" in entity_name.lower() or "goal" in entity_name.lower():
                    relationships["sdgs"].append(rel_info)
                elif "concept" in rel_name or "method" in rel_name:
                    relationships["concepts"].append(rel_info)
                else:
                    relationships["other"].append(rel_info)
            
            return {
                "paper": {
                    "uuid": paper_uuid,
                    "title": paper.get("name", ""),
                    "source": paper.get("source_desc", "")
                },
                "relationships": relationships,
                "summary": {
                    "total_relationships": len(rel_records),
                    "authors": len(relationships["authors"]),
                    "institutions": len(relationships["institutions"]),
                    "topics": len(relationships["topics"]),
                    "sdgs": len(relationships["sdgs"]),
                    "concepts": len(relationships["concepts"]),
                    "other": len(relationships["other"])
                }
            }
            
        except Exception as e:
            logger.error(f"Error verifying paper relationships: {e}", exc_info=True)
            return {"error": str(e)}
    
    async def get_topic_hierarchy_sample(self) -> List[dict]:
        """
        Get sample topics and their hierarchies to verify topic structure.
        
        Returns:
            List of topics with their domain/field/subfield relationships
        """
        if not self.driver:
            raise RuntimeError("Graphiti not initialized")
        
        try:
            # Find entities that represent topics and their hierarchies
            query = """
                MATCH (topic:Entity)
                WHERE topic.name CONTAINS 'topic' OR topic.name CONTAINS 'Topic'
                   OR topic.name CONTAINS 'domain' OR topic.name CONTAINS 'field'
                OPTIONAL MATCH (topic)-[r:RELATES_TO]->(parent:Entity)
                WHERE r.name CONTAINS 'domain' OR r.name CONTAINS 'field' OR r.name CONTAINS 'subfield'
                RETURN 
                    topic.name as topic_name,
                    collect({
                        relationship: r.name,
                        parent: parent.name
                    }) as hierarchy
                LIMIT 20
            """
            
            records, _, _ = await self.driver.execute_query(query)
            
            topics = []
            for record in records or []:
                topic_info = {
                    "topic": record.get("topic_name", ""),
                    "hierarchy": [h for h in record.get("hierarchy", []) if h.get("parent")]
                }
                if topic_info["topic"]:
                    topics.append(topic_info)
            
            return topics
            
        except Exception as e:
            logger.error(f"Error getting topic hierarchy: {e}")
            return []