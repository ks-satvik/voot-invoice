import hashlib
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.dependencies import get_current_user, require_csrf
from app.core.config import get_settings
from app.db.session import get_db
from app.models import (
    AuditEvent,
    Document,
    DocumentExtraction,
    DocumentStatus,
    ProcessingJob,
    ReviewComment,
    ReviewDecision,
    User,
)
from app.schemas.documents import (
    CommentRequest,
    DashboardResponse,
    DocumentListResponse,
    DocumentResponse,
    ExtractionResponse,
    ExtractionUpdate,
    ReviewRequest,
)
from app.services.audit import record_audit
from app.services.files import detect_file_type
from app.services.queue import get_queue
from app.services.state_machine import transition
from app.services.storage import get_storage

router = APIRouter(prefix="/documents", tags=["documents"])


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
    )


def scoped_document(db: Session, document_id: uuid.UUID, user: User) -> Document:
    doc = db.scalar(
        select(Document)
        .options(selectinload(Document.extraction))
        .where(Document.id == document_id, Document.organization_id == user.organization_id)
    )
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


@router.post(
    "", response_model=list[DocumentResponse], status_code=201, dependencies=[Depends(require_csrf)]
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
    for incoming in files:
        data = incoming.file.read(settings.max_upload_bytes + 1)
        if len(data) > settings.max_upload_bytes:
            raise HTTPException(413, f"{incoming.filename} exceeds the upload limit")
        try:
            content_type, extension = detect_file_type(data)
        except ValueError as exc:
            raise HTTPException(415, str(exc)) from exc
        doc_id = uuid.uuid4()
        key = f"{user.organization_id}/{doc_id}/original.{extension}"
        storage.save(key, data, content_type)
        doc = Document(
            id=doc_id,
            organization_id=user.organization_id,
            uploaded_by_id=user.id,
            original_filename=Path(incoming.filename or "document").name,
            content_type=content_type,
            byte_size=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            storage_key=key,
            status=DocumentStatus.QUEUED,
        )
        db.add(doc)
        # Flush the parent row first because child rows use scalar FK values rather than ORM
        # relationships; PostgreSQL correctly enforces ordering while SQLite tests may not.
        db.flush()
        job = ProcessingJob(
            organization_id=user.organization_id,
            document_id=doc_id,
            idempotency_key=f"initial:{doc_id}",
        )
        db.add(job)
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
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    filters = [Document.organization_id == user.organization_id]
    if status:
        filters.append(Document.status == status)
    if search:
        filters.append(
            or_(Document.original_filename.ilike(f"%{search}%"), Document.sha256 == search)
        )
    total = db.scalar(select(func.count()).select_from(Document).where(*filters)) or 0
    items = db.scalars(
        select(Document)
        .options(selectinload(Document.extraction))
        .where(*filters)
        .order_by(Document.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return DocumentListResponse(
        items=[serialize(item) for item in items], total=total, page=page, page_size=page_size
    )


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(
        select(Document.status, func.count())
        .where(Document.organization_id == user.organization_id)
        .group_by(Document.status)
    ).all()
    counts = {status: count for status, count in rows}
    return DashboardResponse(
        total=sum(counts.values()),
        needs_review=counts.get(DocumentStatus.NEEDS_REVIEW, 0),
        approved=counts.get(DocumentStatus.APPROVED, 0),
        failed=counts.get(DocumentStatus.FAILED, 0),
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
            "Content-Disposition": f'inline; filename="{doc.original_filename}"',
            "Cache-Control": "private, no-store",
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
    before = {key: str(getattr(extraction, key)) for key in type(payload).model_fields}
    for key, value in payload.model_dump().items():
        setattr(extraction, key, value)
    extraction.provider = "manual"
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
