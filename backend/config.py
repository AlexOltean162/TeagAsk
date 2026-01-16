from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # OpenAI
    openai_api_key: str = ""
    
    # FalkorDB (Graphiti graph database)
    falkordb_host: str = "localhost"
    falkordb_port: int = 6379
    falkordb_database: str = "research_papers"
    
    # Tavily
    tavily_api_key: str = ""
    
    # Rate Limiting
    rate_limit_per_minute: int = 20
    
    # Request Timeouts (seconds)
    openai_timeout: int = 60
    tavily_timeout: int = 120
    openalex_timeout: int = 30
    
    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False
    
    # Environment
    environment: str = "development"  # development, staging, production
    
    # Frontend URL for CORS
    frontend_url: str = "http://localhost:3000"
    
    @property
    def is_production(self) -> bool:
        """Check if running in production environment."""
        return self.environment == "production"
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache()
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
