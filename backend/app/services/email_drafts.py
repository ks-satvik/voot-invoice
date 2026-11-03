from app.models import CorrectionEmailDraft, Document, ValidationIssue
from app.providers.openai import AzureOpenAIProvider
from sqlalchemy import select
from sqlalchemy.orm import Session


def create_email_draft(
    db: Session,
    document: Document,
    user_id,
    issue_ids: list,
    provider: AzureOpenAIProvider,
) -> CorrectionEmailDraft:
    issues = db.scalars(
        select(ValidationIssue).where(
            ValidationIssue.organization_id == document.organization_id,
            ValidationIssue.document_id == document.id,
            ValidationIssue.id.in_(issue_ids),
        )
    ).all()
    if len(issues) != len(set(issue_ids)):
        raise ValueError("One or more selected issues are unavailable")
    extraction = document.extraction
    verified = {
        "invoice_number": extraction.invoice_number if extraction else None,
        "vendor_name": extraction.vendor_name if extraction else None,
        "invoice_date": extraction.invoice_date.isoformat()
        if extraction and extraction.invoice_date
        else None,
    }
    issue_payload = [{"id": str(issue.id), "message": issue.message} for issue in issues]
    output, _usage = provider.draft_email(verified, issue_payload)
    draft = CorrectionEmailDraft(
        organization_id=document.organization_id,
        document_id=document.id,
        requested_by_id=user_id,
        subject=output.subject,
        body=output.body,
        referenced_issue_ids=[str(item) for item in output.referenced_issue_ids],
        provider="azure_openai",
        model_version=provider.settings.azure_openai_deployment,
    )
    db.add(draft)
    return draft
