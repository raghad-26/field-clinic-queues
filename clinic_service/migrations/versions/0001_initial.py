"""Initial clinic service schema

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
        "clinics",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("location", sa.String(length=255), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.text("now()"),
            nullable=False
        ),
        sa.PrimaryKeyConstraint("id")
    )
    op.create_index(
        op.f("ix_clinics_id"),
        "clinics",
        ["id"],
        unique=False
    )
    op.create_index(
        op.f("ix_clinics_clinic_id"),
        "clinics",
        ["clinic_id"],
        unique=True
    )

    op.create_table(
        "clinic_working_hours",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("clinic_id", sa.String(length=50), nullable=False),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("open_time", sa.Time(), nullable=True),
        sa.Column("close_time", sa.Time(), nullable=True),
        sa.Column("is_closed", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["clinic_id"],
            ["clinics.clinic_id"],
            ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "clinic_id",
            "weekday",
            name="uq_clinic_working_day"
        )
    )
    op.create_index(
        op.f("ix_clinic_working_hours_id"),
        "clinic_working_hours",
        ["id"],
        unique=False
    )


def downgrade():
    op.drop_index(
        op.f("ix_clinic_working_hours_id"),
        table_name="clinic_working_hours"
    )
    op.drop_table("clinic_working_hours")
    op.drop_index(op.f("ix_clinics_clinic_id"), table_name="clinics")
    op.drop_index(op.f("ix_clinics_id"), table_name="clinics")
    op.drop_table("clinics")
