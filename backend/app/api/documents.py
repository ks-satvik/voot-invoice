import csv
import hashlib
import io
import re
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import get_current_user, require_csrf
from app.core.config import get_settings
from app.core.rate_limit import upload_rate_limit
from app.db.session import get_db
from app.models import (
    AuditEvent,
    CorrectionEmailDraft,
    Document,
    DocumentExtraction,
    DocumentStatus,
    DuplicateMatch,
    GLAccount,
    GLSuggestion,
    JobStatus,
    ProcessingJob,
    ReviewComment,
    ReviewDecision,
    User,
    ValidationIssue,
    Vendor,
)
from app.providers.openai import AzureOpenAIProvider, LLMUnavailableError
from app.schemas.documents import (
    CommentRequest,
    DashboardResponse,
    DocumentListResponse,
    DocumentResponse,
    EmailDraftRequest,
    ExtractionResponse,
    ExtractionUpdate,
    ReviewRequest,
)
from app.services.audit import record_audit
from app.services.email_drafts import create_email_draft
from app.services.files import detect_file_type
from app.services.gl_recommendations import recommend_gl_accounts
from app.services.queue import get_queue
from app.services.state_machine import transition
from app.services.storage import get_storage

router = APIRouter(prefix="/documents", tags=["documents"])


def safe_display_filename(value: str | None, extension: str) -> str:
    basename = Path(value or f"document.{extension}").name
    cleaned = re.sub(r"[\x00-\x1f\x7f\"\\]", "_", basename).strip(". ")
    return (cleaned or f"document.{extension}")[:255]


def serialize(document: Document) -> DocumentResponse:
    extraction = None
    if document.extraction:
        extraction = ExtractionResponse(
            vendor_name=document.extraction.vendor_name,
            invoice_number=document.extraction.invoice_number,
            invoice_date=document.extraction.invoice_date,
            due_date=document.extraction.due_date,
            currency=document.extraction.currency,
            subtotal=document.extraction.subtotal,
            tax=document.extraction.tax,
            total=document.extraction.total,
            confidence=document.extraction.confidence,
            provider=document.extraction.provider,
            document_type=document.extraction.document_type,
            vendor_address=document.extraction.vendor_address,
            vendor_tax_identifier=document.extraction.vendor_tax_identifier,
            customer_name=document.extraction.customer_name,
            customer_address=document.extraction.customer_address,
            purchase_order_number=document.extraction.purchase_order_number,
            discounts=document.extraction.discounts,
            shipping=document.extraction.shipping,
            amount_due=document.extraction.amount_due,
            payment_terms=document.extraction.payment_terms,
            provider_model_id=document.extraction.provider_model_id,
            provider_model_version=document.extraction.provider_model_version,
            classification_confidence=document.extraction.classification_confidence,
            field_confidences=document.extraction.field_confidences,
            evidence=document.extraction.evidence,
            review_priority=document.extraction.review_priority,
            review_reasons=document.extraction.review_reasons,
            human_corrected_fields=document.extraction.human_corrected_fields,
            line_items=[
                {
                    "id": str(item.id),
                    "description": item.description,
                    "quantity": item.quantity,
                    "unit_price": item.unit_price,
                    "tax": item.tax,
                    "amount": item.amount,
                    "evidence": item.evidence,
                }
                for item in document.extraction.line_items
            ],
        )
    return DocumentResponse(
        id=str(document.id),
        original_filename=document.original_filename,
        content_type=document.content_type,
        byte_size=document.byte_size,
        status=document.status.value,
        failure_reason=document.failure_reason,
        created_at=document.created_at,
        updated_at=document.updated_at,
        extraction=extraction,
        vendor_id=str(document.vendor_id) if document.vendor_id else None,
    )


def scoped_document(db: Session, document_id: uuid.UUID, user: User) -> Document:
    doc = db.scalar(
        select(Document)
        .options(selectinload(Document.extraction).selectinload(DocumentExtraction.line_items))
        .where(Document.id == document_id, Document.organization_id == user.organization_id)
    )
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


