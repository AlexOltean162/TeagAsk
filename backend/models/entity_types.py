"""
Custom Entity Types for Graphiti Knowledge Graph.

These Pydantic models define the structure of entities in the knowledge graph.
Topics are the central entity linking research papers and web content.
"""

from pydantic import BaseModel, Field
from typing import List, Optional
from datetime import date
from enum import Enum


class TopicLevel(str, Enum):
    """Hierarchy level of a topic in OpenAlex taxonomy."""
    DOMAIN = "domain"
    FIELD = "field"
    SUBFIELD = "subfield"
    TOPIC = "topic"


class Topic(BaseModel):
    """
    Central entity representing a research topic.
    
    Topics form a hierarchy: Domain → Field → Subfield → Topic.
    These are sourced from OpenAlex or extracted from content via OpenAI.
    """
    openalex_id: Optional[str] = Field(None, description="OpenAlex topic ID (e.g., T12345)")
    display_name: str = Field(..., description="Display name of the topic")
    level: TopicLevel = Field(default=TopicLevel.TOPIC, description="Hierarchy level")
    description: Optional[str] = Field(None, description="Topic description")
    keywords: List[str] = Field(default_factory=list, description="Associated keywords")
    
    # Hierarchy references (IDs to parent levels)
    domain_id: Optional[str] = Field(None, description="Parent domain OpenAlex ID")
    domain_name: Optional[str] = Field(None, description="Parent domain name")
    field_id: Optional[str] = Field(None, description="Parent field OpenAlex ID")
    field_name: Optional[str] = Field(None, description="Parent field name")
    subfield_id: Optional[str] = Field(None, description="Parent subfield OpenAlex ID")
    subfield_name: Optional[str] = Field(None, description="Parent subfield name")
    
    # Wikidata reference
    wikidata_id: Optional[str] = Field(None, description="Wikidata entity ID")
    
    class Config:
        json_schema_extra = {
            "example": {
                "openalex_id": "T12345",
                "display_name": "Gut Microbiome",
                "level": "topic",
                "description": "Study of microorganisms in the digestive tract",
                "keywords": ["microbiome", "gut bacteria", "intestinal flora"],
                "domain_id": "D1",
                "domain_name": "Life Sciences",
                "field_id": "F1",
                "field_name": "Biology",
                "subfield_id": "S1",
                "subfield_name": "Microbiology"
            }
        }


class SDG(BaseModel):
    """
    Sustainable Development Goal entity from OpenAlex.
    
    OpenAlex classifies works by their relevance to UN SDGs.
    """
    sdg_id: str = Field(..., description="SDG identifier (e.g., 'sdg-2' for Zero Hunger)")
    sdg_name: str = Field(..., description="Full SDG name")
    score: float = Field(default=0.0, description="Relevance score (0-1)")
    
    class Config:
        json_schema_extra = {
            "example": {
                "sdg_id": "sdg-2",
                "sdg_name": "Zero Hunger",
                "score": 0.85
            }
        }


class Author(BaseModel):
    """
    Research paper author entity.
    """
    openalex_id: Optional[str] = Field(None, description="OpenAlex author ID")
    author_name: str = Field(..., description="Author display name")
    orcid: Optional[str] = Field(None, description="ORCID identifier")
    
    # Current affiliations (list of institution IDs)
    institution_ids: List[str] = Field(default_factory=list, description="Affiliated institution IDs")
    institution_names: List[str] = Field(default_factory=list, description="Affiliated institution names")
    
    # Stats
    works_count: Optional[int] = Field(None, description="Total works count")
    cited_by_count: Optional[int] = Field(None, description="Total citations")
    
    class Config:
        json_schema_extra = {
            "example": {
                "openalex_id": "A123456789",
                "author_name": "John Smith",
                "orcid": "0000-0001-2345-6789",
                "institution_ids": ["I141766778"],
                "institution_names": ["Teagasc"]
            }
        }


class Institution(BaseModel):
    """
    Research institution entity.
    """
    openalex_id: str = Field(..., description="OpenAlex institution ID")
    institution_name: str = Field(..., description="Institution display name")
    ror_id: Optional[str] = Field(None, description="ROR (Research Organization Registry) ID")
    country: Optional[str] = Field(None, description="Country code")
    country_name: Optional[str] = Field(None, description="Country name")
    inst_type: Optional[str] = Field(None, description="Institution type (e.g., education, company)")
    
    # Lineage (parent institutions)
    lineage_ids: List[str] = Field(default_factory=list, description="Parent institution IDs in hierarchy")
    
    class Config:
        json_schema_extra = {
            "example": {
                "openalex_id": "I141766778",
                "institution_name": "Teagasc",
                "ror_id": "0487xnh13",
                "country": "IE",
                "country_name": "Ireland",
                "inst_type": "government"
            }
        }


