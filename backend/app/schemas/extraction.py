import enum
from datetime import UTC, date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentType(enum.StrEnum):
    INVOICE = "invoice"
    RECEIPT = "receipt"
    UNKNOWN = "unknown"


class BoundingRegion(BaseModel):
    page_number: int = Field(ge=1)
    polygon: list[float] = Field(default_factory=list)


class FieldEvidence(BaseModel):
    content: str | None = None
    page_numbers: list[int] = Field(default_factory=list)
    bounding_regions: list[BoundingRegion] = Field(default_factory=list)


class NormalizedLineItem(BaseModel):
    description: str | None = None
    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    tax: Decimal | None = None
    total_price: Decimal | None = None
    confidence: Decimal | None = Field(default=None, ge=0, le=1)
    evidence: dict[str, FieldEvidence] = Field(default_factory=dict)


class NormalizedExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    matched_fixture: bool = False
    document_type: DocumentType = DocumentType.UNKNOWN
    vendor_name: str | None = None
    vendor_address: str | None = None
    vendor_tax_identifier: str | None = None
    customer_name: str | None = None
    customer_address: str | None = None
    invoice_number: str | None = None
    purchase_order_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    total_tax: Decimal | None = None
    discounts: Decimal | None = None
    shipping: Decimal | None = None
    total_amount: Decimal | None = None
    amount_due: Decimal | None = None
    payment_terms: str | None = None
    line_items: list[NormalizedLineItem] = Field(default_factory=list)
    provider: str
    provider_model_id: str | None = None
    provider_model_version: str | None = None
    classification_confidence: Decimal | None = Field(default=None, ge=0, le=1)
    field_confidences: dict[str, Decimal] = Field(default_factory=dict)
    evidence: dict[str, FieldEvidence] = Field(default_factory=dict)
    raw_output: dict = Field(default_factory=dict)
    extracted_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return value.upper() if value else None


class ValidationFinding(BaseModel):
    rule_code: str
    severity: str
    field_name: str | None = None
    message: str
    expected_value: str | None = None
    actual_value: str | None = None
    evidence: list[str] = Field(default_factory=list)
    requires_review: bool = True