@router.post(
    "",
    response_model=list[DocumentResponse],
    status_code=201,
    dependencies=[Depends(require_csrf), Depends(upload_rate_limit)],
)
def upload_documents(
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not files or len(files) > 20:
        raise HTTPException(400, "Upload between 1 and 20 files")
    settings, storage, queue = get_settings(), get_storage(), get_queue()
    created: list[Document] = []
    saved_keys: list[str] = []
    try:
        for incoming in files:
            data = incoming.file.read(settings.max_upload_bytes + 1)
            if len(data) > settings.max_upload_bytes:
                raise HTTPException(413, "A file exceeds the configured upload limit")
            try:
                content_type, extension = detect_file_type(data)
            except ValueError as exc:
                raise HTTPException(415, str(exc)) from exc
            doc_id = uuid.uuid4()
            key = f"{user.organization_id}/{doc_id}/original.{extension}"
            storage.save(key, data, content_type)
            saved_keys.append(key)
            doc = Document(
                id=doc_id,
                organization_id=user.organization_id,
                uploaded_by_id=user.id,
                original_filename=safe_display_filename(incoming.filename, extension),
                content_type=content_type,
                byte_size=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                storage_key=key,
                status=DocumentStatus.QUEUED,
            )
            db.add(doc)
            db.flush()
            db.add(
                ProcessingJob(
                    organization_id=user.organization_id,
                    document_id=doc_id,
                    idempotency_key=f"initial:{doc_id}",
                )
            )
            record_audit(
                db,
                organization_id=user.organization_id,
                actor_user_id=user.id,
                document_id=doc_id,
                event_type="DOCUMENT_UPLOADED",
                details={"filename": doc.original_filename},
            )
            created.append(doc)
        db.commit()
    except Exception:
        db.rollback()
        for key in saved_keys:
            try:
                storage.delete(key)
            except Exception:
                pass
        raise
    for doc in created:
        try:
            queue.enqueue(
                {"document_id": str(doc.id), "organization_id": str(user.organization_id)}
            )
        except Exception as exc:
            doc.status, doc.failure_reason = DocumentStatus.FAILED, "Queue service unavailable"
            db.add(doc)
            db.commit()
            raise HTTPException(503, "Document saved, but processing could not be queued") from exc
    return [serialize(doc) for doc in created]


@router.get("", response_model=DocumentListResponse)
def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: DocumentStatus | None = None,
    search: str | None = Query(None, max_length=100),
    date_from: date | None = None,
    date_to: date | None = None,
    document_type: str | None = Query(None, max_length=40),
    has_duplicates: bool | None = None,
    has_exceptions: bool | None = None,
    sort_by: str = Query(
        "created_at", pattern="^(created_at|updated_at|invoice_date|total|vendor_name)$"
    ),
    sort_order: str = Query("desc", pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    filters = [Document.organization_id == user.organization_id]
    if status:
        filters.append(Document.status == status)
    if date_from:
        filters.append(
            Document.created_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=UTC)
        )
    if date_to:
        filters.append(
            Document.created_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=UTC)
        )
    query = select(Document).outerjoin(
        DocumentExtraction, DocumentExtraction.document_id == Document.id
    )
    if search:
        filters.append(
            or_(
                Document.original_filename.ilike(f"%{search}%"),
                Document.sha256 == search,
                DocumentExtraction.invoice_number.ilike(f"%{search}%"),
                DocumentExtraction.vendor_name.ilike(f"%{search}%"),
            )
        )
    if document_type:
        filters.append(DocumentExtraction.document_type == document_type)
    if has_duplicates is True:
        filters.append(
            select(DuplicateMatch.id)
            .where(
                DuplicateMatch.document_id == Document.id,
                DuplicateMatch.organization_id == user.organization_id,
                DuplicateMatch.disposition == "PENDING",
            )
            .exists()
        )
    if has_duplicates is False:
        filters.append(
            ~select(DuplicateMatch.id)
            .where(
                DuplicateMatch.document_id == Document.id,
                DuplicateMatch.organization_id == user.organization_id,
                DuplicateMatch.disposition == "PENDING",
            )
            .exists()
        )
    if has_exceptions is True:
        filters.append(
            select(ValidationIssue.id)
            .where(
                ValidationIssue.document_id == Document.id,
                ValidationIssue.organization_id == user.organization_id,
                ValidationIssue.resolution_status == "OPEN",
            )
            .exists()
        )
    if has_exceptions is False:
        filters.append(
            ~select(ValidationIssue.id)
            .where(
                ValidationIssue.document_id == Document.id,
                ValidationIssue.organization_id == user.organization_id,
                ValidationIssue.resolution_status == "OPEN",
            )
            .exists()
        )
    total = db.scalar(select(func.count()).select_from(query.where(*filters).subquery())) or 0
    sort_columns = {
        "created_at": Document.created_at,
        "updated_at": Document.updated_at,
        "invoice_date": DocumentExtraction.invoice_date,
        "total": DocumentExtraction.total,
        "vendor_name": DocumentExtraction.vendor_name,
    }
    ordering = desc(sort_columns[sort_by]) if sort_order == "desc" else asc(sort_columns[sort_by])
    items = db.scalars(
        query.options(selectinload(Document.extraction).selectinload(DocumentExtraction.line_items))
        .where(*filters)
        .order_by(ordering, Document.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    serialized = []
    for item in items:
        response = serialize(item)
        response.exception_count = (
            db.scalar(
                select(func.count())
                .select_from(ValidationIssue)
                .where(
                    ValidationIssue.organization_id == user.organization_id,
                    ValidationIssue.document_id == item.id,
                    ValidationIssue.resolution_status == "OPEN",
                )
            )
            or 0
        )
        response.duplicate_count = (
            db.scalar(
                select(func.count())
                .select_from(DuplicateMatch)
                .where(
                    DuplicateMatch.organization_id == user.organization_id,
                    DuplicateMatch.document_id == item.id,
                    DuplicateMatch.disposition == "PENDING",
                )
            )
            or 0
        )
        serialized.append(response)
    return DocumentListResponse(items=serialized, total=total, page=page, page_size=page_size)


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    document_filters = [Document.organization_id == user.organization_id]
    if date_from:
        document_filters.append(
            Document.created_at >= datetime.combine(date_from, datetime.min.time(), tzinfo=UTC)
        )
    if date_to:
        document_filters.append(
            Document.created_at <= datetime.combine(date_to, datetime.max.time(), tzinfo=UTC)
        )
    rows = db.execute(
        select(Document.status, func.count()).where(*document_filters).group_by(Document.status)
    ).all()
    counts = {status: count for status, count in rows}
    issue_count = (
        db.scalar(
            select(func.count())
            .select_from(ValidationIssue)
            .join(Document, Document.id == ValidationIssue.document_id)
            .where(ValidationIssue.organization_id == user.organization_id, *document_filters[1:])
        )
        or 0
    )
    duplicate_count = (
        db.scalar(
            select(func.count())
            .select_from(DuplicateMatch)
            .join(Document, Document.id == DuplicateMatch.document_id)
            .where(DuplicateMatch.organization_id == user.organization_id, *document_filters[1:])
        )
        or 0
    )
    totals = db.execute(
        select(DocumentExtraction.currency, func.sum(DocumentExtraction.total))
        .join(Document, Document.id == DocumentExtraction.document_id)
        .where(
            DocumentExtraction.organization_id == user.organization_id,
            DocumentExtraction.currency.is_not(None),
            DocumentExtraction.total.is_not(None),
            *document_filters[1:],
        )
        .group_by(DocumentExtraction.currency)
    ).all()
    recent_activity = db.execute(
        select(AuditEvent, User)
        .outerjoin(User, User.id == AuditEvent.actor_user_id)
        .where(AuditEvent.organization_id == user.organization_id)
        .order_by(AuditEvent.created_at.desc())
        .limit(8)
    ).all()
    recent_decisions = db.execute(
        select(ReviewDecision, Document)
        .join(Document, Document.id == ReviewDecision.document_id)
        .where(ReviewDecision.organization_id == user.organization_id, *document_filters[1:])
        .order_by(ReviewDecision.created_at.desc())
        .limit(8)
    ).all()
    trend_documents = db.scalars(
        select(Document).where(*document_filters).order_by(Document.created_at)
    ).all()
    trends_by_day: dict[str, dict] = {}
    for document in trend_documents:
        day = document.created_at.date().isoformat()
        bucket = trends_by_day.setdefault(
            day, {"date": day, "uploaded": 0, "approved": 0, "rejected": 0, "failed": 0}
        )
        bucket["uploaded"] += 1
        if document.status == DocumentStatus.APPROVED:
            bucket["approved"] += 1
        elif document.status == DocumentStatus.REJECTED:
            bucket["rejected"] += 1
        elif document.status == DocumentStatus.FAILED:
            bucket["failed"] += 1
    review_documents = db.scalars(
        select(Document)
        .options(selectinload(Document.extraction))
        .where(
            Document.organization_id == user.organization_id,
            Document.status == DocumentStatus.NEEDS_REVIEW,
        )
        .order_by(Document.created_at)
        .limit(10)
    ).all()
    review_workload = [
        {
            "document_id": str(document.id),
            "filename": document.original_filename,
            "priority": document.extraction.review_priority if document.extraction else 100,
            "age_days": (
                datetime.now(UTC)
                - (
                    document.created_at
                    if document.created_at.tzinfo
                    else document.created_at.replace(tzinfo=UTC)
                )
            ).days,
        }
        for document in review_documents
    ]
    return DashboardResponse(
        total=sum(counts.values()),
        needs_review=counts.get(DocumentStatus.NEEDS_REVIEW, 0),
        approved=counts.get(DocumentStatus.APPROVED, 0),
        rejected=counts.get(DocumentStatus.REJECTED, 0),
        failed=counts.get(DocumentStatus.FAILED, 0),
        validation_issues=issue_count,
        duplicate_warnings=duplicate_count,
        totals_by_currency={currency: total for currency, total in totals},
        review_workload=review_workload,
        trends=list(trends_by_day.values()),
        recent_activity=[
            {
                "id": str(event.id),
                "action": event.event_type,
                "timestamp": event.created_at,
                "actor": actor.full_name if actor else "System",
                "document_id": str(event.document_id) if event.document_id else None,
            }
            for event, actor in recent_activity
        ],
        recent_decisions=[
            {
                "document_id": str(document.id),
                "filename": document.original_filename,
                "decision": decision.decision,
                "timestamp": decision.created_at,
            }
            for decision, document in recent_decisions
        ],
    )


def _safe_csv(value: object) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@router.get("/export")
def export_reviewed(
    format: str = Query("csv", pattern="^(csv|json)$"),
    document_ids: str | None = Query(None, max_length=4000),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    export_filters = [
        Document.organization_id == user.organization_id,
        Document.status.in_([DocumentStatus.APPROVED, DocumentStatus.REJECTED]),
    ]
    if document_ids:
        try:
            selected_ids = [uuid.UUID(item) for item in document_ids.split(",") if item]
        except ValueError as exc:
            raise HTTPException(422, "document_ids must be comma-separated UUIDs") from exc
        if len(selected_ids) > 100:
            raise HTTPException(422, "At most 100 documents may be exported at once")
        export_filters.append(Document.id.in_(selected_ids))
    documents = db.scalars(
        select(Document)
        .options(selectinload(Document.extraction))
        .where(*export_filters)
        .order_by(Document.created_at)
    ).all()
    records = [
        {
            "document_id": str(document.id),
            "status": document.status.value,
            "filename": document.original_filename,
            "vendor_name": document.extraction.vendor_name if document.extraction else None,
            "invoice_number": document.extraction.invoice_number if document.extraction else None,
            "invoice_date": (
                document.extraction.invoice_date.isoformat()
                if document.extraction and document.extraction.invoice_date
                else None
            ),
            "currency": document.extraction.currency if document.extraction else None,
            "total_amount": (
                str(document.extraction.total)
                if document.extraction and document.extraction.total is not None
                else None
            ),
        }
        for document in documents
    ]
    if format == "json":
        return JSONResponse(
            records, headers={"Content-Disposition": "attachment; filename=voot-reviewed.json"}
        )
    fieldnames = [
        "document_id",
        "status",
        "filename",
        "vendor_name",
        "invoice_number",
        "invoice_date",
        "currency",
        "total_amount",
    ]
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows({key: _safe_csv(value) for key, value in record.items()} for record in records)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=voot-reviewed.csv"},
    )


@router.get("/{document_id}", response_model=DocumentResponse)
def get_document(
    document_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    return serialize(scoped_document(db, document_id, user))


@router.get("/{document_id}/file")
def download_file(
    document_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    doc = scoped_document(db, document_id, user)
    data = get_storage().read(doc.storage_key)
    return Response(
        data,
        media_type=doc.content_type,
        headers={
            "Content-Disposition": (
                f'inline; filename="document"; filename*=UTF-8\'\'{quote(doc.original_filename)}'
            ),
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "sandbox; default-src 'none'; img-src data: blob:",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.put(
    "/{document_id}/extraction",
    response_model=DocumentResponse,
    dependencies=[Depends(require_csrf)],
)
def update_extraction(
    document_id: uuid.UUID,
    payload: ExtractionUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = scoped_document(db, document_id, user)
    if doc.status in {DocumentStatus.APPROVED, DocumentStatus.REJECTED}:
        raise HTTPException(409, "Finalized documents cannot be edited")
    extraction = doc.extraction or DocumentExtraction(
        document_id=doc.id, organization_id=user.organization_id, provider="manual"
    )
    proposed = payload.model_dump()
    subtotal = proposed.get("subtotal")
    tax = proposed.get("tax")
    total = proposed.get("total")
    if subtotal is not None and tax is not None and total is not None:
        expected = subtotal + tax - (extraction.discounts or 0) + (extraction.shipping or 0)
        if abs(total - expected) > get_settings().validation_amount_tolerance:
            raise HTTPException(422, f"Total must reconcile to {expected}")
    before = {key: str(getattr(extraction, key)) for key in type(payload).model_fields}
    corrected = set(extraction.human_corrected_fields or [])
    for key, value in proposed.items():
        if getattr(extraction, key) != value:
            corrected.add(key)
        setattr(extraction, key, value)
    extraction.provider = "manual"
    extraction.human_corrected_fields = sorted(corrected)
    db.add(extraction)
    if doc.status in {DocumentStatus.UPLOADED, DocumentStatus.FAILED}:
        doc.status = DocumentStatus.NEEDS_REVIEW
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        document_id=doc.id,
        event_type="EXTRACTION_EDITED",
        details={"before": before, "after": payload.model_dump(mode="json")},
    )
    db.commit()
    db.refresh(doc)
    return serialize(scoped_document(db, document_id, user))


@router.put("/{document_id}/vendor", dependencies=[Depends(require_csrf)])
def link_vendor(
    document_id: uuid.UUID,
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    document = scoped_document(db, document_id, user)
    raw_vendor_id = payload.get("vendor_id")
    vendor_id = uuid.UUID(raw_vendor_id) if raw_vendor_id else None
    if vendor_id and not db.scalar(
        select(Vendor.id).where(
            Vendor.id == vendor_id,
            Vendor.organization_id == user.organization_id,
            Vendor.is_active.is_(True),
        )
    ):
        raise HTTPException(404, "Active vendor not found")
    document.vendor_id = vendor_id
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        document_id=document.id,
        event_type="DOCUMENT_VENDOR_LINKED",
        details={"vendor_id": str(vendor_id) if vendor_id else None},
    )
    db.commit()
    return {"document_id": str(document.id), "vendor_id": str(vendor_id) if vendor_id else None}


@router.get("/{document_id}/comments")
def review_comments(
    document_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    scoped_document(db, document_id, user)
    comments = db.execute(
        select(ReviewComment, User)
        .join(User, User.id == ReviewComment.user_id)
        .where(
            ReviewComment.organization_id == user.organization_id,
            ReviewComment.document_id == document_id,
        )
        .order_by(ReviewComment.created_at)
    ).all()
    return [
        {
            "id": str(comment.id),
            "body": comment.body,
            "created_at": comment.created_at,
            "user_id": str(author.id),
            "author": author.full_name,
        }
        for comment, author in comments
    ]


@router.post(
    "/{document_id}/review", response_model=DocumentResponse, dependencies=[Depends(require_csrf)]
)
def review(
    document_id: uuid.UUID,
    payload: ReviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = scoped_document(db, document_id, user)
    try:
        doc.status = transition(doc.status, DocumentStatus(payload.decision))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    db.add(
        ReviewDecision(
            organization_id=user.organization_id,
            document_id=doc.id,
            user_id=user.id,
            decision=payload.decision,
            reason=payload.reason,
        )
    )
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        document_id=doc.id,
        event_type=f"DOCUMENT_{payload.decision}",
        details={"reason": payload.reason},
    )
    db.commit()
    return serialize(doc)


@router.post("/{document_id}/comments", status_code=201, dependencies=[Depends(require_csrf)])
def add_comment(
    document_id: uuid.UUID,
    payload: CommentRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = scoped_document(db, document_id, user)
    comment = ReviewComment(
        organization_id=user.organization_id, document_id=doc.id, user_id=user.id, body=payload.body
    )
    db.add(comment)
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        document_id=doc.id,
        event_type="COMMENT_ADDED",
        details={"comment_id": str(comment.id)},
    )
    db.commit()
    return {"id": str(comment.id), "body": comment.body, "created_at": comment.created_at}


@router.get("/{document_id}/audit")
def audit_history(
    document_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    scoped_document(db, document_id, user)
    events = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.document_id == document_id,
            AuditEvent.organization_id == user.organization_id,
        )
        .order_by(AuditEvent.created_at.desc())
    ).all()
    return [
        {
            "id": str(event.id),
            "event_type": event.event_type,
            "details": event.details,
            "created_at": event.created_at,
            "actor_user_id": str(event.actor_user_id) if event.actor_user_id else None,
        }
        for event in events
    ]


@router.get("/{document_id}/validation-issues")
def validation_issues(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_document(db, document_id, user)
    issues = db.scalars(
        select(ValidationIssue)
        .where(
            ValidationIssue.document_id == document_id,
            ValidationIssue.organization_id == user.organization_id,
        )
        .order_by(ValidationIssue.created_at)
    ).all()
    return [
        {
            "id": str(issue.id),
            "rule_code": issue.code,
            "severity": issue.severity,
            "field_name": issue.field_name,
            "message": issue.message,
            "expected_value": issue.expected_value,
            "actual_value": issue.actual_value,
            "evidence": issue.evidence,
            "requires_review": issue.requires_review,
        }
        for issue in issues
    ]


@router.get("/{document_id}/duplicates")
def duplicates(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_document(db, document_id, user)
    matches = db.scalars(
        select(DuplicateMatch).where(
            DuplicateMatch.document_id == document_id,
            DuplicateMatch.organization_id == user.organization_id,
        )
    ).all()
    return [
        {
            "id": str(match.id),
            "matched_document_id": str(match.matched_document_id),
            "match_type": match.match_type,
            "reason": match.reason,
            "score": str(match.score) if match.score is not None else None,
        }
        for match in matches
    ]


@router.post("/{document_id}/reprocess", dependencies=[Depends(require_csrf)])
def reprocess(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    document = scoped_document(db, document_id, user)
    if document.status not in {DocumentStatus.NEEDS_REVIEW, DocumentStatus.FAILED}:
        raise HTTPException(409, "Only failed or reviewable documents can be reprocessed")
    job = db.scalar(select(ProcessingJob).where(ProcessingJob.document_id == document.id))
    if not job:
        raise HTTPException(409, "Processing job is missing")
    job.status, job.attempts, job.error = JobStatus.QUEUED, 0, None
    document.status, document.failure_reason = DocumentStatus.QUEUED, None
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        document_id=document.id,
        event_type="DOCUMENT_REPROCESS_QUEUED",
    )
    db.commit()
    get_queue().enqueue(
        {"document_id": str(document.id), "organization_id": str(user.organization_id)}
    )
    return {"document_id": str(document.id), "status": document.status.value}


@router.post("/{document_id}/gl-suggestions", dependencies=[Depends(require_csrf)])
def generate_gl_suggestions(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    document = scoped_document(db, document_id, user)
    settings = get_settings()
    llm = None
    if (
        settings.azure_openai_endpoint
        and settings.azure_openai_api_key
        and settings.azure_openai_deployment
    ):
        llm = AzureOpenAIProvider(settings)
    recommendations = recommend_gl_accounts(db, document, llm=llm)
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        document_id=document.id,
        event_type="GL_SUGGESTIONS_GENERATED",
        details={"provider": "azure_openai" if llm else "rules", "count": len(recommendations)},
    )
    db.commit()
    return [
        {
            "account_id": str(item.account.id),
            "account_code": item.account.code,
            "account_name": item.account.name,
            "reason": item.reason,
            "supporting_document_fields": item.supporting_fields,
            "rules_score": str(item.score) if item.provider == "rules" else None,
            "provider": item.provider,
            "recommendation_rank": rank,
        }
        for rank, item in enumerate(recommendations, 1)
    ]


@router.get("/{document_id}/gl-suggestions")
def get_gl_suggestions(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_document(db, document_id, user)
    rows = db.execute(
        select(GLSuggestion, GLAccount)
        .join(GLAccount, GLAccount.id == GLSuggestion.gl_account_id)
        .where(
            GLSuggestion.document_id == document_id,
            GLSuggestion.organization_id == user.organization_id,
        )
        .order_by(GLSuggestion.recommendation_rank)
    ).all()
    return [
        {
            "id": str(suggestion.id),
            "account_id": str(account.id),
            "account_code": account.code,
            "account_name": account.name,
            "reason": suggestion.explanation,
            "supporting_document_fields": suggestion.supporting_document_fields,
            "provider": suggestion.provider,
            "recommendation_rank": suggestion.recommendation_rank,
        }
        for suggestion, account in rows
    ]


@router.post("/{document_id}/email-drafts", dependencies=[Depends(require_csrf)])
def generate_email_draft(
    document_id: uuid.UUID,
    payload: EmailDraftRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    document = scoped_document(db, document_id, user)
    try:
        provider = AzureOpenAIProvider(get_settings())
    except LLMUnavailableError as exc:
        raise HTTPException(503, str(exc)) from exc
    try:
        draft = create_email_draft(db, document, user.id, payload.issue_ids, provider)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc
    db.flush()
    record_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        document_id=document.id,
        event_type="CORRECTION_EMAIL_DRAFTED",
        details={"draft_id": str(draft.id), "issue_count": len(payload.issue_ids)},
    )
    db.commit()
    return {
        "id": str(draft.id),
        "subject": draft.subject,
        "body": draft.body,
        "referenced_issue_ids": draft.referenced_issue_ids,
        "provider": draft.provider,
    }


@router.get("/{document_id}/email-drafts")
def email_drafts(
    document_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    scoped_document(db, document_id, user)
    drafts = db.scalars(
        select(CorrectionEmailDraft)
        .where(
            CorrectionEmailDraft.document_id == document_id,
            CorrectionEmailDraft.organization_id == user.organization_id,
        )
        .order_by(CorrectionEmailDraft.created_at.desc())
    ).all()
    return [
        {
            "id": str(draft.id),
            "subject": draft.subject,
            "body": draft.body,
            "referenced_issue_ids": draft.referenced_issue_ids,
            "provider": draft.provider,
            "created_at": draft.created_at,
        }
        for draft in drafts
    ]
