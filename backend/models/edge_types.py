"""
Custom Edge Types for Graphiti Knowledge Graph.

These define the relationships between entities in the knowledge graph.
"""

from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


class EdgeType(str, Enum):
    """
    Enumeration of all edge/relationship types in the knowledge graph.
    """
    # Paper relationships
    HAS_TOPIC = "HAS_TOPIC"
    AUTHORED_BY = "AUTHORED_BY"
    AFFILIATED_WITH = "AFFILIATED_WITH"
    ADDRESSES_SDG = "ADDRESSES_SDG"
    CITES = "CITES"
    
    # Author relationships
    WORKS_AT = "WORKS_AT"
    
    # Topic hierarchy relationships
    IN_SUBFIELD = "IN_SUBFIELD"
    IN_FIELD = "IN_FIELD"
    IN_DOMAIN = "IN_DOMAIN"
    
    # WebPage relationships
    MENTIONS_TOPIC = "MENTIONS_TOPIC"
    
    # Topic matching relationships
    MAPS_TO = "MAPS_TO"
    SIMILAR_TO = "SIMILAR_TO"


class BaseEdge(BaseModel):
    """Base class for all edge types."""
    source_id: str = Field(..., description="Source entity ID")
    target_id: str = Field(..., description="Target entity ID")
    edge_type: EdgeType = Field(..., description="Type of relationship")
    weight: float = Field(default=1.0, description="Relationship weight/strength")
    
    class Config:
        use_enum_values = True


class HasTopicEdge(BaseEdge):
    """
    Relationship between a Paper/WebPage and a Topic.
    """
    edge_type: EdgeType = Field(default=EdgeType.HAS_TOPIC)
    score: float = Field(default=0.0, description="Topic relevance score from OpenAlex")
    is_primary: bool = Field(default=False, description="Whether this is the primary topic")
    
    class Config:
        json_schema_extra = {
            "example": {
                "source_id": "W2741809807",
                "target_id": "T12345",
                "edge_type": "HAS_TOPIC",
                "weight": 0.95,
                "score": 0.95,
                "is_primary": True
            }
        }


class AuthoredByEdge(BaseEdge):
    """
    Relationship between a Paper and an Author.
    """
    edge_type: EdgeType = Field(default=EdgeType.AUTHORED_BY)
    author_position: int = Field(default=0, description="Author position (0 = first author)")
    is_corresponding: bool = Field(default=False, description="Is corresponding author")
    
    class Config:
        json_schema_extra = {
            "example": {
                "source_id": "W2741809807",
                "target_id": "A123456789",
                "edge_type": "AUTHORED_BY",
                "author_position": 0,
                "is_corresponding": True
            }
        }


class AffiliatedWithEdge(BaseEdge):
    """
    Relationship between a Paper and an Institution (through authorship).
    """
    edge_type: EdgeType = Field(default=EdgeType.AFFILIATED_WITH)
    
    class Config:
        json_schema_extra = {
            "example": {
                "source_id": "W2741809807",
                "target_id": "I141766778",
                "edge_type": "AFFILIATED_WITH"
            }
        }


class WorksAtEdge(BaseEdge):
    """
    Relationship between an Author and an Institution.
    """
    edge_type: EdgeType = Field(default=EdgeType.WORKS_AT)
    years_active: Optional[str] = Field(None, description="Years of affiliation")
    
    class Config:
        json_schema_extra = {
            "example": {
                "source_id": "A123456789",
                "target_id": "I141766778",
                "edge_type": "WORKS_AT"
            }
        }


class TopicHierarchyEdge(BaseEdge):
    """
    Hierarchical relationship between topics (Topic → Subfield → Field → Domain).
    """
    edge_type: EdgeType = Field(default=EdgeType.IN_SUBFIELD)
    
    class Config:
        json_schema_extra = {
            "example": {
                "source_id": "T12345",
                "target_id": "S123",
                "edge_type": "IN_SUBFIELD"
            }
        }


class AddressesSDGEdge(BaseEdge):
    """
    Relationship between a Paper and a Sustainable Development Goal.
    """
    edge_type: EdgeType = Field(default=EdgeType.ADDRESSES_SDG)
    relevance_score: float = Field(default=0.0, description="SDG relevance score")
    
    class Config:
        json_schema_extra = {
            "example": {
                "source_id": "W2741809807",
                "target_id": "sdg-2",
                "edge_type": "ADDRESSES_SDG",
                "relevance_score": 0.85
            }
        }


class MapsToEdge(BaseEdge):
    """
    Relationship between an ExtractedTopic and an OpenAlex Topic.
    
    Used to link Tavily-extracted topics to the OpenAlex taxonomy.
    """
    edge_type: EdgeType = Field(default=EdgeType.MAPS_TO)
    match_method: str = Field(default="embedding", description="Method used: embedding, exact, fuzzy")
    match_score: float = Field(default=0.0, description="Match confidence score (0-1)")
    
    class Config:
        json_schema_extra = {
            "example": {
                "source_id": "extracted_topic_123",
                "target_id": "T12345",
                "edge_type": "MAPS_TO",
                "match_method": "embedding",
                "match_score": 0.87
            }
        }


