from app.schemas.extraction import NormalizedExtraction, ValidationFinding


def calculate_review_priority(
    extraction: NormalizedExtraction,
    findings: list[ValidationFinding],
    duplicate_count: int,
) -> tuple[int, list[str]]:
    score = 0
    reasons: list[str] = []
    errors = sum(finding.severity == "ERROR" for finding in findings)
    warnings = sum(finding.severity == "WARNING" for finding in findings)
    if errors:
        score += min(50, errors * 15)
        reasons.append(f"{errors} validation error(s) require review.")
    if warnings:
        score += min(20, warnings * 5)
        reasons.append(f"{warnings} validation warning(s) were detected.")
    if duplicate_count:
        score += 30
        reasons.append("A possible duplicate document was detected.")
    if extraction.document_type.value == "unknown":
        score += 20
        reasons.append("Document classification is uncertain.")
    critical = ("vendor_name", "currency", "total_amount")
    missing = [field for field in critical if getattr(extraction, field) is None]
    if missing:
        score += min(30, len(missing) * 10)
        reasons.append("Critical extracted fields are missing: " + ", ".join(missing) + ".")
    return min(100, score), reasons
