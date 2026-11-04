import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import select, text
from sqlalchemy.orm.exc import StaleDataError

from app.api.auth import router as auth_router
from app.api.documents import router as documents_router
from app.api.operations import router as operations_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.metrics import metrics
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import Organization, Role, User

configure_logging()
settings = get_settings()
logger = logging.getLogger("voot.api")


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
    supplied_request_id = request.headers.get("X-Request-ID")
    try:
        request.state.request_id = str(uuid.UUID(supplied_request_id))
    except (TypeError, ValueError):
        request.state.request_id = str(uuid.uuid4())
    started = time.perf_counter()
    response = await call_next(request)
    duration = time.perf_counter() - started
    route = getattr(request.scope.get("route"), "path", request.url.path)
    metrics.observe_request(request.method, route, response.status_code, duration)
    logger.info(
        "request_completed",
        extra={
            "request_id": request.state.request_id,
            "organization_id": getattr(request.state, "organization_id", None),
            "user_id": getattr(request.state, "user_id", None),
            "method": request.method,
            "route": route,
            "status_code": response.status_code,
            "duration_ms": round(duration * 1000, 2),
        },
    )
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob:; "
        "frame-src 'self' blob:; connect-src 'self' ws: wss:"
    )
    return response


@app.exception_handler(Exception)
async def unhandled_error(request: Request, exc: Exception):
    logger.exception(
        "unhandled_request_error",
        extra={
            "request_id": getattr(request.state, "request_id", None),
            "organization_id": getattr(request.state, "organization_id", None),
            "error_category": type(exc).__name__,
        },
    )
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


@app.exception_handler(StaleDataError)
async def concurrent_update_error(request: Request, exc: StaleDataError):
    return JSONResponse(
        status_code=409,
        content={
            "error": {
                "code": "CONCURRENT_UPDATE",
                "message": "This record changed while you were editing it. Refresh and try again.",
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
        checks = {
            "database": "ready",
            "extraction_provider": settings.extraction_provider,
            "storage_provider": settings.storage_provider,
        }
        return {"status": "ready", "checks": checks}
    except Exception:
        return JSONResponse(status_code=503, content={"status": "not_ready"})


@app.get("/metrics", include_in_schema=False)
def operational_metrics():
    return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4")
