from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_csrf
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password, new_csrf_token, verify_password
from app.db.session import get_db
from app.models import Organization, Role, User
from app.schemas.auth import LoginRequest, RegisterRequest, SessionResponse, UserResponse
from app.services.audit import record_audit

router = APIRouter(prefix="/auth", tags=["authentication"])


def serialize_user(user: User) -> UserResponse:
    return UserResponse(
        id=str(user.id),
        organization_id=str(user.organization_id),
        email=user.email,
        full_name=user.full_name,
        role=user.role.value,
    )


def set_session_cookies(response: Response, user: User) -> str:
    settings = get_settings()
    csrf = new_csrf_token()
    common = {"secure": settings.cookie_secure, "samesite": "lax", "path": "/"}
    response.set_cookie("voot_session", create_access_token(user.id), httponly=True, **common)
    response.set_cookie("voot_csrf", csrf, httponly=False, **common)
    return csrf


@router.post("/register", response_model=SessionResponse, status_code=201)
def register(payload: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(409, "An account with this email already exists")
    organization = Organization(name=payload.organization_name.strip())
    db.add(organization)
    db.flush()
    user = User(
        organization_id=organization.id,
        email=payload.email.lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=Role.ADMIN,
    )
    db.add(user)
    db.flush()
    record_audit(
        db, organization_id=organization.id, actor_user_id=user.id, event_type="USER_REGISTERED"
    )
    db.commit()
    return SessionResponse(
        user=serialize_user(user), csrf_token=set_session_cookies(response, user)
    )


@router.post("/login", response_model=SessionResponse)
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    return SessionResponse(
        user=serialize_user(user), csrf_token=set_session_cookies(response, user)
    )


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return serialize_user(user)


@router.post("/logout", status_code=204, dependencies=[Depends(require_csrf)])
def logout(response: Response):
    response.delete_cookie("voot_session", path="/")
    response.delete_cookie("voot_csrf", path="/")
