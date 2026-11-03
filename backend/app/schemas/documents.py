from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class ExtractionUpdate(BaseModel):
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


class DashboardResponse(BaseModel):
    total: int
    needs_review: int
    approved: int
    failed: int
