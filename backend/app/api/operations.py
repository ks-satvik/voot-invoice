import re
import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import get_current_user, require_csrf, require_roles
from app.core.config import get_settings
from app.db.session import get_db
from app.models import (
    AuditEvent,
    Document,
    DocumentStatus,
    DuplicateMatch,
    GLAccount,
    GLSuggestion,
    JobStatus,
    JoinRequestStatus,
    Organization,
    ProcessingJob,
    Role,
    TeamJoinRequest,
    User,
    ValidationIssue,
    Vendor,
)
from app.schemas.operations import (
    DuplicateDispositionRequest,
    GLAccountWrite,
    ResolutionRequest,
    RoleUpdate,
    SettingsUpdate,
    VendorWrite,
)
from app.services.audit import record_audit
from app.services.queue import get_queue

router = APIRouter(tags=["operations"])


def _normalized_name(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


def _date_filters(column, date_from: date | None, date_to: date | None) -> list:
    filters = []
    if date_from:
        filters.append(column >= datetime.combine(date_from, datetime.min.time(), tzinfo=UTC))
    if date_to:
        filters.append(column <= datetime.combine(date_to, datetime.max.time(), tzinfo=UTC))
    return filters


def _vendor_payload(db: Session, vendor: Vendor) -> dict:
    documents = db.scalars(
        select(Document)
        .options(selectinload(Document.extraction))
        .where(Document.organization_id == vendor.organization_id, Document.vendor_id == vendor.id)
    ).all()
    spend: dict[str, Decimal] = defaultdict(Decimal)
    invoice_dates = []
    for document in documents:
        if document.extraction:
            if document.extraction.currency and document.extraction.total is not None:
                spend[document.extraction.currency] += document.extraction.total
            if document.extraction.invoice_date:
                invoice_dates.append(document.extraction.invoice_date)
    issue_count = (
        db.scalar(
            select(func.count())
            .select_from(ValidationIssue)
            .join(Document, Document.id == ValidationIssue.document_id)
            .where(
                Document.vendor_id == vendor.id,
                ValidationIssue.organization_id == vendor.organization_id,
            )
        )
        or 0
    )
    duplicate_count = (
        db.scalar(
            select(func.count())
            .select_from(DuplicateMatch)
            .join(Document, Document.id == DuplicateMatch.document_id)
            .where(
                Document.vendor_id == vendor.id,
                DuplicateMatch.organization_id == vendor.organization_id,
            )
        )
        or 0
    )
    return {
        "id": str(vendor.id),
        "name": vendor.name,
        "email": vendor.email,
        "address": vendor.address,
        "tax_identifier": vendor.tax_identifier,
        "is_active": vendor.is_active,
        "invoice_count": len(documents),
        "spend_by_currency": dict(spend),
        "latest_invoice_date": max(invoice_dates).isoformat() if invoice_dates else None,
        "exception_count": issue_count,
        "duplicate_count": duplicate_count,
    }


@router.get("/vendors")
def list_vendors(
    search: str | None = Query(None, max_length=100),
    active: bool | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    filters = [Vendor.organization_id == user.organization_id]
    if search:
        filters.append(Vendor.name.ilike(f"%{search}%"))
    if active is not None:
        filters.append(Vendor.is_active == active)
    vendors = db.scalars(select(Vendor).where(*filters).order_by(Vendor.name).limit(200)).all()
    return [_vendor_payload(db, vendor) for vendor in vendors]


@router.post("/vendors", status_code=201, dependencies=[Depends(require_csrf)])
def create_vendor(
    payload: VendorWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.ADMIN)),
):
    normalized = _normalized_name(payload.name)
    if db.scalar(
        select(Vendor).where(
            Vendor.organization_id == user.organization_id, Vendor.normalized_name == normalized
        )
    ):
        raise HTTPException(409, "A vendor with this normalized name already exists")
    vendor = Vendor(
        organization_id=user.organization_id, normalized_name=normalized, **payload.model_dump()
    )
    db.add(vendor)
    db.flush()
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        event_type="VENDOR_CREATED",
        details={"vendor_id": str(vendor.id), "name": vendor.name},
    )
    db.commit()
    return _vendor_payload(db, vendor)


