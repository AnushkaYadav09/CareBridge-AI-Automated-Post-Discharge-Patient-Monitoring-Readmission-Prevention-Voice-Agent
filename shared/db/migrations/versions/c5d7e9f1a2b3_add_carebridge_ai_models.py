"""add_carebridge_ai_models

Revision ID: c5d7e9f1a2b3
Revises: b4e5f6a7b8c9
Create Date: 2026-11-30 21:10:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "c5d7e9f1a2b3"
down_revision: Union[str, Sequence[str], None] = "b4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "condition_protocols",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("condition_code", sa.String(length=64), nullable=False),
        sa.Column("question_set_json", sa.Text(), nullable=False),
        sa.Column("red_flag_rules_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("condition_code"),
    )
    op.create_table(
        "staff_users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_staff_users_email", "staff_users", ["email"], unique=True)

    op.create_table(
        "symptom_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("interaction_id", sa.String(length=36), nullable=True),
        sa.Column("pain_score", sa.Integer(), nullable=True),
        sa.Column("temperature_c", sa.Float(), nullable=True),
        sa.Column("weight_kg", sa.Float(), nullable=True),
        sa.Column("spo2", sa.Integer(), nullable=True),
        sa.Column("breathlessness", sa.Integer(), nullable=True),
        sa.Column("swelling", sa.Boolean(), nullable=True),
        sa.Column("calf_pain", sa.Boolean(), nullable=True),
        sa.Column("wound_status", sa.String(length=64), nullable=True),
        sa.Column("med_adherence", sa.Boolean(), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "risk_assessments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("interaction_id", sa.String(length=36), nullable=True),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("level", sa.String(length=20), nullable=False),
        sa.Column("rule_points", sa.Integer(), nullable=False),
        sa.Column("ml_probability", sa.Float(), nullable=False),
        sa.Column("triggered_rules_json", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "fhir_records",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("patient_id", sa.String(length=36), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("fhir_id", sa.String(length=64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    with op.batch_alter_table("patients") as batch_op:
        batch_op.add_column(sa.Column("age", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("gender", sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column("language", sa.String(length=10), server_default="en", nullable=False))
        batch_op.add_column(sa.Column("channel", sa.String(length=20), server_default="voice", nullable=False))
        batch_op.add_column(sa.Column("consent_given", sa.Boolean(), server_default=sa.true(), nullable=False))
        batch_op.add_column(sa.Column("opted_out", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column("condition_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("preferred_call_time", sa.String(length=10), server_default="09:00", nullable=False))
        batch_op.add_column(sa.Column("schedule_paused", sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column("risk_score", sa.Integer(), server_default="0", nullable=False))

    with op.batch_alter_table("patient_interactions") as batch_op:
        batch_op.add_column(sa.Column("scheduled_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("completed_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("status", sa.String(length=32), server_default="completed", nullable=False))
        batch_op.add_column(sa.Column("audio_uri", sa.String(length=512), nullable=True))
        batch_op.add_column(sa.Column("attempt_number", sa.Integer(), server_default="1", nullable=False))

    with op.batch_alter_table("alerts") as batch_op:
        batch_op.add_column(sa.Column("risk_score", sa.Integer(), server_default="50", nullable=False))
        batch_op.add_column(sa.Column("status", sa.String(length=32), server_default="open", nullable=False))
        batch_op.add_column(sa.Column("triggered_rules_json", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("assigned_to", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("resolution_note", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("resolved_at", sa.DateTime(), nullable=True))

    with op.batch_alter_table("audit_logs") as batch_op:
        batch_op.add_column(sa.Column("actor_email", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("actor_role", sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_table("fhir_records")
    op.drop_table("risk_assessments")
    op.drop_table("symptom_records")
    op.drop_index("ix_staff_users_email", table_name="staff_users")
    op.drop_table("staff_users")
    op.drop_table("condition_protocols")