class MentionsTopicEdge(BaseEdge):
    """
    Relationship between a WebPage and a Topic (via extracted topics).
    """
    edge_type: EdgeType = Field(default=EdgeType.MENTIONS_TOPIC)
    extraction_confidence: float = Field(default=1.0, description="Topic extraction confidence")
    
    class Config:
        json_schema_extra = {
            "example": {
                "source_id": "webpage_abc123",
                "target_id": "T12345",
                "edge_type": "MENTIONS_TOPIC",
                "extraction_confidence": 0.92
            }
        }


class SimilarToEdge(BaseEdge):
    """
    Similarity relationship between two topics.
    """
    edge_type: EdgeType = Field(default=EdgeType.SIMILAR_TO)
    similarity_score: float = Field(default=0.0, description="Cosine similarity score")
    
    class Config:
        json_schema_extra = {
            "example": {
                "source_id": "T12345",
                "target_id": "T67890",
                "edge_type": "SIMILAR_TO",
                "similarity_score": 0.78
            }
        }


# Edge type registry for Graphiti
# Graphiti expects edge_types as a DICT mapping edge name -> Pydantic class
EDGE_TYPES = {
    "HAS_TOPIC": HasTopicEdge,
    "AUTHORED_BY": AuthoredByEdge,
    "AFFILIATED_WITH": AffiliatedWithEdge,
    "WORKS_AT": WorksAtEdge,
    "IN_SUBFIELD": TopicHierarchyEdge,
    "IN_FIELD": TopicHierarchyEdge,
    "IN_DOMAIN": TopicHierarchyEdge,
    "ADDRESSES_SDG": AddressesSDGEdge,
    "MAPS_TO": MapsToEdge,
    "MENTIONS_TOPIC": MentionsTopicEdge,
    "SIMILAR_TO": SimilarToEdge,
}


# Edge type specifications for Graphiti's edge extraction
EDGE_TYPE_SPECS = [
    {
        "name": EdgeType.HAS_TOPIC.value,
        "description": "Links a research paper or web page to its associated topic",
        "source_types": ["Paper", "WebPage"],
        "target_types": ["Topic"],
    },
    {
        "name": EdgeType.AUTHORED_BY.value,
        "description": "Links a research paper to its author",
        "source_types": ["Paper"],
        "target_types": ["Author"],
    },
    {
        "name": EdgeType.AFFILIATED_WITH.value,
        "description": "Links a research paper to the institutions of its authors",
        "source_types": ["Paper"],
        "target_types": ["Institution"],
    },
    {
        "name": EdgeType.WORKS_AT.value,
        "description": "Links an author to their affiliated institution",
        "source_types": ["Author"],
        "target_types": ["Institution"],
    },
    {
        "name": EdgeType.IN_SUBFIELD.value,
        "description": "Links a topic to its parent subfield in the hierarchy",
        "source_types": ["Topic"],
        "target_types": ["Topic"],
    },
    {
        "name": EdgeType.IN_FIELD.value,
        "description": "Links a subfield to its parent field in the hierarchy",
        "source_types": ["Topic"],
        "target_types": ["Topic"],
    },
    {
        "name": EdgeType.IN_DOMAIN.value,
        "description": "Links a field to its parent domain in the hierarchy",
        "source_types": ["Topic"],
        "target_types": ["Topic"],
    },
    {
        "name": EdgeType.ADDRESSES_SDG.value,
        "description": "Links a paper to a Sustainable Development Goal it addresses",
        "source_types": ["Paper"],
        "target_types": ["SDG"],
    },
    {
        "name": EdgeType.MAPS_TO.value,
        "description": "Links an extracted topic from web content to an OpenAlex topic",
        "source_types": ["ExtractedTopic"],
        "target_types": ["Topic"],
    },
    {
        "name": EdgeType.MENTIONS_TOPIC.value,
        "description": "Links a web page to a topic it mentions",
        "source_types": ["WebPage"],
        "target_types": ["Topic"],
    },
    {
        "name": EdgeType.SIMILAR_TO.value,
        "description": "Links two similar topics based on embedding similarity",
        "source_types": ["Topic"],
        "target_types": ["Topic"],
    },
]


# CRITICAL: Edge Type Map for Graphiti
# Maps (SourceEntityType, TargetEntityType) -> [AllowedEdgeTypes]
# This tells Graphiti which edge types can exist between which entity types
EDGE_TYPE_MAP = {
    # Paper relationships
    ("Paper", "Topic"): ["HAS_TOPIC"],
    ("Paper", "Author"): ["AUTHORED_BY"],
    ("Paper", "Institution"): ["AFFILIATED_WITH"],
    ("Paper", "SDG"): ["ADDRESSES_SDG"],
    ("Paper", "Paper"): ["CITES"],
    
    # Author relationships
    ("Author", "Institution"): ["WORKS_AT"],
    ("Author", "Author"): ["COLLABORATED_WITH"],  # Co-authorship
    
    # Topic hierarchy relationships
    ("Topic", "Topic"): ["IN_SUBFIELD", "IN_FIELD", "IN_DOMAIN", "SIMILAR_TO"],
    
    # WebPage relationships
    ("WebPage", "Topic"): ["MENTIONS_TOPIC", "HAS_TOPIC"],
    ("WebPage", "ExtractedTopic"): ["HAS_EXTRACTED_TOPIC"],
    
    # ExtractedTopic relationships  
    ("ExtractedTopic", "Topic"): ["MAPS_TO"],
}
