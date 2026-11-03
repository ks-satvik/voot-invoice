from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ExtractionUpdate(BaseModel):
    document_type: str | None = Field(default=None, max_length=40)
    vendor_name: str | None = Field(default=None, max_length=255)
    invoice_number: str | None = Field(default=None, max_length=120)
    invoice_date: date | None = None
    due_date: date | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    subtotal: Decimal | None = Field(default=None, ge=0)
    tax: Decimal | None = Field(default=None, ge=0)
    total: Decimal | None = Field(default=None, ge=0)


class ExtractionResponse(ExtractionUpdate):
    provider: str
    confidence: Decimal | None = None
    document_type: str | None = None
    vendor_address: str | None = None
    vendor_tax_identifier: str | None = None
    customer_name: str | None = None
    customer_address: str | None = None
    purchase_order_number: str | None = None
    discounts: Decimal | None = None
    shipping: Decimal | None = None
    amount_due: Decimal | None = None
    payment_terms: str | None = None
    provider_model_id: str | None = None
    provider_model_version: str | None = None
    classification_confidence: Decimal | None = None
    field_confidences: dict = Field(default_factory=dict)
    evidence: dict = Field(default_factory=dict)
    review_priority: int = 0
    review_reasons: list[str] = Field(default_factory=list)
    human_corrected_fields: list[str] = Field(default_factory=list)
    line_items: list[dict] = Field(default_factory=list)


class DocumentResponse(BaseModel):
    id: str
    original_filename: str
    content_type: str
    byte_size: int
    status: str
    created_at: datetime
    updated_at: datetime
    failure_reason: str | None = None
    extraction: ExtractionResponse | None = None
    vendor_id: str | None = None
    exception_count: int = 0
    duplicate_count: int = 0


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    page: int
    page_size: int


class ReviewRequest(BaseModel):
    decision: Literal["APPROVED", "REJECTED"]
    reason: str | None = Field(default=None, max_length=2000)


class CommentRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class EmailDraftRequest(BaseModel):
    issue_ids: list[UUID] = Field(min_length=1, max_length=20)


class DashboardResponse(BaseModel):
    total: int
    needs_review: int
    approved: int
    failed: int
    rejected: int = 0
    validation_issues: int = 0
    duplicate_warnings: int = 0
    totals_by_currency: dict[str, Decimal] = Field(default_factory=dict)
    review_workload: list[dict] = Field(default_factory=list)
    trends: list[dict] = Field(default_factory=list)
    recent_activity: list[dict] = Field(default_factory=list)
    recent_decisions: list[dict] = Field(default_factory=list)
