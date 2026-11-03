from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.schemas.extraction import DocumentType, NormalizedExtraction, NormalizedLineItem
from app.services.financial_validation import FinancialValidator, ValidationPolicy


def invoice(**overrides):
    values = {
        "provider": "test",
        "document_type": DocumentType.INVOICE,
        "vendor_name": "Vendor",
        "invoice_number": "INV-1",
        "invoice_date": datetime.now(UTC).date(),
        "currency": "USD",
        "subtotal": Decimal("100.00"),
        "total_tax": Decimal("8.00"),
        "discounts": Decimal("5.00"),
        "shipping": Decimal("2.00"),
        "total_amount": Decimal("105.00"),
    }
    values.update(overrides)
    return NormalizedExtraction(**values)


def codes(data):
    return {finding.rule_code for finding in FinancialValidator().validate(data)}


def test_reconciles_total_with_discounts_tax_and_shipping():
    assert "INVOICE_TOTAL_MISMATCH" not in codes(invoice())
    assert "INVOICE_TOTAL_MISMATCH" in codes(invoice(total_amount=Decimal("106.00")))


def test_currency_rounding_tolerance_is_configurable():
    validator = FinancialValidator(ValidationPolicy(amount_tolerance=Decimal("0.02")))
    findings = validator.validate(invoice(total_amount=Decimal("105.02")))
    assert not any(f.rule_code == "INVOICE_TOTAL_MISMATCH" for f in findings)


def test_line_item_and_date_rules():
    data = invoice(
        due_date=datetime.now(UTC).date() - timedelta(days=1),
        line_items=[
            NormalizedLineItem(
                description="Item",
                quantity=Decimal("2"),
                unit_price=Decimal("5"),
                total_price=Decimal("11"),
            ),
            NormalizedLineItem(
                description="Credit", quantity=Decimal("-1"), total_price=Decimal("1")
            ),
        ],
    )
    assert {"DUE_DATE_BEFORE_INVOICE_DATE", "LINE_TOTAL_MISMATCH", "NEGATIVE_QUANTITY"} <= codes(
        data
    )


def test_document_type_specific_required_fields_and_invalid_currency():
    data = invoice(invoice_number=None, invoice_date=None, currency="ZZZ")
    found = FinancialValidator().validate(data)
    missing_fields = {f.field_name for f in found if f.rule_code == "MISSING_REQUIRED_FIELD"}
    assert {"invoice_number", "invoice_date"} <= missing_fields
    assert "INVALID_CURRENCY_CODE" in {f.rule_code for f in found}
    receipt = invoice(document_type=DocumentType.RECEIPT, invoice_number=None, invoice_date=None)
    assert not any(f.field_name == "invoice_number" for f in FinancialValidator().validate(receipt))
