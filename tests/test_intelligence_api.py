import io
import uuid
from decimal import Decimal

from app.db.session import SessionLocal
from app.models import (
    Document,
    DocumentExtraction,
    DocumentStatus,
    GLAccount,
    ValidationIssue,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_intelligence_dashboard_gl_draft_and_export_endpoints(authenticated):
    client, csrf = authenticated
    headers = {"X-CSRF-Token": csrf}
    uploaded = client.post(
        "/api/v1/documents",
        headers=headers,
        files=[("files", ("office-supplies.png", io.BytesIO(PNG), "image/png"))],
    )
    assert uploaded.status_code == 201
    document_id = uuid.UUID(uploaded.json()[0]["id"])

    with SessionLocal() as db:
        document = db.get(Document, document_id)
        assert document is not None
        document.status = DocumentStatus.NEEDS_REVIEW
        db.add(
            DocumentExtraction(
                document_id=document.id,
                organization_id=document.organization_id,
                provider="manual",
                document_type="invoice",
                vendor_name="Office Supply Company",
                invoice_number="INV-42",
                currency="USD",
                total=Decimal("125.50"),
            )
        )
        db.add(
            ValidationIssue(
                organization_id=document.organization_id,
                document_id=document.id,
                code="TOTAL_MISMATCH",
                severity="WARNING",
                field_name="total",
                message="The total does not reconcile.",
                expected_value="125.00",
                actual_value="125.50",
            )
        )
        db.add(
            GLAccount(
                organization_id=document.organization_id,
                code="6100",
                name="Office Supplies",
                description="Office consumables",
                keywords=["office", "supply"],
            )
        )
        db.commit()

    dashboard = client.get("/api/v1/documents/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.json()["validation_issues"] == 1
    assert dashboard.json()["totals_by_currency"] == {"USD": "125.50"}

    findings = client.get(f"/api/v1/documents/{document_id}/validation-issues")
    assert findings.status_code == 200
    assert findings.json()[0]["rule_code"] == "TOTAL_MISMATCH"
    assert client.get(f"/api/v1/documents/{document_id}/duplicates").json() == []

    suggestions = client.post(f"/api/v1/documents/{document_id}/gl-suggestions", headers=headers)
    assert suggestions.status_code == 200
    assert suggestions.json()[0]["account_code"] == "6100"
    assert suggestions.json()[0]["provider"] == "rules"

    draft = client.post(
        f"/api/v1/documents/{document_id}/email-drafts",
        headers=headers,
        json={"issue_ids": [findings.json()[0]["id"]]},
    )
    assert draft.status_code == 503

    approved = client.post(
        f"/api/v1/documents/{document_id}/review",
        headers=headers,
        json={"decision": "APPROVED"},
    )
    assert approved.status_code == 200
    exported = client.get("/api/v1/documents/export?format=json")
    assert exported.status_code == 200
    assert exported.json()[0]["invoice_number"] == "INV-42"
    assert exported.json()[0]["total_amount"] == "125.50"