@router.put("/vendors/{vendor_id}", dependencies=[Depends(require_csrf)])
def update_vendor(
    vendor_id: uuid.UUID,
    payload: VendorWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.ADMIN)),
):
    vendor = db.scalar(
        select(Vendor).where(Vendor.id == vendor_id, Vendor.organization_id == user.organization_id)
    )
    if not vendor:
        raise HTTPException(404, "Vendor not found")
    normalized = _normalized_name(payload.name)
    collision = db.scalar(
        select(Vendor).where(
            Vendor.organization_id == user.organization_id,
            Vendor.normalized_name == normalized,
            Vendor.id != vendor.id,
        )
    )
    if collision:
        raise HTTPException(409, "A vendor with this normalized name already exists")
    before = {"name": vendor.name, "email": vendor.email, "is_active": vendor.is_active}
    for key, value in payload.model_dump().items():
        setattr(vendor, key, value)
    vendor.normalized_name = normalized
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        event_type="VENDOR_UPDATED",
        details={"vendor_id": str(vendor.id), "before": before},
    )
    db.commit()
    return _vendor_payload(db, vendor)


@router.get("/vendors/{vendor_id}/documents")
def vendor_documents(
    vendor_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    if not db.scalar(
        select(Vendor.id).where(
            Vendor.id == vendor_id, Vendor.organization_id == user.organization_id
        )
    ):
        raise HTTPException(404, "Vendor not found")
    rows = db.scalars(
        select(Document)
        .options(selectinload(Document.extraction))
        .where(Document.organization_id == user.organization_id, Document.vendor_id == vendor_id)
        .order_by(Document.created_at.desc())
    ).all()
    return [
        {
            "id": str(item.id),
            "filename": item.original_filename,
            "status": item.status.value,
            "invoice_number": item.extraction.invoice_number if item.extraction else None,
            "currency": item.extraction.currency if item.extraction else None,
            "total": item.extraction.total if item.extraction else None,
        }
        for item in rows
    ]


@router.get("/gl-accounts")
def list_gl_accounts(
    active: bool | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    filters = [GLAccount.organization_id == user.organization_id]
    if active is not None:
        filters.append(GLAccount.is_active == active)
    accounts = db.scalars(select(GLAccount).where(*filters).order_by(GLAccount.code)).all()
    return [
        {
            "id": str(account.id),
            "code": account.code,
            "name": account.name,
            "description": account.description,
            "keywords": account.keywords,
            "is_active": account.is_active,
            "document_count": db.scalar(
                select(func.count())
                .select_from(GLSuggestion)
                .where(
                    GLSuggestion.organization_id == user.organization_id,
                    GLSuggestion.gl_account_id == account.id,
                )
            )
            or 0,
        }
        for account in accounts
    ]


@router.post("/gl-accounts", status_code=201, dependencies=[Depends(require_csrf)])
def create_gl_account(
    payload: GLAccountWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.ADMIN)),
):
    if db.scalar(
        select(GLAccount).where(
            GLAccount.organization_id == user.organization_id, GLAccount.code == payload.code
        )
    ):
        raise HTTPException(409, "GL account code already exists")
    account = GLAccount(organization_id=user.organization_id, **payload.model_dump())
    db.add(account)
    db.flush()
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        event_type="GL_ACCOUNT_CREATED",
        details={"account_id": str(account.id), "code": account.code},
    )
    db.commit()
    return {"id": str(account.id), **payload.model_dump()}


@router.put("/gl-accounts/{account_id}", dependencies=[Depends(require_csrf)])
def update_gl_account(
    account_id: uuid.UUID,
    payload: GLAccountWrite,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.ADMIN)),
):
    account = db.scalar(
        select(GLAccount).where(
            GLAccount.id == account_id, GLAccount.organization_id == user.organization_id
        )
    )
    if not account:
        raise HTTPException(404, "GL account not found")
    collision = db.scalar(
        select(GLAccount).where(
            GLAccount.organization_id == user.organization_id,
            GLAccount.code == payload.code,
            GLAccount.id != account.id,
        )
    )
    if collision:
        raise HTTPException(409, "GL account code already exists")
    for key, value in payload.model_dump().items():
        setattr(account, key, value)
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        event_type="GL_ACCOUNT_UPDATED",
        details={"account_id": str(account.id)},
    )
    db.commit()
    return {"id": str(account.id), **payload.model_dump()}


