import logging
import time
import uuid

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.models import (
    Document,
    DocumentExtraction,
    DocumentLineItem,
    DocumentStatus,
    JobStatus,
    ProcessingJob,
)
from app.providers.extraction import FixtureExtractionProvider
from app.services.audit import record_audit
from app.services.queue import QueueMessage, get_queue
from app.services.storage import get_storage
from sqlalchemy import select
from sqlalchemy.orm import selectinload

configure_logging()
logger = logging.getLogger("voot.worker")
MAX_ATTEMPTS = 3


def process_message(message: QueueMessage) -> None:
    document_id = uuid.UUID(message.body["document_id"])
    organization_id = uuid.UUID(message.body["organization_id"])
    with SessionLocal() as db:
        document = db.scalar(
            select(Document)
            .options(selectinload(Document.extraction))
            .where(Document.id == document_id, Document.organization_id == organization_id)
        )
        job = db.scalar(select(ProcessingJob).where(ProcessingJob.document_id == document_id))
        if not document or not job:
            logger.warning("discarding_unknown_document", extra={"document_id": str(document_id)})
            return
        if job.status == JobStatus.COMPLETED:
            return
        if job.attempts >= MAX_ATTEMPTS:
            document.status, job.status = DocumentStatus.FAILED, JobStatus.FAILED
            document.failure_reason = "Maximum processing attempts exceeded"
            db.commit()
            return
        job.attempts += 1
        job.status, document.status = JobStatus.PROCESSING, DocumentStatus.PROCESSING
        db.commit()
        try:
            content = get_storage().read(document.storage_key)
            result = FixtureExtractionProvider().extract(
                filename=document.original_filename,
                content=content,
                content_type=document.content_type,
            )
            extraction = document.extraction or DocumentExtraction(
                organization_id=organization_id, document_id=document.id, provider="manual_required"
            )
            if result.matched_fixture:
                for name in (
                    "vendor_name",
                    "invoice_number",
                    "invoice_date",
                    "due_date",
                    "currency",
                    "subtotal",
                    "tax",
                    "total",
                    "confidence",
                ):
                    setattr(extraction, name, getattr(result, name))
                extraction.provider = "demo_fixture"
                db.add(extraction)
                db.flush()
                for line in result.line_items:
                    db.add(
                        DocumentLineItem(
                            organization_id=organization_id, extraction_id=extraction.id, **line
                        )
                    )
            else:
                db.add(extraction)
            document.status, job.status = DocumentStatus.NEEDS_REVIEW, JobStatus.COMPLETED
            record_audit(
                db,
                organization_id=organization_id,
                document_id=document.id,
                event_type="PROCESSING_COMPLETED",
                details={"provider": extraction.provider, "fixture_mode": True},
            )
            db.commit()
        except Exception as exc:
            db.rollback()
            job = db.get(ProcessingJob, job.id)
            document = db.get(Document, document.id)
            job.error = str(exc)[:1000]
            if job.attempts >= MAX_ATTEMPTS:
                job.status, document.status = JobStatus.FAILED, DocumentStatus.FAILED
                document.failure_reason = "Processing failed after bounded retries"
            else:
                job.status, document.status = JobStatus.QUEUED, DocumentStatus.QUEUED
            db.commit()
            raise


def run() -> None:
    queue = get_queue()
    logger.info("worker_started", extra={"provider": get_settings().extraction_provider})
    while True:
        message = queue.receive()
        if not message:
            time.sleep(2)
            continue
        try:
            process_message(message)
            queue.delete(message)
        except Exception:
            logger.exception("document_processing_failed")
            time.sleep(2)


if __name__ == "__main__":
    run()