class Paper(BaseModel):
    """
    Research paper entity from OpenAlex.
    
    Includes only papers with abstracts available.
    """
    openalex_id: str = Field(..., description="OpenAlex work ID (e.g., W2741809807)")
    paper_title: str = Field(..., description="Paper title")
    abstract: str = Field(..., description="Paper abstract text")
    
    # Identifiers
    doi: Optional[str] = Field(None, description="DOI (Digital Object Identifier)")
    
    # Publication info
    publication_date: Optional[str] = Field(None, description="Publication date (YYYY-MM-DD)")
    publication_year: Optional[int] = Field(None, description="Publication year")
    work_type: Optional[str] = Field(None, description="Work type (article, review, etc.)")
    source_name: Optional[str] = Field(None, description="Journal/source name")
    
    # Open Access
    pdf_url: Optional[str] = Field(None, description="Direct PDF URL if available")
    oa_status: Optional[str] = Field(None, description="OA status: gold, green, hybrid, bronze, closed")
    is_oa: bool = Field(default=True, description="Whether open access")
    
    # Metrics
    cited_by_count: int = Field(default=0, description="Citation count")
    
    # Relationships (stored as IDs for linking)
    author_ids: List[str] = Field(default_factory=list, description="Author OpenAlex IDs")
    institution_ids: List[str] = Field(default_factory=list, description="Institution OpenAlex IDs")
    topic_ids: List[str] = Field(default_factory=list, description="Topic OpenAlex IDs")
    primary_topic_id: Optional[str] = Field(None, description="Primary topic ID")
    sdg_ids: List[str] = Field(default_factory=list, description="Related SDG IDs")
    
    class Config:
        json_schema_extra = {
            "example": {
                "openalex_id": "W2741809807",
                "paper_title": "Gut microbiome and health",
                "abstract": "This study examines...",
                "doi": "10.1234/example.2024",
                "publication_date": "2024-01-15",
                "publication_year": 2024,
                "work_type": "article",
                "source_name": "Nature Microbiology",
                "pdf_url": "https://example.com/paper.pdf",
                "oa_status": "gold",
                "is_oa": True,
                "cited_by_count": 150,
                "author_ids": ["A123", "A456"],
                "institution_ids": ["I141766778"],
                "topic_ids": ["T12345", "T67890"],
                "primary_topic_id": "T12345"
            }
        }


class WebPage(BaseModel):
    """
    Web page entity from Tavily scraper.
    
    Topics are extracted using OpenAI and linked to OpenAlex topics.
    """
    url: str = Field(..., description="Page URL")
    page_title: str = Field(..., description="Page title")
    page_content: str = Field(..., description="Extracted page content")
    content_hash: str = Field(..., description="MD5 hash of content for change detection")
    
    # Metadata
    crawled_at: str = Field(..., description="ISO timestamp of crawl")
    page_type: str = Field(default="html", description="Content type: html or pdf")
    
    # Topics (extracted via OpenAI, then matched to OpenAlex)
    extracted_topics: List[str] = Field(
        default_factory=list, 
        description="Topic names extracted via OpenAI"
    )
    matched_topic_ids: List[str] = Field(
        default_factory=list, 
        description="OpenAlex topic IDs matched to extracted topics"
    )
    
    # Optional metadata for PDFs
    page_count: Optional[int] = Field(None, description="PDF page count if applicable")
    
    class Config:
        json_schema_extra = {
            "example": {
                "url": "https://www.teagasc.ie/research/",
                "page_title": "Teagasc Research",
                "page_content": "Teagasc conducts research...",
                "content_hash": "abc123def456",
                "crawled_at": "2024-01-15T10:30:00Z",
                "page_type": "html",
                "extracted_topics": ["Agricultural Research", "Dairy Farming"],
                "matched_topic_ids": ["T12345", "T67890"]
            }
        }


class ExtractedTopic(BaseModel):
    """
    Topic extracted from web content via OpenAI.
    
    Used as an intermediate entity before matching to OpenAlex topics.
    """
    topic_name: str = Field(..., description="Extracted topic name")
    confidence: float = Field(default=1.0, description="Extraction confidence (0-1)")
    source_url: str = Field(..., description="URL where topic was extracted from")
    
    # Matching to OpenAlex
    matched_openalex_id: Optional[str] = Field(None, description="Matched OpenAlex topic ID")
    match_score: Optional[float] = Field(None, description="Match confidence score (0-1)")
    
    class Config:
        json_schema_extra = {
            "example": {
                "topic_name": "Sustainable Agriculture",
                "confidence": 0.95,
                "source_url": "https://www.teagasc.ie/sustainability/",
                "matched_openalex_id": "T12345",
                "match_score": 0.87
            }
        }


# Type registry for Graphiti custom node types
# Graphiti expects entity_types as a DICT mapping type name -> Pydantic class
ENTITY_TYPES = {
    "Topic": Topic,
    "Author": Author,
    "Institution": Institution,
    "Paper": Paper,
    "WebPage": WebPage,
    "SDG": SDG,
    "ExtractedTopic": ExtractedTopic,
}
