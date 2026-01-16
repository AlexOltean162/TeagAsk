"""
Retry utilities with exponential backoff for external API calls.

Provides decorators and functions for resilient external service calls
with configurable retry behavior.
"""

import asyncio
import functools
import logging
from typing import Any, Callable, Optional, Type, Union

import httpx

logger = logging.getLogger(__name__)

# Default retry configuration
DEFAULT_MAX_RETRIES = 3
DEFAULT_MIN_WAIT = 1  # seconds
DEFAULT_MAX_WAIT = 10  # seconds
DEFAULT_MULTIPLIER = 2


class RetryError(Exception):
    """Exception raised when all retry attempts fail."""
    
    def __init__(self, message: str, last_exception: Optional[Exception] = None):
        super().__init__(message)
        self.last_exception = last_exception


def retry_with_backoff(
    max_retries: int = DEFAULT_MAX_RETRIES,
    min_wait: float = DEFAULT_MIN_WAIT,
    max_wait: float = DEFAULT_MAX_WAIT,
    multiplier: float = DEFAULT_MULTIPLIER,
    retryable_exceptions: tuple = (Exception,),
    on_retry: Optional[Callable[[Exception, int], None]] = None,
):
    """
    Decorator that retries an async function with exponential backoff.
    
    Args:
        max_retries: Maximum number of retry attempts
        min_wait: Minimum wait time between retries (seconds)
        max_wait: Maximum wait time between retries (seconds)
        multiplier: Multiplier for exponential backoff
        retryable_exceptions: Tuple of exception types to retry on
        on_retry: Optional callback called on each retry with (exception, attempt)
        
    Returns:
        Decorated function with retry behavior
        
    Example:
        @retry_with_backoff(max_retries=3, retryable_exceptions=(httpx.HTTPError,))
        async def fetch_data():
            ...
    """
    def decorator(func: Callable) -> Callable:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs) -> Any:
            last_exception = None
            wait_time = min_wait
            
            for attempt in range(max_retries + 1):
                try:
                    return await func(*args, **kwargs)
                except retryable_exceptions as e:
                    last_exception = e
                    
                    if attempt == max_retries:
                        # No more retries, raise the error
                        logger.error(
                            f"{func.__name__} failed after {max_retries + 1} attempts: {e}"
                        )
                        raise RetryError(
                            f"Operation failed after {max_retries + 1} attempts",
                            last_exception=e
                        )
                    
                    # Log the retry
                    logger.warning(
                        f"{func.__name__} attempt {attempt + 1}/{max_retries + 1} failed: {e}. "
                        f"Retrying in {wait_time:.1f}s..."
                    )
                    
                    # Call optional retry callback
                    if on_retry:
                        on_retry(e, attempt + 1)
                    
                    # Wait before retry
                    await asyncio.sleep(wait_time)
                    
                    # Calculate next wait time with exponential backoff
                    wait_time = min(wait_time * multiplier, max_wait)
            
            # Should not reach here, but just in case
            raise RetryError(
                f"Operation failed after {max_retries + 1} attempts",
                last_exception=last_exception
            )
        
        return wrapper
    return decorator


async def fetch_with_retry(
    client: httpx.AsyncClient,
    url: str,
    method: str = "GET",
    max_retries: int = DEFAULT_MAX_RETRIES,
    timeout: float = 30.0,
    **kwargs
) -> httpx.Response:
    """
    Fetch a URL with automatic retry on failure.
    
    Args:
        client: httpx AsyncClient instance
        url: URL to fetch
        method: HTTP method (default: GET)
        max_retries: Maximum number of retry attempts
        timeout: Request timeout in seconds
        **kwargs: Additional arguments passed to client.request()
        
    Returns:
        httpx.Response object
        
    Raises:
        RetryError: If all retry attempts fail
        
    Example:
        async with httpx.AsyncClient() as client:
            response = await fetch_with_retry(client, "https://api.example.com/data")
            data = response.json()
    """
    last_exception = None
    wait_time = DEFAULT_MIN_WAIT
    
    for attempt in range(max_retries + 1):
        try:
            response = await client.request(
                method,
                url,
                timeout=timeout,
                **kwargs
            )
            response.raise_for_status()
            return response
        except (httpx.HTTPError, httpx.TimeoutException) as e:
            last_exception = e
            
            if attempt == max_retries:
                logger.error(
                    f"Fetch {url} failed after {max_retries + 1} attempts: {e}"
                )
                raise RetryError(
                    f"Failed to fetch {url} after {max_retries + 1} attempts",
                    last_exception=e
                )
            
            logger.warning(
                f"Fetch {url} attempt {attempt + 1}/{max_retries + 1} failed: {e}. "
                f"Retrying in {wait_time:.1f}s..."
            )
            
            await asyncio.sleep(wait_time)
            wait_time = min(wait_time * DEFAULT_MULTIPLIER, DEFAULT_MAX_WAIT)
    
    raise RetryError(
        f"Failed to fetch {url} after {max_retries + 1} attempts",
        last_exception=last_exception
    )
