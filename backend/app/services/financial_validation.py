from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.schemas.extraction import DocumentType, NormalizedExtraction, ValidationFinding
from iso4217 import Currency


@dataclass(frozen=True)
class ValidationPolicy:
    amount_tolerance: Decimal = Decimal("0.01")
    future_date_days: int = 30
    require_tax_information: bool = False


class FinancialValidator:
    def __init__(self, policy: ValidationPolicy | None = None):
        self.policy = policy or ValidationPolicy()

    def validate(self, extraction: NormalizedExtraction) -> list[ValidationFinding]:
        findings: list[ValidationFinding] = []
        findings.extend(self._required_fields(extraction))
        findings.extend(self._currency(extraction))
        findings.extend(self._dates(extraction))
        findings.extend(self._line_items(extraction))
        findings.extend(self._totals(extraction))
        findings.extend(self._tax(extraction))
        return findings

    def _required_fields(self, data: NormalizedExtraction) -> list[ValidationFinding]:
        required = ["vendor_name", "total_amount", "currency"]
        if data.document_type == DocumentType.INVOICE:
            required.extend(["invoice_number", "invoice_date"])
        return [
            ValidationFinding(
                rule_code="MISSING_REQUIRED_FIELD",
                severity="ERROR",
                field_name=name,
                message=f"Required {name.replace('_', ' ')} was not detected.",
            )
            for name in required
            if getattr(data, name) is None
        ]

    def _currency(self, data: NormalizedExtraction) -> list[ValidationFinding]:
        if not data.currency:
            return []
        try:
            Currency(data.currency)
            return []
        except ValueError:
            return [
                ValidationFinding(
                    rule_code="INVALID_CURRENCY_CODE",
                    severity="ERROR",
                    field_name="currency",
                    message="The extracted currency is not a valid ISO 4217 code.",
                    actual_value=data.currency,
                )
            ]

    def _dates(self, data: NormalizedExtraction) -> list[ValidationFinding]:
        findings: list[ValidationFinding] = []
        if data.invoice_date and data.due_date and data.due_date < data.invoice_date:
            findings.append(
                ValidationFinding(
                    rule_code="DUE_DATE_BEFORE_INVOICE_DATE",
                    severity="ERROR",
                    field_name="due_date",
                    message="Due date is earlier than the invoice date.",
                    expected_value=f">= {data.invoice_date.isoformat()}",
                    actual_value=data.due_date.isoformat(),
                )
            )
        maximum = datetime.now(UTC).date() + timedelta(days=self.policy.future_date_days)
        if data.invoice_date and data.invoice_date > maximum:
            findings.append(
                ValidationFinding(
                    rule_code="IMPLAUSIBLE_FUTURE_DATE",
                    severity="WARNING",
                    field_name="invoice_date",
                    message="Invoice date is farther in the future than policy allows.",
                    actual_value=data.invoice_date.isoformat(),
                )
            )
        return findings

    def _line_items(self, data: NormalizedExtraction) -> list[ValidationFinding]:
        findings: list[ValidationFinding] = []
        for index, item in enumerate(data.line_items):
            field = f"line_items[{index}]"
            if item.quantity is not None and item.quantity < 0:
                findings.append(
                    ValidationFinding(
                        rule_code="NEGATIVE_QUANTITY",
                        severity="ERROR",
                        field_name=f"{field}.quantity",
                        message="Line-item quantity cannot be negative.",
                        actual_value=str(item.quantity),
                    )
                )
            if item.quantity is not None and item.unit_price is None:
                findings.append(
                    ValidationFinding(
                        rule_code="MISSING_UNIT_PRICE",
                        severity="WARNING",
                        field_name=f"{field}.unit_price",
                        message="Line-item unit price is missing.",
                    )
                )
            if (
                item.quantity is not None
                and item.unit_price is not None
                and item.total_price is not None
            ):
                expected = item.quantity * item.unit_price
                if abs(item.total_price - expected) > self.policy.amount_tolerance:
                    findings.append(
                        ValidationFinding(
                            rule_code="LINE_TOTAL_MISMATCH",
                            severity="ERROR",
                            field_name=f"{field}.total_price",
                            message="Line total does not equal quantity multiplied by unit price.",
                            expected_value=str(expected),
                            actual_value=str(item.total_price),
                        )
                    )
        return findings

    def _totals(self, data: NormalizedExtraction) -> list[ValidationFinding]:
        if data.subtotal is None or data.total_amount is None:
            return []
        expected = (
            data.subtotal
            - (data.discounts or Decimal("0"))
            + (data.total_tax or Decimal("0"))
            + (data.shipping or Decimal("0"))
        )
        if abs(data.total_amount - expected) <= self.policy.amount_tolerance:
            return []
        return [
            ValidationFinding(
                rule_code="INVOICE_TOTAL_MISMATCH",
                severity="ERROR",
                field_name="total_amount",
                message="Invoice total differs from the reconciled subtotal, discounts, tax, and shipping.",
                expected_value=str(expected),
                actual_value=str(data.total_amount),
            )
        ]

    def _tax(self, data: NormalizedExtraction) -> list[ValidationFinding]:
        if self.policy.require_tax_information and data.total_tax is None:
            return [
                ValidationFinding(
                    rule_code="MISSING_TAX_INFORMATION",
                    severity="WARNING",
                    field_name="total_tax",
                    message="Tax information is required by organization policy but was not detected.",
                )
            ]
        return []
