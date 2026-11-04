import secrets
from datetime import UTC, datetime

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_session_token
from app.db.session import get_db
from app.models import AuthSession, Role, User


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
    voot_session: str | None = Cookie(default=None),
) -> User:
    session = (
        db.scalar(
            select(AuthSession).where(
                AuthSession.token_hash == hash_session_token(voot_session),
                AuthSession.revoked_at.is_(None),
            )
        )
        if voot_session
        else None
    )
    expires_at = session.expires_at if session else None
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    user = db.get(User, session.user_id) if session and expires_at > datetime.now(UTC) else None
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required"
        )
    request.state.organization_id = str(user.organization_id)
    request.state.user_id = str(user.id)
    request.state.session_id = str(session.id)
    return user


def require_csrf(
    csrf_header: str | None = Header(default=None, alias="X-CSRF-Token"),
    csrf_cookie: str | None = Cookie(default=None, alias="voot_csrf"),
) -> None:
    if not csrf_header or not csrf_cookie or not secrets.compare_digest(csrf_header, csrf_cookie):
        raise HTTPException(status_code=403, detail="CSRF validation failed")


def require_roles(*roles: Role):
    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user

    return dependency
