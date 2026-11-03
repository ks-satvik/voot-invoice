import io
import uuid

from conftest import register

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def upload(client, csrf, filename="receipt.png"):
    return client.post(
        "/api/v1/documents",
        headers={"X-CSRF-Token": csrf},
        files=[("files", (filename, io.BytesIO(PNG), "image/png"))],
    )


def test_upload_list_edit_review_and_audit(authenticated):
    client, csrf = authenticated
    uploaded = upload(client, csrf)
    assert uploaded.status_code == 201, uploaded.text
    document_id = uploaded.json()[0]["id"]
    listing = client.get("/api/v1/documents").json()
    assert listing["total"] == 1
    edited = client.put(
        f"/api/v1/documents/{document_id}/extraction",
        headers={"X-CSRF-Token": csrf},
        json={"vendor_name": "Demo Vendor", "currency": "USD", "total": "42.50"},
    )
    assert edited.status_code == 200
    assert edited.json()["status"] == "QUEUED"
    # The worker normally advances QUEUED to NEEDS_REVIEW; emulate that boundary in the DB.
    from app.db.session import SessionLocal
    from app.models import Document, DocumentStatus

    with SessionLocal() as db:
        doc = db.get(Document, uuid.UUID(document_id))
        doc.status = DocumentStatus.NEEDS_REVIEW
        db.commit()
    reviewed = client.post(
        f"/api/v1/documents/{document_id}/review",
        headers={"X-CSRF-Token": csrf},
        json={"decision": "APPROVED"},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "APPROVED"
    events = client.get(f"/api/v1/documents/{document_id}/audit").json()
    assert {event["event_type"] for event in events} >= {
        "DOCUMENT_UPLOADED",
        "EXTRACTION_EDITED",
        "DOCUMENT_APPROVED",
    }


def test_rejects_spoofed_file_type(authenticated):
    client, csrf = authenticated
    response = client.post(
        "/api/v1/documents",
        headers={"X-CSRF-Token": csrf},
        files=[("files", ("fake.pdf", io.BytesIO(b"not a pdf"), "application/pdf"))],
    )
    assert response.status_code == 415


def test_organization_isolation(client):
    first = register(client, "first@example.com", "First Org")
    first_id = upload(client, first.json()["csrf_token"]).json()[0]["id"]
    second_client = type(client)(client.app)
    register(second_client, "second@example.com", "Second Org")
    assert second_client.get(f"/api/v1/documents/{first_id}").status_code == 404
    assert second_client.get("/api/v1/documents").json()["total"] == 0
    second_client.close()
