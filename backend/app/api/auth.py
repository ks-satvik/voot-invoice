from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_csrf
from app.core.config import get_settings
from app.core.rate_limit import join_rate_limit, login_rate_limit
from app.core.security import (
    hash_password,
    hash_session_token,
    new_csrf_token,
    new_session_token,
    verify_password,
)
from app.db.session import get_db
from app.models import AuthSession, JoinRequestStatus, Organization, Role, TeamJoinRequest, User
from app.schemas.auth import (
    JoinRequestCreate,
    LoginRequest,
    RegisterRequest,
    SessionResponse,
    UserResponse,
)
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


def set_session_cookies(response: Response, user: User, db: Session) -> str:
    settings = get_settings()
    csrf = new_csrf_token()
    token = new_session_token()
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.session_minutes)
    db.add(
        AuthSession(
            user_id=user.id,
            organization_id=user.organization_id,
            token_hash=hash_session_token(token),
            expires_at=expires_at,
        )
    )
    common = {
        "secure": settings.cookie_secure,
        "samesite": settings.cookie_samesite,
        "path": "/",
        "max_age": settings.session_minutes * 60,
    }
    response.set_cookie("voot_session", token, httponly=True, **common)
    response.set_cookie("voot_csrf", csrf, httponly=False, **common)
    return csrf


@router.post(
    "/register", response_model=SessionResponse, status_code=201, dependencies=[Depends(join_rate_limit)]
)
def register(payload: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == payload.email.lower())):
        raise HTTPException(409, "An account with this email already exists")
    organization_name = payload.organization_name.strip()
    if db.scalar(select(Organization).where(Organization.name == organization_name)):
        raise HTTPException(409, "An organization with this name already exists")
    organization = Organization(name=organization_name)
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
    csrf = set_session_cookies(response, user, db)
    db.commit()
    return SessionResponse(user=serialize_user(user), csrf_token=csrf)


@router.post("/join-requests", status_code=202, dependencies=[Depends(join_rate_limit)])
def request_workspace_access(payload: JoinRequestCreate, db: Session = Depends(get_db)):
    organization = db.get(Organization, payload.workspace_id)
    if not organization:
        raise HTTPException(404, "Workspace not found. Check the workspace ID and try again")
    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    existing = db.scalar(
        select(TeamJoinRequest).where(
            TeamJoinRequest.email == email,
            TeamJoinRequest.status == JoinRequestStatus.PENDING,
        )
    )
    if existing:
        raise HTTPException(409, "A pending workspace request already exists for this email")
    join_request = TeamJoinRequest(
        organization_id=organization.id,
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
    )
    db.add(join_request)
    db.flush()
    record_audit(
        db,
        organization_id=organization.id,
        event_type="TEAM_JOIN_REQUESTED",
        details={"request_id": str(join_request.id), "email": email},
    )
    db.commit()
    return {"message": "Request submitted. An administrator must approve it before sign-in."}


@router.post("/login", response_model=SessionResponse, dependencies=[Depends(login_rate_limit)])
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.lower()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    csrf = set_session_cookies(response, user, db)
    db.commit()
    return SessionResponse(user=serialize_user(user), csrf_token=csrf)


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return serialize_user(user)


@router.post("/logout", status_code=204, dependencies=[Depends(require_csrf)])
def logout(
    response: Response,
    voot_session: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
):
    if voot_session:
        session = db.scalar(
            select(AuthSession).where(
                AuthSession.token_hash == hash_session_token(voot_session),
                AuthSession.revoked_at.is_(None),
            )
        )
        if session:
            session.revoked_at = datetime.now(UTC)
            db.commit()
    response.delete_cookie("voot_session", path="/")
    response.delete_cookie("voot_csrf", path="/")
