import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import Depends, HTTPException, Request, status, Header
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt

from app.config import Settings
from app.deps import get_settings

# Security schemes
security_bearer = HTTPBearer()
security_bearer_optional = HTTPBearer(auto_error=False)

# 이 서버가 이 API 용으로 발급한 토큰만 받는다. 같은 서명키를 쓰는 다른 서비스의 토큰은 거부
JWT_ISSUER = "kcloud-monitor"
JWT_AUDIENCE = "kcloud-monitor-api"

def check_password(username: str, password: str, settings: Settings) -> bool:
    """Compare login credentials in constant time (bytes, so non-ASCII input is a mismatch, not a 500)."""
    correct_username = secrets.compare_digest(username.encode(), settings.API_AUTH_USERNAME.encode())
    correct_password = secrets.compare_digest(password.encode(), settings.API_AUTH_PASSWORD.get_secret_value().encode())
    return correct_username and correct_password

def create_access_token(data: dict, expires_delta: timedelta, settings: Settings) -> str:
    """Create JWT access token."""
    to_encode = {**data, "iss": JWT_ISSUER, "aud": JWT_AUDIENCE, "exp": datetime.now(timezone.utc) + expires_delta}
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY.get_secret_value(), algorithm=settings.JWT_ALGORITHM)

def _decode_jwt(token: str, settings: Settings) -> str:
    """Decode a JWT and return its subject (username). Raises 401 on failure."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET_KEY.get_secret_value(), algorithms=[settings.JWT_ALGORITHM],
            issuer=JWT_ISSUER, audience=JWT_AUDIENCE, options={"require": ["exp", "sub", "iss", "aud"]},
        )
    except jwt.PyJWTError:
        raise credentials_exception
    username = payload.get("sub")
    if not isinstance(username, str) or not username:
        raise credentials_exception
    return username


def verify_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security_bearer),
    settings: Settings = Depends(get_settings)
) -> str:
    """Verify JWT token. The caller is kept on request.state.user for the audit log."""
    request.state.user = _decode_jwt(credentials.credentials, settings)
    return request.state.user


def verify_token_or_api_key(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer_optional),
    x_api_key: Optional[str] = Header(
        None,
        alias="X-API-Key",
        description="API 키 (Bearer 토큰 대신 사용, 서버에 API_KEY 가 설정된 경우만)",
    ),
    settings: Settings = Depends(get_settings),
) -> str:
    """Accept a valid API key (X-API-Key) or a JWT bearer token — parallel auth.

    The API key is checked only when ``API_KEY`` is configured; otherwise a JWT
    bearer token is required.
    """
    if settings.API_KEY and x_api_key and secrets.compare_digest(
        x_api_key.encode(), settings.API_KEY.get_secret_value().encode()
    ):
        request.state.user = "api_key"
        return "api_key"
    if credentials is not None:
        request.state.user = _decode_jwt(credentials.credentials, settings)
        return request.state.user
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing credentials: provide a Bearer token or X-API-Key",
        headers={"WWW-Authenticate": "Bearer"},
    )


def require_admin(
    user: str = Depends(verify_token_or_api_key),
    settings: Settings = Depends(get_settings),
) -> str:
    """Admin-only actions: the login account (API_AUTH_USERNAME) with a JWT. The shared API key is not an admin."""
    if user == "api_key" or user != settings.API_AUTH_USERNAME:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ADMIN_REQUIRED: 관리자 계정으로 로그인한 토큰이 필요함",
        )
    return user