@router.get("/reviews")
def review_queue(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    documents = db.scalars(
        select(Document)
        .options(selectinload(Document.extraction))
        .where(
            Document.organization_id == user.organization_id,
            Document.status == DocumentStatus.NEEDS_REVIEW,
        )
        .order_by(Document.created_at)
    ).all()
    results = []
    for document in documents:
        issue_count = (
            db.scalar(
                select(func.count())
                .select_from(ValidationIssue)
                .where(
                    ValidationIssue.organization_id == user.organization_id,
                    ValidationIssue.document_id == document.id,
                    ValidationIssue.resolution_status == "OPEN",
                )
            )
            or 0
        )
        duplicate_count = (
            db.scalar(
                select(func.count())
                .select_from(DuplicateMatch)
                .where(
                    DuplicateMatch.organization_id == user.organization_id,
                    DuplicateMatch.document_id == document.id,
                    DuplicateMatch.disposition == "PENDING",
                )
            )
            or 0
        )
        extraction = document.extraction
        results.append(
            {
                "id": str(document.id),
                "filename": document.original_filename,
                "vendor_name": extraction.vendor_name if extraction else None,
                "currency": extraction.currency if extraction else None,
                "total": extraction.total if extraction else None,
                "review_priority": extraction.review_priority if extraction else 100,
                "review_reasons": extraction.review_reasons
                if extraction
                else ["Extraction unavailable"],
                "issue_count": issue_count,
                "duplicate_count": duplicate_count,
                "document_age_days": (
                    datetime.now(UTC)
                    - (
                        document.created_at
                        if document.created_at.tzinfo
                        else document.created_at.replace(tzinfo=UTC)
                    )
                ).days,
            }
        )
    return sorted(
        results,
        key=lambda row: (-row["review_priority"], -row["issue_count"], -row["duplicate_count"]),
    )


@router.get("/exceptions")
def exceptions(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    issues = db.execute(
        select(ValidationIssue, Document)
        .join(Document, Document.id == ValidationIssue.document_id)
        .where(ValidationIssue.organization_id == user.organization_id)
        .order_by(ValidationIssue.created_at.desc())
    ).all()
    duplicates = db.execute(
        select(DuplicateMatch, Document)
        .join(Document, Document.id == DuplicateMatch.document_id)
        .where(DuplicateMatch.organization_id == user.organization_id)
        .order_by(DuplicateMatch.created_at.desc())
    ).all()
    results = [
        {
            "id": str(issue.id),
            "kind": "VALIDATION",
            "document_id": str(document.id),
            "filename": document.original_filename,
            "severity": issue.severity,
            "code": issue.code,
            "explanation": issue.message,
            "evidence": issue.evidence,
            "status": issue.resolution_status,
            "created_at": issue.created_at,
        }
        for issue, document in issues
    ]
    results += [
        {
            "id": str(match.id),
            "kind": "DUPLICATE",
            "document_id": str(document.id),
            "matched_document_id": str(match.matched_document_id),
            "filename": document.original_filename,
            "severity": "WARNING",
            "code": match.match_type,
            "explanation": match.reason,
            "evidence": {"score": str(match.score) if match.score is not None else None},
            "status": match.disposition,
            "created_at": match.created_at,
        }
        for match, document in duplicates
    ]
    failed = db.scalars(
        select(Document).where(
            Document.organization_id == user.organization_id,
            Document.status == DocumentStatus.FAILED,
        )
    ).all()
    results += [
        {
            "id": str(document.id),
            "kind": "PROCESSING",
            "document_id": str(document.id),
            "filename": document.original_filename,
            "severity": "ERROR",
            "code": "EXTRACTION_FAILED",
            "explanation": document.failure_reason or "Processing failed",
            "evidence": {},
            "status": "OPEN",
            "created_at": document.updated_at,
        }
        for document in failed
    ]
    return sorted(results, key=lambda row: row["created_at"], reverse=True)


@router.post("/exceptions/{issue_id}/resolve", dependencies=[Depends(require_csrf)])
def resolve_issue(
    issue_id: uuid.UUID,
    payload: ResolutionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    issue = db.scalar(
        select(ValidationIssue).where(
            ValidationIssue.id == issue_id, ValidationIssue.organization_id == user.organization_id
        )
    )
    if not issue:
        raise HTTPException(404, "Validation issue not found")
    issue.resolution_status, issue.resolution_note = payload.status, payload.note
    issue.resolved_by_id, issue.resolved_at = user.id, datetime.now(UTC)
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        document_id=issue.document_id,
        event_type="VALIDATION_ISSUE_RESOLVED",
        details={"issue_id": str(issue.id), "status": payload.status, "note": payload.note},
    )
    db.commit()
    return {"id": str(issue.id), "status": issue.resolution_status}


@router.post("/duplicates/{match_id}/disposition", dependencies=[Depends(require_csrf)])
def disposition_duplicate(
    match_id: uuid.UUID,
    payload: DuplicateDispositionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    match = db.scalar(
        select(DuplicateMatch).where(
            DuplicateMatch.id == match_id, DuplicateMatch.organization_id == user.organization_id
        )
    )
    if not match:
        raise HTTPException(404, "Duplicate match not found")
    match.disposition, match.reviewed_by_id, match.reviewed_at = (
        payload.disposition,
        user.id,
        datetime.now(UTC),
    )
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        document_id=match.document_id,
        event_type="DUPLICATE_DISPOSITION_RECORDED",
        details={"match_id": str(match.id), "disposition": payload.disposition},
    )
    db.commit()
    return {"id": str(match.id), "disposition": match.disposition}


@router.get("/analytics")
def analytics(
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    filters = [
        Document.organization_id == user.organization_id,
        *_date_filters(Document.created_at, date_from, date_to),
    ]
    documents = db.scalars(
        select(Document)
        .options(selectinload(Document.extraction))
        .where(*filters)
        .order_by(Document.created_at)
    ).all()
    trends: dict[str, Counter] = defaultdict(Counter)
    vendor_values: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
    currency_values: dict[str, Decimal] = defaultdict(Decimal)
    for document in documents:
        day = document.created_at.date().isoformat()
        trends[day]["volume"] += 1
        trends[day][document.status.value.lower()] += 1
        if (
            document.extraction
            and document.extraction.currency
            and document.extraction.total is not None
        ):
            currency_values[document.extraction.currency] += document.extraction.total
            vendor_values[
                (document.extraction.vendor_name or "Unknown vendor", document.extraction.currency)
            ] += document.extraction.total
    doc_ids = [document.id for document in documents]
    issues = (
        db.scalars(
            select(ValidationIssue).where(
                ValidationIssue.organization_id == user.organization_id,
                ValidationIssue.document_id.in_(doc_ids),
            )
        ).all()
        if doc_ids
        else []
    )
    duplicates = (
        db.scalars(
            select(DuplicateMatch).where(
                DuplicateMatch.organization_id == user.organization_id,
                DuplicateMatch.document_id.in_(doc_ids),
            )
        ).all()
        if doc_ids
        else []
    )
    jobs = (
        db.scalars(
            select(ProcessingJob).where(
                ProcessingJob.organization_id == user.organization_id,
                ProcessingJob.document_id.in_(doc_ids),
            )
        ).all()
        if doc_ids
        else []
    )
    durations = [
        (job.completed_at - job.started_at).total_seconds()
        for job in jobs
        if job.started_at and job.completed_at
    ]
    return {
        "range": {"from": date_from, "to": date_to},
        "status_counts": dict(Counter(document.status.value for document in documents)),
        "currency_values": dict(currency_values),
        "trends": [{"date": day, **counts} for day, counts in trends.items()],
        "vendor_values": [
            {"vendor": vendor, "currency": currency, "value": value}
            for (vendor, currency), value in sorted(vendor_values.items())
        ],
        "exception_frequency": dict(Counter(issue.code for issue in issues)),
        "duplicate_warning_count": len(duplicates),
        "processing_duration_seconds": {
            "count": len(durations),
            "average": sum(durations) / len(durations) if durations else None,
        },
        "extraction_outcomes": {
            "success": sum(document.extraction is not None for document in documents),
            "failed": sum(document.status == DocumentStatus.FAILED for document in documents),
        },
    }


@router.get("/audit-events")
def audit_events(
    actor_id: uuid.UUID | None = None,
    action: str | None = Query(None, max_length=80),
    document_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    filters = [
        AuditEvent.organization_id == user.organization_id,
        *_date_filters(AuditEvent.created_at, date_from, date_to),
    ]
    if actor_id:
        filters.append(AuditEvent.actor_user_id == actor_id)
    if action:
        filters.append(AuditEvent.event_type == action)
    if document_id:
        filters.append(AuditEvent.document_id == document_id)
    events = db.execute(
        select(AuditEvent, User)
        .outerjoin(User, User.id == AuditEvent.actor_user_id)
        .where(*filters)
        .order_by(AuditEvent.created_at.desc())
        .limit(500)
    ).all()
    return [
        {
            "id": str(event.id),
            "timestamp": event.created_at,
            "actor_id": str(event.actor_user_id) if event.actor_user_id else None,
            "actor_name": actor.full_name if actor else "System",
            "organization_id": str(event.organization_id),
            "document_id": str(event.document_id) if event.document_id else None,
            "action": event.event_type,
            "details": event.details,
        }
        for event, actor in events
    ]


@router.get("/processing-jobs")
def processing_jobs(
    status: JobStatus | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.ADMIN)),
):
    filters = [ProcessingJob.organization_id == user.organization_id]
    if status:
        filters.append(ProcessingJob.status == status)
    jobs = db.execute(
        select(ProcessingJob, Document)
        .join(Document, Document.id == ProcessingJob.document_id)
        .where(*filters)
        .order_by(ProcessingJob.updated_at.desc())
        .limit(500)
    ).all()
    return [
        {
            "id": str(job.id),
            "document_id": str(job.document_id),
            "filename": document.original_filename,
            "status": job.status.value,
            "attempts": job.attempts,
            "last_error": job.error[:300] if job.error else None,
            "created_at": job.created_at,
            "updated_at": job.updated_at,
            "started_at": job.started_at,
            "completed_at": job.completed_at,
        }
        for job, document in jobs
    ]


@router.post("/processing-jobs/{job_id}/retry", dependencies=[Depends(require_csrf)])
def retry_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.ADMIN)),
):
    job = db.scalar(
        select(ProcessingJob).where(
            ProcessingJob.id == job_id, ProcessingJob.organization_id == user.organization_id
        )
    )
    if not job:
        raise HTTPException(404, "Processing job not found")
    document = db.scalar(
        select(Document).where(
            Document.id == job.document_id, Document.organization_id == user.organization_id
        )
    )
    if job.status != JobStatus.FAILED or not document or document.status != DocumentStatus.FAILED:
        raise HTTPException(409, "Only failed jobs with failed documents can be retried")
    job.status, job.attempts, job.error = JobStatus.QUEUED, 0, None
    job.started_at, job.completed_at = None, None
    document.status, document.failure_reason = DocumentStatus.QUEUED, None
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        document_id=document.id,
        event_type="PROCESSING_JOB_RETRIED",
        details={"job_id": str(job.id)},
    )
    db.commit()
    get_queue().enqueue(
        {"document_id": str(document.id), "organization_id": str(user.organization_id)}
    )
    return {"id": str(job.id), "status": job.status.value}


