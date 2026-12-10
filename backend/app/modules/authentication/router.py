"""
RIT Sync Vision - Authentication API Router
"""

from fastapi import APIRouter, Depends, HTTPException, Request, status

from backend.app.core.config import settings
from backend.app.core.rate_limit import login_throttle
from backend.app.database.session import get_db
from backend.app.modules.authentication.dependencies import get_current_user
from backend.app.modules.authentication.schemas import LoginRequest, Token
from backend.app.modules.authentication.service import auth_service
from backend.app.modules.users.models import User, UserRole
from backend.app.modules.users.schemas import UserResponse
from backend.app.modules.users.service import user_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/login",
    response_model=Token,
    summary="User Login",
    description="Authenticate with username/email and password to receive a JWT bearer token.",
)
def login(credentials: LoginRequest, request: Request = None, db=Depends(get_db)):
    """Authenticate credentials and issue JWT bearer token."""
    client = request.client.host if request is not None and request.client else "local"
    wait = login_throttle.retry_after(credentials.username, client)
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed sign-in attempts. Try again later.",
            headers={"Retry-After": str(wait)},
        )
    user = auth_service.authenticate(
        db,
        username_or_email=credentials.username,
        password=credentials.password,
    )
    if not user:
        login_throttle.failed(credentials.username, client)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    login_throttle.succeeded(credentials.username, client)
    return auth_service.create_token_for_user(user)


def _demo_account(db):
    """The demo account, when one-click demo sign-in is allowed: DEMO_MODE on (never in
    production), the account exists and is active, and it is not an admin."""
    if not settings.DEMO_MODE or not settings.DEMO_USERNAME:
        return None
    user = user_service.get_by_username(db, settings.DEMO_USERNAME)
    if user is None or not user.is_active:
        return None
    role = getattr(user.role, "value", user.role)
    if role == UserRole.ADMIN.value:
        return None
    return user


@router.get(
    "/demo",
    summary="Demo Sign-In Availability",
    description="Whether one-click demo sign-in is available (only with DEMO_MODE on).",
)
def demo_available(db=Depends(get_db)):
    return {"enabled": _demo_account(db) is not None}


@router.post(
    "/demo-login",
    response_model=Token,
    summary="Demo Sign-In",
    description="Sign in to the demo account without a password. Only with DEMO_MODE on; 404 otherwise.",
)
def demo_login(db=Depends(get_db)):
    user = _demo_account(db)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demo sign-in is not available")
    return auth_service.create_token_for_user(user)


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get Current User",
    description="Retrieve details of the currently authenticated user.",
)
def get_me(current_user: User = Depends(get_current_user)):
    """Return profile information for the authenticated subject."""
    return current_user
