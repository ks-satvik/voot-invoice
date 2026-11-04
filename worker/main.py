import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.metrics import metrics
from app.db.session import SessionLocal
from app.models import (
    Document,
    DocumentExtraction,
    DocumentLineItem,
    DocumentStatus,
    DuplicateMatch,
    JobStatus,
    ProcessingJob,
    ValidationIssue,
)
from app.providers.extraction import (
    ExtractionProvider,
    PermanentExtractionError,
    get_extraction_provider,
)
from app.services.audit import record_audit
from app.services.duplicates import (
    find_business_duplicates,
    find_exact_duplicates,
    persist_duplicate_matches,
)
from app.services.financial_validation import FinancialValidator, ValidationPolicy
from app.services.gl_recommendations import recommend_gl_accounts
from app.services.queue import QueueMessage, get_queue
from app.services.review_risk import calculate_review_priority
from app.services.storage import get_storage
from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

configure_logging()
logger = logging.getLogger("voot.worker")
MAX_ATTEMPTS = 3


class RetryDeferredError(Exception):
    def __init__(self, delay_seconds: int):
        self.delay_seconds = delay_seconds
        super().__init__(f"Retry deferred for {delay_seconds} seconds")


def process_message(
    message: QueueMessage,
    provider: ExtractionProvider | None = None,
    queue=None,
) -> None:
    started = time.perf_counter()
    document_id = uuid.UUID(message.body["document_id"])
    organization_id = uuid.UUID(message.body["organization_id"])
    active_queue = queue or get_queue()
    with SessionLocal() as db:
        job = db.scalar(
            select(ProcessingJob)
            .where(
                ProcessingJob.document_id == document_id,
                ProcessingJob.organization_id == organization_id,
            )
            .with_for_update(skip_locked=True)
        )
        document = db.scalar(
            select(Document)
            .options(selectinload(Document.extraction))
            .where(Document.id == document_id, Document.organization_id == organization_id)
        )
        if not document or not job:
            logger.warning(
                "discarding_unknown_document",
                extra={
                    "document_id": str(document_id),
                    "organization_id": str(organization_id),
                    "stage": "load",
                },
            )
            return
        if job.status == JobStatus.COMPLETED:
            metrics.observe_job("deduplication", "already_completed")
            return
        now = datetime.now(UTC)
        started_at = job.started_at
        if started_at and started_at.tzinfo is None:
            started_at = started_at.replace(tzinfo=UTC)
        active_lease_seconds = get_settings().queue_visibility_seconds * 2
        if (
            job.status == JobStatus.PROCESSING
            and started_at
            and started_at > now - timedelta(seconds=active_lease_seconds)
        ):
            raise RetryDeferredError(get_settings().queue_visibility_seconds)
        next_attempt = job.next_attempt_at
        if next_attempt and next_attempt.tzinfo is None:
            next_attempt = next_attempt.replace(tzinfo=UTC)
        if next_attempt and next_attempt > now:
            raise RetryDeferredError(max(1, int((next_attempt - now).total_seconds())))
        if job.attempts >= MAX_ATTEMPTS:
            document.status, job.status = DocumentStatus.FAILED, JobStatus.FAILED
            document.failure_reason = "Maximum processing attempts exceeded"
            job.completed_at = now
            db.commit()
            metrics.observe_job("processing", "max_attempts_exceeded")
            return
        job.attempts += 1
        job.status, document.status = JobStatus.PROCESSING, DocumentStatus.PROCESSING
        job.started_at = now
        job.completed_at = None
        job.next_attempt_at = None
        db.commit()
        try:
            active_queue.renew(message, get_settings().queue_visibility_seconds)
            content = get_storage().read(document.storage_key)
            extraction_provider = provider or get_extraction_provider()
            result = extraction_provider.extract(
                filename=document.original_filename,
                content=content,
                content_type=document.content_type,
            )
            active_queue.renew(message, get_settings().queue_visibility_seconds)
            extraction = document.extraction or DocumentExtraction(
                organization_id=organization_id, document_id=document.id, provider="manual_required"
            )
            scalar_mapping = {
                "document_type": result.document_type.value,
                "vendor_name": result.vendor_name,
                "vendor_address": result.vendor_address,
                "vendor_tax_identifier": result.vendor_tax_identifier,
                "customer_name": result.customer_name,
                "customer_address": result.customer_address,
                "invoice_number": result.invoice_number,
                "purchase_order_number": result.purchase_order_number,
                "invoice_date": result.invoice_date,
                "due_date": result.due_date,
                "currency": result.currency,
                "subtotal": result.subtotal,
                "tax": result.total_tax,
                "discounts": result.discounts,
                "shipping": result.shipping,
                "total": result.total_amount,
                "amount_due": result.amount_due,
                "payment_terms": result.payment_terms,
                "classification_confidence": result.classification_confidence,
                "provider": result.provider,
                "provider_model_id": result.provider_model_id,
                "provider_model_version": result.provider_model_version,
                "field_confidences": {
                    key: str(value) for key, value in result.field_confidences.items()
                },
                "evidence": {
                    key: value.model_dump(mode="json") for key, value in result.evidence.items()
                },
                "raw_output": result.raw_output,
                "extracted_at": result.extracted_at,
            }
            for name, value in scalar_mapping.items():
                setattr(extraction, name, value)
            document.extraction = extraction
            db.add(extraction)
            db.flush()
            db.execute(
                delete(DocumentLineItem).where(DocumentLineItem.extraction_id == extraction.id)
            )
            for line in result.line_items:
                db.add(
                    DocumentLineItem(
                        organization_id=organization_id,
                        extraction_id=extraction.id,
                        description=line.description or "Description not detected",
                        quantity=line.quantity,
                        unit_price=line.unit_price,
                        tax=line.tax,
                        amount=line.total_price or 0,
                        evidence={
                            key: value.model_dump(mode="json")
                            for key, value in line.evidence.items()
                        },
                    )
                )
            settings = get_settings()
            findings = FinancialValidator(
                ValidationPolicy(amount_tolerance=Decimal(settings.validation_amount_tolerance))
            ).validate(result)
            db.execute(delete(ValidationIssue).where(ValidationIssue.document_id == document.id))
            for finding in findings:
                db.add(
                    ValidationIssue(
                        organization_id=organization_id,
                        document_id=document.id,
                        code=finding.rule_code,
                        severity=finding.severity,
                        field_name=finding.field_name,
                        message=finding.message,
                        expected_value=finding.expected_value,
                        actual_value=finding.actual_value,
                        evidence=finding.evidence,
                        requires_review=finding.requires_review,
                    )
                )
            db.execute(delete(DuplicateMatch).where(DuplicateMatch.document_id == document.id))
            duplicates = find_exact_duplicates(db, document) + find_business_duplicates(
                db, document, result
            )
            persist_duplicate_matches(db, document, duplicates)
            extraction.review_priority, extraction.review_reasons = calculate_review_priority(
                result, findings, len(duplicates)
            )
            # Rules-only GL ranking is cheap and deterministic. Azure OpenAI remains an explicit,
            # review-time enhancement so its availability cannot block basic document processing.
            recommendations = recommend_gl_accounts(db, document)
            document.status, job.status = DocumentStatus.NEEDS_REVIEW, JobStatus.COMPLETED
            job.completed_at = datetime.now(UTC)
            job.error = None
            job.next_attempt_at = None
            record_audit(
                db,
                organization_id=organization_id,
                document_id=document.id,
                event_type="PROCESSING_COMPLETED",
                details={
                    "provider": extraction.provider,
                    "model_id": extraction.provider_model_id,
                    "fixture_mode": extraction.provider == "demo_fixture",
                    "validation_issue_count": len(findings),
                    "duplicate_match_count": len(duplicates),
                    "gl_suggestion_count": len(recommendations),
                },
            )
            db.commit()
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            metrics.observe_job("processing", "completed")
            logger.info(
                "document_processing_completed",
                extra={
                    "organization_id": str(organization_id),
                    "document_id": str(document.id),
                    "job_id": str(job.id),
                    "stage": "complete",
                    "provider": extraction.provider,
                    "attempt": job.attempts,
                    "duration_ms": duration_ms,
                },
            )
        except PermanentExtractionError as exc:
            db.rollback()
            job = db.get(ProcessingJob, job.id)
            document = db.get(Document, document.id)
            job.error = str(exc)
            job.status, document.status = JobStatus.FAILED, DocumentStatus.FAILED
            job.completed_at = datetime.now(UTC)
            job.next_attempt_at = None
            document.failure_reason = str(exc)
            db.commit()
            metrics.observe_job("extraction", "permanent_failure")
            logger.warning(
                "document_processing_permanent_failure",
                extra={
                    "organization_id": str(organization_id),
                    "document_id": str(document.id),
                    "job_id": str(job.id),
                    "stage": "extraction",
                    "error_category": type(exc).__name__,
                    "attempt": job.attempts,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
        except Exception as exc:
            db.rollback()
            job = db.get(ProcessingJob, job.id)
            document = db.get(Document, document.id)
            job.error = str(exc)[:1000]
            if job.attempts >= MAX_ATTEMPTS:
                job.status, document.status = JobStatus.FAILED, DocumentStatus.FAILED
                job.completed_at = datetime.now(UTC)
                job.next_attempt_at = None
                document.failure_reason = "Processing failed after bounded retries"
                metrics.observe_job("processing", "failed")
            else:
                job.status, document.status = JobStatus.QUEUED, DocumentStatus.QUEUED
                delay = min(
                    get_settings().queue_max_backoff_seconds,
                    5 * (2 ** max(job.attempts - 1, 0)),
                )
                job.next_attempt_at = datetime.now(UTC) + timedelta(seconds=delay)
                metrics.observe_job("processing", "retry_scheduled")
            db.commit()
            logger.warning(
                "document_processing_retryable_failure",
                extra={
                    "organization_id": str(organization_id),
                    "document_id": str(document.id),
                    "job_id": str(job.id),
                    "stage": "processing",
                    "error_category": type(exc).__name__,
                    "attempt": job.attempts,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            raise


def run() -> None:
    queue = get_queue()
    provider = get_extraction_provider()
    logger.info("worker_started", extra={"provider": get_settings().extraction_provider})
    while True:
        message = queue.receive()
        if not message:
            time.sleep(2)
            continue
        try:
            process_message(message, provider, queue)
            queue.delete(message)
        except RetryDeferredError as exc:
            queue.release(message, exc.delay_seconds)
        except Exception:
            delay = min(
                get_settings().queue_max_backoff_seconds,
                5 * (2 ** max(message.delivery_count - 1, 0)),
            )
            try:
                queue.release(message, delay)
            except Exception:
                logger.exception(
                    "queue_message_release_failed",
                    extra={"error_category": "QueueReleaseError", "stage": "queue_release"},
                )
            logger.exception(
                "document_processing_failed",
                extra={
                    "document_id": message.body.get("document_id"),
                    "organization_id": message.body.get("organization_id"),
                    "stage": "processing",
                },
            )
            time.sleep(1)


if __name__ == "__main__":
    run()
