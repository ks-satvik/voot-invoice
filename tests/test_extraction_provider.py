from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from app.core.config import Settings
from app.providers.extraction import (
    AzureDocumentIntelligenceProvider,
    PermanentExtractionError,
)
from app.schemas.extraction import DocumentType


def field(value, confidence=0.9, content=None):
    return SimpleNamespace(
        value=value,
        confidence=confidence,
        content=content,
        bounding_regions=[SimpleNamespace(page_number=1, polygon=[0, 0, 1, 0, 1, 1, 0, 1])],
    )


class FakeResult:
    def __init__(self, fields, confidence=0.85, model_id="2024-11-30"):
        self.documents = [SimpleNamespace(fields=fields, confidence=confidence)]
        self.model_id = model_id

    def as_dict(self):
        return {"modelId": self.model_id, "documents": [{"docType": "mock"}]}


class FakePoller:
    def __init__(self, result):
        self.value = result

    def result(self, timeout=None):
        assert timeout == 90
        return self.value


class FakeClient:
    def __init__(self, results):
        self.results = iter(results)
        self.models = []

    def begin_analyze_document(self, model_id, body, content_type):
        self.models.append(model_id)
        assert body == b"document"
        assert content_type == "application/pdf"
        return FakePoller(next(self.results))


def test_normalizes_invoice_and_preserves_evidence():
    def money(amount):
        return SimpleNamespace(amount=Decimal(amount), currency_code="USD")

    item = field(
        {
            "Description": field("Cloud subscription"),
            "Quantity": field(Decimal("2")),
            "UnitPrice": field(money("50")),
            "Amount": field(money("100")),
        }
    )
    result = FakeResult(
        {
            "VendorName": field("Contoso", content="Contoso"),
            "InvoiceId": field("INV-42", content="INV-42"),
            "InvoiceDate": field(date(2026, 10, 1)),
            "SubTotal": field(money("100")),
            "TotalTax": field(money("8")),
            "InvoiceTotal": field(money("108")),
            "Items": field([item]),
        }
    )
    client = FakeClient([result])
    extracted = AzureDocumentIntelligenceProvider(Settings(), client).extract(
        filename="invoice.pdf", content=b"document", content_type="application/pdf"
    )
    assert extracted.document_type == DocumentType.INVOICE
    assert extracted.currency == "USD"
    assert extracted.total_amount == Decimal("108")
    assert extracted.line_items[0].total_price == Decimal("100")
    assert extracted.evidence["invoice_number"].page_numbers == [1]
    assert client.models == ["prebuilt-invoice"]


def test_falls_back_to_receipt_model_when_invoice_identity_is_missing():
    invoice = FakeResult({"InvoiceTotal": field(SimpleNamespace(amount=10, currency_code="USD"))})
    receipt = FakeResult(
        {
            "MerchantName": field("Corner Shop"),
            "TransactionDate": field(date(2026, 10, 2)),
            "Total": field(SimpleNamespace(amount=Decimal("10"), currency_code="USD")),
        }
    )
    client = FakeClient([invoice, receipt])
    extracted = AzureDocumentIntelligenceProvider(Settings(), client).extract(
        filename="scan.png", content=b"document", content_type="application/pdf"
    )
    assert extracted.document_type == DocumentType.RECEIPT
    assert extracted.vendor_name == "Corner Shop"
    assert client.models == ["prebuilt-invoice", "prebuilt-receipt"]


def test_azure_provider_requires_configuration():
    with pytest.raises(PermanentExtractionError, match="credentials"):
        AzureDocumentIntelligenceProvider(Settings())
