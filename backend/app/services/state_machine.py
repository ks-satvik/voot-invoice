from app.models import DocumentStatus

ALLOWED_TRANSITIONS: dict[DocumentStatus, set[DocumentStatus]] = {
    DocumentStatus.UPLOADED: {DocumentStatus.QUEUED, DocumentStatus.NEEDS_REVIEW},
    DocumentStatus.QUEUED: {DocumentStatus.PROCESSING, DocumentStatus.FAILED},
    DocumentStatus.PROCESSING: {DocumentStatus.NEEDS_REVIEW, DocumentStatus.FAILED},
    DocumentStatus.NEEDS_REVIEW: {DocumentStatus.APPROVED, DocumentStatus.REJECTED},
    DocumentStatus.REJECTED: {DocumentStatus.NEEDS_REVIEW},
    DocumentStatus.APPROVED: set(),
    DocumentStatus.FAILED: {DocumentStatus.QUEUED, DocumentStatus.NEEDS_REVIEW},
}


def transition(current: DocumentStatus, target: DocumentStatus) -> DocumentStatus:
    if target not in ALLOWED_TRANSITIONS[current]:
        raise ValueError(f"Invalid document transition: {current.value} -> {target.value}")
    return target