@router.get("/team")
def team(db: Session = Depends(get_db), user: User = Depends(require_roles(Role.ADMIN))):
    members = db.scalars(
        select(User).where(User.organization_id == user.organization_id).order_by(User.full_name)
    ).all()
    return [
        {
            "id": str(member.id),
            "email": member.email,
            "full_name": member.full_name,
            "role": member.role.value,
            "is_active": member.is_active,
            "created_at": member.created_at,
        }
        for member in members
    ]


@router.get("/team/join-requests")
def team_join_requests(
    search: str | None = Query(None, max_length=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.ADMIN)),
):
    filters = [
        TeamJoinRequest.organization_id == user.organization_id,
        TeamJoinRequest.status == JoinRequestStatus.PENDING,
    ]
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            TeamJoinRequest.email.ilike(term) | TeamJoinRequest.full_name.ilike(term)
        )
    requests = db.scalars(
        select(TeamJoinRequest)
        .where(*filters)
        .order_by(TeamJoinRequest.created_at.desc())
        .limit(50)
    ).all()
    return [
        {
            "id": str(item.id),
            "email": item.email,
            "full_name": item.full_name,
            "created_at": item.created_at,
        }
        for item in requests
    ]


@router.post(
    "/team/join-requests/{request_id}/approve",
    status_code=201,
    dependencies=[Depends(require_csrf)],
)
def approve_team_join_request(
    request_id: uuid.UUID,
    payload: RoleUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.ADMIN)),
):
    join_request = db.scalar(
        select(TeamJoinRequest).where(
            TeamJoinRequest.id == request_id,
            TeamJoinRequest.organization_id == user.organization_id,
            TeamJoinRequest.status == JoinRequestStatus.PENDING,
        )
    )
    if not join_request:
        raise HTTPException(404, "Pending join request not found")
    if not join_request.password_hash:
        raise HTTPException(409, "This join request no longer has usable credentials")
    if db.scalar(select(User).where(User.email == join_request.email)):
        raise HTTPException(409, "An account with this email already exists")
    member = User(
        organization_id=user.organization_id,
        email=join_request.email,
        full_name=join_request.full_name,
        password_hash=join_request.password_hash,
        role=Role(payload.role),
    )
    db.add(member)
    db.flush()
    join_request.status = JoinRequestStatus.APPROVED
    join_request.password_hash = None
    join_request.reviewed_at = datetime.now(UTC)
    join_request.approved_user_id = member.id
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        event_type="TEAM_JOIN_REQUEST_APPROVED",
        details={
            "request_id": str(join_request.id),
            "user_id": str(member.id),
            "email": member.email,
            "role": member.role.value,
        },
    )
    db.commit()
    return {
        "id": str(member.id),
        "email": member.email,
        "full_name": member.full_name,
        "role": member.role.value,
        "is_active": member.is_active,
        "created_at": member.created_at,
    }


