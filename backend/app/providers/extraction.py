from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass
class ExtractionResult:
    matched_fixture: bool
    vendor_name: str | None = None
    invoice_number: str | None = None
    invoice_date: date | None = None
    due_date: date | None = None
    currency: str | None = None
    subtotal: Decimal | None = None
    tax: Decimal | None = None
    total: Decimal | None = None
    confidence: Decimal | None = None
    line_items: list[dict] = field(default_factory=list)


class ExtractionProvider(ABC):
    @abstractmethod
    def extract(self, *, filename: str, content: bytes, content_type: str) -> ExtractionResult: ...


class FixtureExtractionProvider(ExtractionProvider):
    """DEMO ONLY: deterministic values for bundled sample filenames, never an AI prediction."""

    FIXTURES = {
        "voot-demo-invoice.pdf": ExtractionResult(
            matched_fixture=True,
            vendor_name="Northstar Office Supply",
            invoice_number="NOS-2026-1042",
            invoice_date=date(2026, 10, 15),
            due_date=date(2026, 11, 14),
            currency="USD",
            subtotal=Decimal("1200.00"),
            tax=Decimal("96.00"),
            total=Decimal("1296.00"),
            confidence=Decimal("1.0000"),
            line_items=[
                {
                    "description": "Ergonomic desk chairs",
                    "quantity": Decimal("4"),
                    "unit_price": Decimal("300.00"),
                    "amount": Decimal("1200.00"),
                }
            ],
        )
    }

    def extract(self, *, filename: str, content: bytes, content_type: str) -> ExtractionResult:
        return self.FIXTURES.get(filename.lower(), ExtractionResult(matched_fixture=False))


class AzureDocumentIntelligenceProvider(ExtractionProvider):
    """Azure integration contract for stage two; deliberately unavailable without configuration."""

    def extract(self, *, filename: str, content: bytes, content_type: str) -> ExtractionResult:
        raise RuntimeError("Azure Document Intelligence is not configured in stage one")
