"""
RIT Sync Vision - First-run bootstrap.

A fresh database has no users, and creating a user requires an admin, so without a
bootstrap nobody can ever log in. Two ways to create the first admin:

1. Set FIRST_ADMIN_USERNAME / FIRST_ADMIN_PASSWORD / FIRST_ADMIN_EMAIL; the admin is
   created at startup if (and only if) the users table is empty.
2. Run `python scripts/create_admin.py` (works at any time, refuses duplicates).
"""

import logging
from typing import Any, Optional

from backend.app.core.config import settings

logger = logging.getLogger("rit_sync_vision.bootstrap")

MIN_ADMIN_PASSWORD_LENGTH = 8


def create_admin(
    db: Any,
    username: str,
    password: str,
    email: str,
    full_name: str = "System Administrator",
):
    """Create an active admin user. Raises ValueError on invalid input or duplicates."""
    from backend.app.modules.users.models import UserRole
    from backend.app.modules.users.schemas import UserCreate
    from backend.app.modules.users.service import user_service

    if not username or not email:
        raise ValueError("username and email are required")
    if len(password or "") < MIN_ADMIN_PASSWORD_LENGTH:
        raise ValueError(f"password must be at least {MIN_ADMIN_PASSWORD_LENGTH} characters")
    if user_service.get_by_username(db, username):
        raise ValueError(f"user '{username}' already exists")

    user_in = UserCreate(
        username=username,
        email=email,
        full_name=full_name,
        password=password,
        role=UserRole.ADMIN,
        is_active=True,
    )
    try:
        return user_service.create_user(db, user_in=user_in)
    except Exception as exc:  # HTTPException from the service (duplicate email, ...)
        detail = getattr(exc, "detail", None) or type(exc).__name__
        raise ValueError(str(detail)) from exc


def ensure_first_admin(db: Any) -> Optional[Any]:
    """Create the configured first admin when no user exists yet. Returns the user or None."""
    from backend.app.modules.users.repository import user_repository

    if not (settings.FIRST_ADMIN_USERNAME and settings.FIRST_ADMIN_PASSWORD and settings.FIRST_ADMIN_EMAIL):
        return None
    if user_repository.list_users(db, skip=0, limit=1):
        return None
    user = create_admin(
        db,
        username=settings.FIRST_ADMIN_USERNAME,
        password=settings.FIRST_ADMIN_PASSWORD,
        email=settings.FIRST_ADMIN_EMAIL,
        full_name=settings.FIRST_ADMIN_FULL_NAME,
    )
    logger.info("Created first admin account")
    return user


def ensure_demo_user(db: Any) -> Optional[Any]:
    """With DEMO_MODE on and DEMO_PASSWORD set, create the demo account (teacher role) if missing."""
    from backend.app.modules.users.models import UserRole
    from backend.app.modules.users.schemas import UserCreate
    from backend.app.modules.users.service import user_service

    if not (settings.DEMO_MODE and settings.DEMO_USERNAME and settings.DEMO_PASSWORD):
        return None
    if user_service.get_by_username(db, settings.DEMO_USERNAME):
        return None
    if len(settings.DEMO_PASSWORD) < MIN_ADMIN_PASSWORD_LENGTH:
        raise ValueError(f"DEMO_PASSWORD must be at least {MIN_ADMIN_PASSWORD_LENGTH} characters")
    user = user_service.create_user(db, user_in=UserCreate(
        username=settings.DEMO_USERNAME,
        email=f"{settings.DEMO_USERNAME}@demo.invalid",
        full_name="Demo presenter",
        password=settings.DEMO_PASSWORD,
        role=UserRole.TEACHER,
        is_active=True,
    ))
    logger.info("Created demo account")
    return user


def run_startup_bootstrap() -> None:
    """Called once at application startup."""
    from backend.app.database.session import get_db

    gen = get_db()
    db = next(gen)
    try:
        ensure_first_admin(db)
    except ValueError as exc:
        logger.error("First admin was not created: %s", exc)
    try:
        ensure_demo_user(db)
    except Exception as exc:
        logger.error("Demo account was not created: %s", getattr(exc, "detail", None) or exc)
    finally:
        gen.close()
