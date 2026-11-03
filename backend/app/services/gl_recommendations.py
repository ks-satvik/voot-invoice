import re
from dataclasses import dataclass
from decimal import Decimal

from app.models import Document, DocumentExtraction, GLAccount, GLSuggestion
from app.providers.openai import AzureOpenAIProvider, LLMProviderError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class RankedAccount:
    account: GLAccount
    score: Decimal
    reason: str
    supporting_fields: list[str]
    provider: str = "rules"


def _tokens(value: str | None) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (value or "").casefold()))


def baseline_rank(extraction: DocumentExtraction, accounts: list[GLAccount]) -> list[RankedAccount]:
    vendor_tokens = _tokens(extraction.vendor_name)
    evidence_tokens = vendor_tokens | _tokens(extraction.payment_terms)
    ranked = []
    for account in accounts:
        account_tokens = _tokens(account.name) | _tokens(account.description)
        account_tokens |= {token.casefold() for token in account.keywords}
        overlap = evidence_tokens & account_tokens
        score = Decimal(len(overlap)) / Decimal(max(1, len(account_tokens)))
        if overlap:
            ranked.append(
                RankedAccount(
                    account=account,
                    score=score,
                    reason="Deterministic keyword overlap: " + ", ".join(sorted(overlap)) + ".",
                    supporting_fields=["vendor_name"],
                )
            )
    return sorted(ranked, key=lambda item: (-item.score, item.account.code))[:10]


def recommend_gl_accounts(
    db: Session,
    document: Document,
    *,
    llm: AzureOpenAIProvider | None = None,
) -> list[RankedAccount]:
    extraction = document.extraction
    if not extraction:
        return []
    accounts = list(
        db.scalars(
            select(GLAccount)
            .where(
                GLAccount.organization_id == document.organization_id,
                GLAccount.is_active.is_(True),
            )
            .order_by(GLAccount.code)
        ).all()
    )
    baseline = baseline_rank(extraction, accounts)
    final = baseline[:3]
    usage: dict = {}
    if llm and baseline:
        candidates = [
            {
                "account_id": str(item.account.id),
                "code": item.account.code,
                "name": item.account.name,
                "description": item.account.description,
            }
            for item in baseline
        ]
        evidence = {
            "vendor_name": extraction.vendor_name,
            "document_type": extraction.document_type,
            "currency": extraction.currency,
            "total_amount": str(extraction.total) if extraction.total is not None else None,
        }
        try:
            response, usage = llm.recommend_gl(candidates, evidence)
            by_id = {str(account.id): account for account in accounts}
            final = [
                RankedAccount(
                    account=by_id[str(selection.account_id)],
                    score=Decimal("0"),
                    reason=selection.reason,
                    supporting_fields=selection.supporting_document_fields,
                    provider="azure_openai",
                )
                for selection in response.selections
            ]
        except LLMProviderError:
            final = baseline[:3]
    db.execute(delete(GLSuggestion).where(GLSuggestion.document_id == document.id))
    for rank, item in enumerate(final, 1):
        db.add(
            GLSuggestion(
                organization_id=document.organization_id,
                document_id=document.id,
                gl_account_id=item.account.id,
                confidence=item.score,
                explanation=item.reason,
                recommendation_rank=rank,
                provider=item.provider,
                supporting_document_fields=item.supporting_fields,
                model_version=(
                    llm.settings.azure_openai_deployment
                    if llm and item.provider == "azure_openai"
                    else None
                ),
                token_usage=usage if item.provider == "azure_openai" else {},
            )
        )
    return final
