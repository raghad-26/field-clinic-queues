"""Initial queue service schema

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
        "queue_bookings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.String(), nullable=False),
        sa.Column("clinic_id", sa.String(), nullable=False),
        sa.Column("clinic_name", sa.String(length=150), nullable=True),
        sa.Column("booking_date", sa.Date(), nullable=False),
        sa.Column("turn_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "clinic_id",
            "booking_date",
            "turn_number",
            name="uq_clinic_daily_turn"
        ),
        sa.UniqueConstraint(
            "patient_id",
            "clinic_id",
            "booking_date",
            name="uq_patient_clinic_daily"
        )
    )
    op.create_index(
        op.f("ix_queue_bookings_id"),
        "queue_bookings",
        ["id"],
        unique=False
    )

    op.create_table(
        "idempotency_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=255), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("response_json", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key")
    )
    op.create_index(
        op.f("ix_idempotency_records_id"),
        "idempotency_records",
        ["id"],
        unique=False
    )

    op.create_table(
        "outbox_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("event_type", sa.String(length=100), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False
        ),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id")
    )
    op.create_index(
        op.f("ix_outbox_events_id"),
        "outbox_events",
        ["id"],
        unique=False
    )


def downgrade():
    op.drop_index(op.f("ix_outbox_events_id"), table_name="outbox_events")
    op.drop_table("outbox_events")
    op.drop_index(
        op.f("ix_idempotency_records_id"),
        table_name="idempotency_records"
    )
    op.drop_table("idempotency_records")
    op.drop_index(op.f("ix_queue_bookings_id"), table_name="queue_bookings")
    op.drop_table("queue_bookings")
