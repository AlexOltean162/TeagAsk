"""
Azure AD (Entra ID) Authentication Middleware.

Validates JWT tokens issued by Azure AD for admin API access.
"""

import os
from typing import Optional
from fastapi import Request, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from jwt import PyJWKClient

# Azure AD configuration from environment
AZURE_AD_TENANT_ID = os.getenv("AZURE_AD_TENANT_ID", "")
AZURE_AD_CLIENT_ID = os.getenv("AZURE_AD_CLIENT_ID", "")
AZURE_AD_ISSUER = f"https://login.microsoftonline.com/{AZURE_AD_TENANT_ID}/v2.0"
AZURE_AD_JWKS_URL = f"https://login.microsoftonline.com/{AZURE_AD_TENANT_ID}/discovery/v2.0/keys"

# Initialize JWKs client for key retrieval
_jwks_client: Optional[PyJWKClient] = None

security = HTTPBearer()


def get_jwks_client() -> PyJWKClient:
    """Get or create the JWKS client for Azure AD."""
    global _jwks_client
    if _jwks_client is None:
        if not AZURE_AD_TENANT_ID:
            raise ValueError("AZURE_AD_TENANT_ID environment variable not set")
        _jwks_client = PyJWKClient(AZURE_AD_JWKS_URL)
    return _jwks_client


async def verify_azure_ad_token(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> dict:
    """
    Verify Azure AD JWT token and extract claims.
    
    Args:
        credentials: HTTP Bearer credentials from request header
        
    Returns:
        Token payload/claims if valid
        
    Raises:
        HTTPException: If token is invalid or expired
    """
    if not AZURE_AD_TENANT_ID or not AZURE_AD_CLIENT_ID:
        raise HTTPException(
            status_code=503,
            detail="Azure AD authentication not configured"
        )
    
    token = credentials.credentials
    
    try:
        # Get the signing key from Azure AD
        jwks_client = get_jwks_client()
        signing_key = jwks_client.get_signing_key_from_jwt(token)
        
        # Decode and verify the token
        payload = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=AZURE_AD_CLIENT_ID,
            issuer=AZURE_AD_ISSUER,
            options={
                "verify_exp": True,
                "verify_iat": True,
                "verify_nbf": True,
            }
        )
        
        # Return the validated claims
        return payload
        
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=401,
            detail="Token has expired"
        )
    except jwt.InvalidAudienceError:
        raise HTTPException(
            status_code=401,
            detail="Invalid token audience"
        )
    except jwt.InvalidIssuerError:
        raise HTTPException(
            status_code=401,
            detail="Invalid token issuer"
        )
    except jwt.InvalidTokenError as e:
        raise HTTPException(
            status_code=401,
            detail=f"Invalid authentication token: {str(e)}"
        )
    except Exception as e:
        raise HTTPException(
            status_code=401,
            detail=f"Authentication failed: {str(e)}"
        )


async def get_current_user(
    token_claims: dict = Depends(verify_azure_ad_token)
) -> dict:
    """
    Get the current authenticated user from token claims.
    
    Args:
        token_claims: Validated token claims
        
    Returns:
        User information dict
    """
    return {
        "user_id": token_claims.get("oid"),  # Object ID
        "email": token_claims.get("preferred_username") or token_claims.get("email"),
        "name": token_claims.get("name"),
        "roles": token_claims.get("roles", []),
    }


def require_role(required_role: str):
    """
    Dependency that requires a specific role in the token.
    
    Args:
        required_role: The role that must be present in token claims
        
    Returns:
        Dependency function
    """
    async def check_role(
        user: dict = Depends(get_current_user)
    ) -> dict:
        roles = user.get("roles", [])
        if required_role not in roles:
            raise HTTPException(
                status_code=403,
                detail=f"Required role '{required_role}' not found"
            )
        return user
    return check_role
