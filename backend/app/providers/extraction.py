from abc import ABC, abstractmethod
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import (
    ClientAuthenticationError,
    HttpResponseError,
    ServiceRequestError,
    ServiceResponseError,
)

from app.core.config import Settings, get_settings
from app.schemas.extraction import (
    BoundingRegion,
    DocumentType,
    FieldEvidence,
    NormalizedExtraction,
    NormalizedLineItem,
)


class ExtractionProviderError(RuntimeError):
    pass


class TransientExtractionError(ExtractionProviderError):
    pass


class PermanentExtractionError(ExtractionProviderError):
    pass


class ExtractionProvider(ABC):
    @abstractmethod
    def extract(
        self, *, filename: str, content: bytes, content_type: str
    ) -> NormalizedExtraction: ...


class FixtureExtractionProvider(ExtractionProvider):
    """DEMO ONLY: deterministic values for bundled samples, never an AI prediction."""

    def extract(self, *, filename: str, content: bytes, content_type: str) -> NormalizedExtraction:
        if filename.lower() != "voot-demo-invoice.pdf":
            return NormalizedExtraction(provider="manual_required")
        return NormalizedExtraction(
            matched_fixture=True,
            document_type=DocumentType.INVOICE,
            vendor_name="Northstar Office Supply",
            invoice_number="NOS-2026-1042",
            invoice_date=date(2026, 10, 15),
            due_date=date(2026, 11, 14),
            currency="USD",
            subtotal=Decimal("1200.00"),
            total_tax=Decimal("96.00"),
            total_amount=Decimal("1296.00"),
            amount_due=Decimal("1296.00"),
            provider="demo_fixture",
            provider_model_id="voot-demo-invoice-v1",
            classification_confidence=Decimal("1.0"),
            line_items=[
                NormalizedLineItem(
                    description="Ergonomic desk chairs",
                    quantity=Decimal("4"),
                    unit_price=Decimal("300.00"),
                    total_price=Decimal("1200.00"),
                    confidence=Decimal("1.0"),
                )
            ],
        )


def _value(field: Any) -> Any:
    if field is None:
        return None
    value = getattr(field, "value", None)
    if value is not None:
        return value
    names = ("string", "date", "number", "integer", "currency", "address", "array", "object")
    if isinstance(field, dict):
        return next(
            (
                field[f"value{name.title()}"]
                for name in names
                if field.get(f"value{name.title()}") is not None
            ),
            None,
        )
    return next(
        (
            getattr(field, f"value_{name}", None)
            for name in names
            if getattr(field, f"value_{name}", None) is not None
        ),
        None,
    )


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        return (
            value.get("formattedValue")
            or ", ".join(str(item) for item in value.values() if item)
            or None
        )
    return str(getattr(value, "formatted_value", None) or value)


def _decimal(value: Any) -> Decimal | None:
    if value is None:
        return None
    amount = value.get("amount") if isinstance(value, dict) else getattr(value, "amount", value)
    try:
        return Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _currency(value: Any) -> str | None:
    code = (
        value.get("currencyCode")
        if isinstance(value, dict)
        else getattr(value, "currency_code", None)
    )
    return str(code).upper() if code else None


def _confidence(field: Any) -> Decimal | None:
    value = (
        field.get("confidence") if isinstance(field, dict) else getattr(field, "confidence", None)
    )
    return Decimal(str(value)) if value is not None else None


def _evidence(field: Any) -> FieldEvidence:
    content = field.get("content") if isinstance(field, dict) else getattr(field, "content", None)
    regions = (
        field.get("boundingRegions", [])
        if isinstance(field, dict)
        else getattr(field, "bounding_regions", []) or []
    )
    normalized = []
    for region in regions:
        page = (
            region.get("pageNumber")
            if isinstance(region, dict)
            else getattr(region, "page_number", None)
        )
        polygon = (
            region.get("polygon", [])
            if isinstance(region, dict)
            else getattr(region, "polygon", []) or []
        )
        if page:
            normalized.append(BoundingRegion(page_number=page, polygon=list(polygon)))
    return FieldEvidence(
        content=content,
        page_numbers=sorted({r.page_number for r in normalized}),
        bounding_regions=normalized,
    )


INVOICE_FIELDS = {
    "vendor_name": "VendorName",
    "vendor_address": "VendorAddress",
    "vendor_tax_identifier": "VendorTaxId",
    "customer_name": "CustomerName",
    "customer_address": "CustomerAddress",
    "invoice_number": "InvoiceId",
    "purchase_order_number": "PurchaseOrder",
    "invoice_date": "InvoiceDate",
    "due_date": "DueDate",
    "subtotal": "SubTotal",
    "total_tax": "TotalTax",
    "discounts": "InvoiceTotalDiscount",
    "total_amount": "InvoiceTotal",
    "amount_due": "AmountDue",
    "payment_terms": "PaymentTerm",
}
RECEIPT_FIELDS = {
    "vendor_name": "MerchantName",
    "vendor_address": "MerchantAddress",
    "invoice_date": "TransactionDate",
    "total_tax": "TotalTax",
    "total_amount": "Total",
}
MONEY_FIELDS = {"subtotal", "total_tax", "discounts", "shipping", "total_amount", "amount_due"}


