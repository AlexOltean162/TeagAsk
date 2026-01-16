"""
Configuration for the Admin Backend API.

Loads settings from environment variables with sensible defaults.
"""

from functools import lru_cache
from pydantic_settings import BaseSettings


class AdminSettings(BaseSettings):
    """Admin backend configuration settings."""
    
    # Azure AD Authentication
    azure_ad_tenant_id: str = ""
    azure_ad_client_id: str = ""
    
    # OpenAI
    openai_api_key: str = ""
    
    # FalkorDB
    falkordb_host: str = "localhost"
    falkordb_port: int = 6379
    falkordb_database: str = "research_papers"
    
    # Redis for task state
    redis_url: str = "redis://localhost:6379"
    redis_task_prefix: str = "teagask:task:"
    redis_task_ttl: int = 86400  # 24 hours
    
    # Tavily
    tavily_api_key: str = ""
    
    # Timeouts (seconds)
    openai_timeout: int = 60
    tavily_timeout: int = 120
    openalex_timeout: int = 30
    
    # Server
    host: str = "0.0.0.0"
    port: int = 8001  # Different port from public API
    debug: bool = False
    
    # Environment
    environment: str = "development"  # development, staging, production
    
    @property
    def is_production(self) -> bool:
        """Check if running in production environment."""
        return self.environment == "production"
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_admin_settings() -> AdminSettings:
    """Get cached admin settings instance."""
    return AdminSettings()
