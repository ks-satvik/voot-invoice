"""add operations workspaces

Revision ID: c42e8a19d311
Revises: b91d5d2f7a10
"""

import sqlalchemy as sa
from alembic import op

revision = "c42e8a19d311"
down_revision = "b91d5d2f7a10"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "organizations", sa.Column("preferences", sa.JSON(), nullable=False, server_default="{}")
    )
    op.create_table(
        "vendors",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("normalized_name", sa.String(255), nullable=False),
        sa.Column("email", sa.String(320)),
        sa.Column("address", sa.Text()),
        sa.Column("tax_identifier", sa.String(120)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "normalized_name"),
    )
    op.create_index("ix_vendors_organization_id", "vendors", ["organization_id"])
    op.create_index("ix_vendors_org_name", "vendors", ["organization_id", "name"])
    op.create_index("ix_vendors_is_active", "vendors", ["is_active"])
    op.add_column("documents", sa.Column("vendor_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_documents_vendor", "documents", "vendors", ["vendor_id"], ["id"], ondelete="SET NULL"
    )
    op.create_index("ix_documents_vendor_id", "documents", ["vendor_id"])
    op.add_column(
        "document_extractions",
        sa.Column("human_corrected_fields", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.add_column("processing_jobs", sa.Column("started_at", sa.DateTime(timezone=True)))
    op.add_column("processing_jobs", sa.Column("completed_at", sa.DateTime(timezone=True)))
    op.add_column(
        "validation_issues",
        sa.Column("resolution_status", sa.String(30), nullable=False, server_default="OPEN"),
    )
    op.add_column("validation_issues", sa.Column("resolution_note", sa.Text()))
    op.add_column(
        "validation_issues", sa.Column("resolved_by_id", sa.Uuid(), sa.ForeignKey("users.id"))
    )
    op.add_column("validation_issues", sa.Column("resolved_at", sa.DateTime(timezone=True)))
    op.create_index(
        "ix_validation_issues_resolution_status", "validation_issues", ["resolution_status"]
    )
    op.add_column(
        "duplicate_matches",
        sa.Column("disposition", sa.String(30), nullable=False, server_default="PENDING"),
    )
    op.add_column(
        "duplicate_matches", sa.Column("reviewed_by_id", sa.Uuid(), sa.ForeignKey("users.id"))
    )
    op.add_column("duplicate_matches", sa.Column("reviewed_at", sa.DateTime(timezone=True)))
    op.create_index("ix_duplicate_matches_disposition", "duplicate_matches", ["disposition"])
    op.add_column(
        "gl_accounts",
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_gl_accounts_is_active", "gl_accounts", ["is_active"])


def downgrade() -> None:
    op.drop_index("ix_gl_accounts_is_active", table_name="gl_accounts")
    op.drop_column("gl_accounts", "is_active")
    op.drop_index("ix_duplicate_matches_disposition", table_name="duplicate_matches")
    op.drop_column("duplicate_matches", "reviewed_at")
    op.drop_column("duplicate_matches", "reviewed_by_id")
    op.drop_column("duplicate_matches", "disposition")
    op.drop_index("ix_validation_issues_resolution_status", table_name="validation_issues")
    op.drop_column("validation_issues", "resolved_at")
    op.drop_column("validation_issues", "resolved_by_id")
    op.drop_column("validation_issues", "resolution_note")
    op.drop_column("validation_issues", "resolution_status")
    op.drop_column("processing_jobs", "completed_at")
    op.drop_column("processing_jobs", "started_at")
    op.drop_column("document_extractions", "human_corrected_fields")
    op.drop_index("ix_documents_vendor_id", table_name="documents")
    op.drop_constraint("fk_documents_vendor", "documents", type_="foreignkey")
    op.drop_column("documents", "vendor_id")
    op.drop_table("vendors")
    op.drop_column("organizations", "preferences")
