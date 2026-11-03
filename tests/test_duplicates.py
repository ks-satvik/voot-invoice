import uuid
from decimal import Decimal

from app.db.session import SessionLocal
from app.models import Document, DocumentExtraction, DocumentStatus, Organization, User
from app.schemas.extraction import NormalizedExtraction
from app.services.duplicates import find_business_duplicates, find_exact_duplicates


def seed_document(db, organization_id, user_id, *, digest, filename, vendor=None, invoice=None):
    document = Document(
        organization_id=organization_id,
        uploaded_by_id=user_id,
        original_filename=filename,
        content_type="application/pdf",
        byte_size=10,
        sha256=digest,
        storage_key=f"{organization_id}/{uuid.uuid4()}.pdf",
        status=DocumentStatus.NEEDS_REVIEW,
    )
    db.add(document)
    db.flush()
    if vendor or invoice:
        db.add(
            DocumentExtraction(
                organization_id=organization_id,
                document_id=document.id,
                vendor_name=vendor,
                invoice_number=invoice,
                currency="USD",
                total=Decimal("100"),
                provider="test",
            )
        )
        db.flush()
    return document


def test_exact_and_business_duplicates_are_organization_scoped():
    with SessionLocal() as db:
        first_org, second_org = Organization(name="First"), Organization(name="Second")
        db.add_all([first_org, second_org])
        db.flush()
        first_user = User(
            organization_id=first_org.id,
            email="one@example.com",
            password_hash="x",
            full_name="One",
        )
        second_user = User(
            organization_id=second_org.id,
            email="two@example.com",
            password_hash="x",
            full_name="Two",
        )
        db.add_all([first_user, second_user])
        db.flush()
        original = seed_document(
            db,
            first_org.id,
            first_user.id,
            digest="a" * 64,
            filename="one.pdf",
            vendor="ACME, Inc.",
            invoice="INV-001",
        )
        same_org = seed_document(
            db, first_org.id, first_user.id, digest="a" * 64, filename="two.pdf"
        )
        other_org = seed_document(
            db, second_org.id, second_user.id, digest="a" * 64, filename="other.pdf"
        )
        assert {match.matched_document_id for match in find_exact_duplicates(db, same_org)} == {
            original.id
        }
        assert find_exact_duplicates(db, other_org) == []
        extraction = NormalizedExtraction(
            provider="test",
            vendor_name="acme inc",
            invoice_number="inv001",
            currency="USD",
            total_amount=Decimal("100"),
        )
        assert {
            match.matched_document_id
            for match in find_business_duplicates(db, same_org, extraction)
        } == {original.id}


def test_same_invoice_number_from_different_vendor_is_not_duplicate():
    with SessionLocal() as db:
        org = Organization(name="Vendor Test")
        db.add(org)
        db.flush()
        user = User(
            organization_id=org.id, email="vendor@example.com", password_hash="x", full_name="User"
        )
        db.add(user)
        db.flush()
        seed_document(
            db, org.id, user.id, digest="a" * 64, filename="one.pdf", vendor="Alpha", invoice="42"
        )
        candidate = seed_document(db, org.id, user.id, digest="b" * 64, filename="two.pdf")
        extraction = NormalizedExtraction(
            provider="test", vendor_name="Beta", invoice_number="42", currency="USD"
        )
        assert find_business_duplicates(db, candidate, extraction) == []
