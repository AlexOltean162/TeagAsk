from slowapi import Limiter
from slowapi.util import get_remote_address
from config import get_settings

settings = get_settings()

# Create rate limiter instance with IP-based key function
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[f"{settings.rate_limit_per_minute}/minute"]
)
