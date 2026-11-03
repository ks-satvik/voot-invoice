"""add team join requests

Revision ID: d73f0c41a912
Revises: c42e8a19d311
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d73f0c41a912"
down_revision = "c42e8a19d311"
branch_labels = None
depends_on = None


def upgrade() -> None:
    join_request_status = postgresql.ENUM(
        "PENDING", "APPROVED", name="joinrequeststatus", create_type=False
    )
    join_request_status.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "team_join_requests",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "organization_id",
            sa.Uuid(),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("password_hash", sa.String(255)),
        sa.Column("status", join_request_status, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "approved_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
        ),
        sa.UniqueConstraint("organization_id", "email"),
    )
    op.create_index(
        "ix_team_join_requests_organization_id", "team_join_requests", ["organization_id"]
    )
    op.create_index("ix_team_join_requests_email", "team_join_requests", ["email"])
    op.create_index("ix_team_join_requests_status", "team_join_requests", ["status"])


def downgrade() -> None:
    op.drop_table("team_join_requests")
    postgresql.ENUM(name="joinrequeststatus").drop(op.get_bind(), checkfirst=True)