@router.patch("/team/{member_id}/role", dependencies=[Depends(require_csrf)])
def update_role(
    member_id: uuid.UUID,
    payload: RoleUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(Role.ADMIN)),
):
    member = db.scalar(
        select(User).where(User.id == member_id, User.organization_id == user.organization_id)
    )
    if not member:
        raise HTTPException(404, "Team member not found")
    if member.role == Role.ADMIN and payload.role == "REVIEWER":
        admin_count = (
            db.scalar(
                select(func.count())
                .select_from(User)
                .where(
                    User.organization_id == user.organization_id,
                    User.role == Role.ADMIN,
                    User.is_active.is_(True),
                )
            )
            or 0
        )
        if admin_count <= 1:
            raise HTTPException(409, "The final organization administrator cannot be demoted")
    before = member.role.value
    member.role = Role(payload.role)
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        event_type="USER_ROLE_CHANGED",
        details={"user_id": str(member.id), "before": before, "after": payload.role},
    )
    db.commit()
    return {"id": str(member.id), "role": member.role.value}


@router.get("/workspace-settings")
def workspace_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    organization = db.get(Organization, user.organization_id)
    settings = get_settings()
    configured = bool(
        settings.azure_document_intelligence_endpoint and settings.azure_document_intelligence_key
    )
    mode = (
        "DEMO_FIXTURE"
        if settings.extraction_provider in {"fixture", "demo_fixture"}
        else "AZURE_DOCUMENT_INTELLIGENCE"
        if settings.extraction_provider == "azure" and configured
        else "UNAVAILABLE"
    )
    return {
        "organization": {
            "id": str(organization.id),
            "name": organization.name,
            "preferences": organization.preferences,
        },
        "profile": {
            "id": str(user.id),
            "full_name": user.full_name,
            "email": user.email,
            "role": user.role.value,
        },
        "extraction": {
            "mode": mode,
            "configured": configured,
            "supported_document_types": ["PDF", "JPEG", "PNG"],
        },
        "azure_openai": {
            "configured": bool(
                settings.azure_openai_endpoint
                and settings.azure_openai_api_key
                and settings.azure_openai_deployment
            )
        },
    }


@router.patch("/workspace-settings", dependencies=[Depends(require_csrf)])
def update_settings(
    payload: SettingsUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    organization = db.get(Organization, user.organization_id)
    if payload.organization_name is not None:
        if user.role != Role.ADMIN:
            raise HTTPException(403, "Only administrators can rename the organization")
        collision = db.scalar(
            select(Organization).where(
                Organization.name == payload.organization_name, Organization.id != organization.id
            )
        )
        if collision:
            raise HTTPException(409, "Organization name already exists")
        organization.name = payload.organization_name
    if payload.preferences is not None:
        if user.role != Role.ADMIN:
            raise HTTPException(403, "Only administrators can update workspace preferences")
        organization.preferences = payload.preferences
    if payload.full_name is not None:
        user.full_name = payload.full_name
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        event_type="WORKSPACE_SETTINGS_UPDATED",
    )
    db.commit()
    return workspace_settings(db, user)
