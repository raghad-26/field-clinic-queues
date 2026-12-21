"""Initial notification service schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-21

"""
from alembic import op
import sqlalchemy as sa


revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=True),
        sa.Column("patient_id", sa.String(length=100), nullable=False),
        sa.Column("clinic_id", sa.String(length=100), nullable=False),
        sa.Column("clinic_name", sa.String(length=150), nullable=True),
        sa.Column("booking_date", sa.Date(), nullable=True),
        sa.Column("turn_number", sa.Integer(), nullable=True),
        sa.Column("channel", sa.String(length=50), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id")
    )
    op.create_index(
        op.f("ix_notifications_id"),
        "notifications",
        ["id"],
        unique=False
    )
    op.create_index(
        op.f("ix_notifications_event_id"),
        "notifications",
        ["event_id"],
        unique=True
    )


def downgrade():
    op.drop_index(
        op.f("ix_notifications_event_id"),
        table_name="notifications"
    )
    op.drop_index(op.f("ix_notifications_id"), table_name="notifications")
    op.drop_table("notifications")
