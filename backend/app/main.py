import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select, text

from app.api.auth import router as auth_router
from app.api.documents import router as documents_router
from app.api.operations import router as operations_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Organization, Role, User

configure_logging()
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.app_env == "development":
        with SessionLocal() as db:
            existing = db.scalar(select(User).where(User.email == settings.bootstrap_admin_email))
            if not existing:
                organization = db.scalar(
                    select(Organization).where(Organization.name == "VOOT Demo Organization")
                )
                if not organization:
                    organization = Organization(name="VOOT Demo Organization")
                    db.add(organization)
                    db.flush()
                db.add(
                    User(
                        organization_id=organization.id,
                        email=settings.bootstrap_admin_email,
                        full_name="Demo Administrator",
                        password_hash=hash_password(settings.bootstrap_admin_password),
                        role=Role.ADMIN,
                    )
                )
                db.commit()
    yield


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(operations_router, prefix="/api/v1")


@app.middleware("http")
async def request_id(request: Request, call_next):
    request.state.request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred",
                "request_id": request.state.request_id,
            }
        },
    )


@app.get("/health")
def health():
    return {"status": "healthy", "service": "voot-api"}


@app.get("/ready")
def ready():
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready"})