class AzureDocumentIntelligenceProvider(ExtractionProvider):
    def __init__(self, settings: Settings | None = None, client: Any | None = None):
        self.settings = settings or get_settings()
        if client is not None:
            self.client = client
        elif (
            self.settings.azure_document_intelligence_endpoint
            and self.settings.azure_document_intelligence_key
        ):
            self.client = DocumentIntelligenceClient(
                endpoint=self.settings.azure_document_intelligence_endpoint,
                credential=AzureKeyCredential(self.settings.azure_document_intelligence_key),
                retry_total=2,
                retry_backoff_factor=0.8,
            )
        else:
            raise PermanentExtractionError(
                "Azure Document Intelligence credentials are not configured"
            )

    def _analyze(self, model_id: str, content: bytes, content_type: str) -> Any:
        try:
            poller = self.client.begin_analyze_document(
                model_id=model_id, body=content, content_type=content_type
            )
            return poller.result(timeout=self.settings.azure_document_intelligence_timeout_seconds)
        except ClientAuthenticationError as exc:
            raise PermanentExtractionError(
                "Azure Document Intelligence authentication failed"
            ) from exc
        except HttpResponseError as exc:
            status = getattr(exc, "status_code", None)
            if status == 429 or (status is not None and status >= 500):
                raise TransientExtractionError(
                    "Azure Document Intelligence is temporarily unavailable"
                ) from exc
            raise PermanentExtractionError(
                "Azure Document Intelligence rejected the document"
            ) from exc
        except (ServiceRequestError, ServiceResponseError, TimeoutError) as exc:
            raise TransientExtractionError(
                "Azure Document Intelligence request did not complete"
            ) from exc

    def extract(self, *, filename: str, content: bytes, content_type: str) -> NormalizedExtraction:
        invoice = self._analyze("prebuilt-invoice", content, content_type)
        documents = getattr(invoice, "documents", None) or []
        fields = getattr(documents[0], "fields", None) or {} if documents else {}
        if _value(fields.get("InvoiceId")) or _value(fields.get("PurchaseOrder")):
            return self._normalize(invoice, DocumentType.INVOICE, "prebuilt-invoice")
        receipt = self._normalize(
            self._analyze("prebuilt-receipt", content, content_type),
            DocumentType.RECEIPT,
            "prebuilt-receipt",
        )
        if not receipt.vendor_name and receipt.total_amount is None:
            receipt.document_type = DocumentType.UNKNOWN
        return receipt

    def _normalize(
        self, result: Any, document_type: DocumentType, model_id: str
    ) -> NormalizedExtraction:
        documents = getattr(result, "documents", None) or []
        raw = result.as_dict() if hasattr(result, "as_dict") else {}
        if not documents:
            return NormalizedExtraction(
                document_type=DocumentType.UNKNOWN,
                provider="azure_document_intelligence",
                provider_model_id=model_id,
                raw_output=raw,
            )
        document = documents[0]
        fields = getattr(document, "fields", None) or {}
        mapping = INVOICE_FIELDS if document_type == DocumentType.INVOICE else RECEIPT_FIELDS
        values: dict[str, Any] = {}
        confidences: dict[str, Decimal] = {}
        evidence: dict[str, FieldEvidence] = {}
        for target, source in mapping.items():
            field = fields.get(source)
            raw_value = _value(field)
            values[target] = (
                _decimal(raw_value)
                if target in MONEY_FIELDS
                else raw_value
                if target in {"invoice_date", "due_date"}
                else _text(raw_value)
            )
            if (confidence := _confidence(field)) is not None:
                confidences[target] = confidence
            if field is not None:
                evidence[target] = _evidence(field)
        currency_fields = ("InvoiceTotal", "Total", "AmountDue", "SubTotal")
        values["currency"] = next(
            (code for name in currency_fields if (code := _currency(_value(fields.get(name))))),
            None,
        )
        items = _value(fields.get("Items")) or []
        doc_confidence = getattr(document, "confidence", None)
        return NormalizedExtraction(
            **values,
            document_type=document_type,
            line_items=[self._line_item(item) for item in items],
            provider="azure_document_intelligence",
            provider_model_id=model_id,
            provider_model_version=getattr(result, "model_id", None),
            classification_confidence=Decimal(str(doc_confidence))
            if doc_confidence is not None
            else None,
            field_confidences=confidences,
            evidence=evidence,
            raw_output=raw,
        )

    @staticmethod
    def _line_item(item: Any) -> NormalizedLineItem:
        values = _value(item) or {}
        if not isinstance(values, dict):
            values = dict(getattr(values, "items", lambda: [])())
        mapping = {
            "description": ("Description", _text),
            "quantity": ("Quantity", _decimal),
            "unit_price": ("UnitPrice", _decimal),
            "tax": ("Tax", _decimal),
            "total_price": ("Amount", _decimal),
        }
        output: dict[str, Any] = {}
        evidence: dict[str, FieldEvidence] = {}
        confidences: list[Decimal] = []
        for target, (source, converter) in mapping.items():
            field = values.get(source)
            output[target] = converter(_value(field))
            if (confidence := _confidence(field)) is not None:
                confidences.append(confidence)
            if field is not None:
                evidence[target] = _evidence(field)
        return NormalizedLineItem(
            **output, confidence=min(confidences) if confidences else None, evidence=evidence
        )


def get_extraction_provider(settings: Settings | None = None) -> ExtractionProvider:
    resolved = settings or get_settings()
    if resolved.extraction_provider == "azure":
        return AzureDocumentIntelligenceProvider(resolved)
    if resolved.extraction_provider in {"fixture", "demo_fixture"}:
        return FixtureExtractionProvider()
    raise PermanentExtractionError(
        f"Unsupported extraction provider: {resolved.extraction_provider}"
    )
