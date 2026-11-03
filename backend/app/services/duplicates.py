import re
import uuid
from dataclasses import dataclass
from decimal import Decimal

from app.models import Document, DocumentExtraction, DuplicateMatch
from app.schemas.extraction import NormalizedExtraction
from sqlalchemy import or_, select
from sqlalchemy.orm import Session


def normalize_identity(value: str | None) -> str | None:
    if not value:
        return None
    return re.sub(r"[^a-z0-9]", "", value.casefold()) or None


@dataclass(frozen=True)
class DuplicateCandidate:
    matched_document_id: uuid.UUID
    match_type: str
    reason: str
    score: Decimal


def find_exact_duplicates(db: Session, document: Document) -> list[DuplicateCandidate]:
    matches = db.scalars(
        select(Document).where(
            Document.organization_id == document.organization_id,
            Document.sha256 == document.sha256,
            Document.id != document.id,
        )
    ).all()
    return [
        DuplicateCandidate(
            match.id,
            "EXACT_FILE",
            "SHA-256 file content matches an existing document.",
            Decimal("1"),
        )
        for match in matches
    ]


def find_business_duplicates(
    db: Session, document: Document, extraction: NormalizedExtraction
) -> list[DuplicateCandidate]:
    invoice_number = normalize_identity(extraction.invoice_number)
    vendor = normalize_identity(extraction.vendor_name)
    if not invoice_number or not vendor:
        return []
    candidates = db.execute(
        select(Document, DocumentExtraction)
        .join(DocumentExtraction, DocumentExtraction.document_id == Document.id)
        .where(
            Document.organization_id == document.organization_id,
            Document.id != document.id,
            DocumentExtraction.invoice_number.is_not(None),
            DocumentExtraction.vendor_name.is_not(None),
            or_(DocumentExtraction.currency == extraction.currency, extraction.currency is None),
        )
    ).all()
    matches = []
    for candidate, candidate_extraction in candidates:
        if normalize_identity(candidate_extraction.invoice_number) != invoice_number:
            continue
        if normalize_identity(candidate_extraction.vendor_name) != vendor:
            continue
        reasons = ["normalized vendor and invoice number match"]
        score = Decimal("0.8")
        if (
            extraction.total_amount is not None
            and candidate_extraction.total == extraction.total_amount
        ):
            reasons.append("currency total matches")
            score += Decimal("0.1")
        if extraction.invoice_date and candidate_extraction.invoice_date == extraction.invoice_date:
            reasons.append("invoice date matches")
            score += Decimal("0.1")
        matches.append(
            DuplicateCandidate(
                candidate.id, "BUSINESS_KEY", "; ".join(reasons).capitalize() + ".", score
            )
        )
    return matches


def persist_duplicate_matches(
    db: Session, document: Document, candidates: list[DuplicateCandidate]
) -> None:
    for candidate in candidates:
        exists = db.scalar(
            select(DuplicateMatch.id).where(
                DuplicateMatch.document_id == document.id,
                DuplicateMatch.matched_document_id == candidate.matched_document_id,
                DuplicateMatch.match_type == candidate.match_type,
            )
        )
        if not exists:
            db.add(
                DuplicateMatch(
                    organization_id=document.organization_id,
                    document_id=document.id,
                    matched_document_id=candidate.matched_document_id,
                    match_type=candidate.match_type,
                    reason=candidate.reason,
                    score=candidate.score,
                )
            )
