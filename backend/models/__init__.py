"""
Models module for TeagAsk knowledge graph.

Exports custom entity and edge types for Graphiti integration.
"""

from .entity_types import (
    Topic,
    TopicLevel,
    SDG,
    Author,
    Institution,
    Paper,
    WebPage,
    ExtractedTopic,
    ENTITY_TYPES,
)

from .edge_types import (
    EdgeType,
    BaseEdge,
    HasTopicEdge,
    AuthoredByEdge,
    AffiliatedWithEdge,
    WorksAtEdge,
    TopicHierarchyEdge,
    AddressesSDGEdge,
    MapsToEdge,
    MentionsTopicEdge,
    SimilarToEdge,
    EDGE_TYPES,
    EDGE_TYPE_SPECS,
    EDGE_TYPE_MAP,
)

__all__ = [
    # Entity types
    "Topic",
    "TopicLevel",
    "SDG",
    "Author",
    "Institution",
    "Paper",
    "WebPage",
    "ExtractedTopic",
    "ENTITY_TYPES",
    # Edge types
    "EdgeType",
    "BaseEdge",
    "HasTopicEdge",
    "AuthoredByEdge",
    "AffiliatedWithEdge",
    "WorksAtEdge",
    "TopicHierarchyEdge",
    "AddressesSDGEdge",
    "MapsToEdge",
    "MentionsTopicEdge",
    "SimilarToEdge",
    "EDGE_TYPES",
    "EDGE_TYPE_SPECS",
    "EDGE_TYPE_MAP",
]
