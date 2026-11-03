"""add document intelligence and financial findings

Revision ID: b91d5d2f7a10
Revises: a30a0b327073
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b91d5d2f7a10"
down_revision: str | None = "a30a0b327073"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "correction_email_drafts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_id", sa.Uuid(), nullable=False),
        sa.Column("subject", sa.String(500), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("referenced_issue_ids", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("model_version", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_correction_email_drafts_document_id", "correction_email_drafts", ["document_id"]
    )
    op.create_index(
        "ix_correction_email_drafts_organization_id", "correction_email_drafts", ["organization_id"]
    )
    op.create_table(
        "duplicate_matches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("matched_document_id", sa.Uuid(), nullable=False),
        sa.Column("match_type", sa.String(30), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("score", sa.Numeric(5, 4), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["matched_document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "matched_document_id", "match_type"),
    )
    op.create_index(
        "ix_duplicate_match_org_document", "duplicate_matches", ["organization_id", "document_id"]
    )
    op.create_index("ix_duplicate_matches_document_id", "duplicate_matches", ["document_id"])
    op.create_index(
        "ix_duplicate_matches_matched_document_id", "duplicate_matches", ["matched_document_id"]
    )
    op.create_index(
        "ix_duplicate_matches_organization_id", "duplicate_matches", ["organization_id"]
    )

    extraction_columns = [
        sa.Column("document_type", sa.String(40), nullable=True),
        sa.Column("vendor_address", sa.Text(), nullable=True),
        sa.Column("vendor_tax_identifier", sa.String(120), nullable=True),
        sa.Column("customer_name", sa.String(255), nullable=True),
        sa.Column("customer_address", sa.Text(), nullable=True),
        sa.Column("purchase_order_number", sa.String(120), nullable=True),
        sa.Column("discounts", sa.Numeric(14, 2), nullable=True),
        sa.Column("shipping", sa.Numeric(14, 2), nullable=True),
        sa.Column("amount_due", sa.Numeric(14, 2), nullable=True),
        sa.Column("payment_terms", sa.String(500), nullable=True),
        sa.Column("classification_confidence", sa.Numeric(5, 4), nullable=True),
        sa.Column("provider_model_id", sa.String(120), nullable=True),
        sa.Column("provider_model_version", sa.String(80), nullable=True),
        sa.Column("field_confidences", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("evidence", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("review_priority", sa.Integer(), server_default="0", nullable=False),
        sa.Column("review_reasons", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=True),
    ]
    for column in extraction_columns:
        op.add_column("document_extractions", column)
    op.create_index(
        "ix_document_extractions_document_type", "document_extractions", ["document_type"]
    )
    op.add_column("document_line_items", sa.Column("tax", sa.Numeric(14, 2), nullable=True))
    op.add_column(
        "document_line_items", sa.Column("evidence", sa.JSON(), server_default="{}", nullable=False)
    )
    op.add_column("gl_accounts", sa.Column("description", sa.Text(), nullable=True))
    op.add_column(
        "gl_accounts", sa.Column("keywords", sa.JSON(), server_default="[]", nullable=False)
    )
    op.add_column(
        "gl_suggestions",
        sa.Column("recommendation_rank", sa.Integer(), server_default="1", nullable=False),
    )
    op.add_column(
        "gl_suggestions",
        sa.Column("provider", sa.String(40), server_default="rules", nullable=False),
    )
    op.add_column(
        "gl_suggestions",
        sa.Column("supporting_document_fields", sa.JSON(), server_default="[]", nullable=False),
    )
    op.add_column("gl_suggestions", sa.Column("model_version", sa.String(120), nullable=True))
    op.add_column(
        "gl_suggestions", sa.Column("token_usage", sa.JSON(), server_default="{}", nullable=False)
    )
    op.add_column(
        "gl_suggestions", sa.Column("created_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("validation_issues", sa.Column("field_name", sa.String(120), nullable=True))
    op.add_column("validation_issues", sa.Column("expected_value", sa.Text(), nullable=True))
    op.add_column("validation_issues", sa.Column("actual_value", sa.Text(), nullable=True))
    op.add_column(
        "validation_issues", sa.Column("evidence", sa.JSON(), server_default="[]", nullable=False)
    )
    op.add_column(
        "validation_issues",
        sa.Column("requires_review", sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column(
        "validation_issues", sa.Column("created_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    for column in (
        "created_at",
        "requires_review",
        "evidence",
        "actual_value",
        "expected_value",
        "field_name",
    ):
        op.drop_column("validation_issues", column)
    for column in (
        "created_at",
        "token_usage",
        "model_version",
        "supporting_document_fields",
        "provider",
        "recommendation_rank",
    ):
        op.drop_column("gl_suggestions", column)
    op.drop_column("gl_accounts", "keywords")
    op.drop_column("gl_accounts", "description")
    op.drop_column("document_line_items", "evidence")
    op.drop_column("document_line_items", "tax")
    op.drop_index("ix_document_extractions_document_type", table_name="document_extractions")
    for column in (
        "extracted_at",
        "review_reasons",
        "review_priority",
        "evidence",
        "field_confidences",
        "provider_model_version",
        "provider_model_id",
        "classification_confidence",
        "payment_terms",
        "amount_due",
        "shipping",
        "discounts",
        "purchase_order_number",
        "customer_address",
        "customer_name",
        "vendor_tax_identifier",
        "vendor_address",
        "document_type",
    ):
        op.drop_column("document_extractions", column)
    op.drop_table("duplicate_matches")
    op.drop_table("correction_email_drafts")
