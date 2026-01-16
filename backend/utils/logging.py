"""
Structured logging configuration with optional Azure Application Insights integration.

This module provides a consistent logging setup across the application with
support for both console output and Azure Application Insights when configured.
"""

import os
import sys
import logging
from typing import Optional


def setup_logging(
    level: int = logging.INFO,
    format_string: Optional[str] = None
) -> logging.Logger:
    """
    Set up application logging with consistent formatting.
    
    Args:
        level: Logging level (default: INFO)
        format_string: Optional custom format string
        
    Returns:
        Configured root logger
    """
    logger = logging.getLogger()
    logger.setLevel(level)
    
    # Clear existing handlers
    logger.handlers.clear()
    
    # Default format with timestamp, level, module, and message
    if format_string is None:
        format_string = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(level)
    console_formatter = logging.Formatter(format_string)
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)
    
    # Azure Application Insights (if connection string is set)
    app_insights_connection = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if app_insights_connection:
        try:
            from opencensus.ext.azure.log_exporter import AzureLogHandler
            azure_handler = AzureLogHandler(
                connection_string=app_insights_connection
            )
            azure_handler.setLevel(level)
            logger.addHandler(azure_handler)
            logger.info("Azure Application Insights logging enabled")
        except ImportError:
            logger.warning(
                "opencensus-ext-azure not installed, "
                "Azure Application Insights logging disabled"
            )
        except Exception as e:
            logger.warning(f"Failed to configure Application Insights: {e}")
    
    return logger


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger with the specified name.
    
    Args:
        name: Logger name (typically __name__ of the calling module)
        
    Returns:
        Logger instance
    """
    return logging.getLogger(name)
