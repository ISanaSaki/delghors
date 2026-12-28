"""Initial phase 1 schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.text("now()")
GEN_RANDOM_UUID = sa.text("gen_random_uuid()")


def _uuid_pk() -> sa.Column:
    return sa.Column(
        "id",
        postgresql.UUID(as_uuid=True),
        primary_key=True,
        server_default=GEN_RANDOM_UUID,
    )


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "users",
        _uuid_pk(),
        sa.Column("username", sa.String(length=32), nullable=False),
        sa.Column("display_name", sa.String(length=80), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        *_timestamps(),
        sa.UniqueConstraint("username", name="uq_users_username"),
        sa.CheckConstraint(
            r"username ~ '^[a-z0-9][a-z0-9_.-]{2,31}$'",
            name="username_format",
        ),
        sa.CheckConstraint(
            "char_length(display_name) BETWEEN 1 AND 80",
            name="display_name_length",
        ),
    )

    op.create_table(
        "care_profiles",
        _uuid_pk(),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("elder_display_name", sa.String(length=80), nullable=False),
        sa.Column(
            "timezone",
            sa.String(length=64),
            nullable=False,
            server_default="Asia/Tehran",
        ),
        sa.Column(
            "dose_window_minutes",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("60"),
        ),
        sa.Column(
            "snooze_minutes",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("15"),
        ),
        sa.Column(
            "status",
            sa.String(length=32),
            nullable=False,
            server_default="pending_activation",
        ),
        sa.Column(
            "dose_generated_through",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("setup_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "status IN ('pending_activation', 'active')",
            name="status_valid",
        ),
        sa.CheckConstraint(
            "dose_window_minutes BETWEEN 15 AND 240",
            name="window_range",
        ),
        sa.CheckConstraint(
            "snooze_minutes BETWEEN 5 AND 60",
            name="snooze_range",
        ),
        sa.CheckConstraint(
            "snooze_minutes < dose_window_minutes",
            name="snooze_less_than_window",
        ),
        sa.CheckConstraint(
            "char_length(elder_display_name) BETWEEN 1 AND 80",
            name="elder_name_length",
        ),
        sa.CheckConstraint(
            "(status = 'pending_activation' "
            "AND setup_expires_at IS NOT NULL "
            "AND activated_at IS NULL "
            "AND dose_generated_through IS NULL) OR "
            "(status = 'active' "
            "AND setup_expires_at IS NULL "
            "AND activated_at IS NOT NULL "
            "AND dose_generated_through IS NOT NULL "
            "AND dose_generated_through >= activated_at)",
            name="lifecycle_valid",
        ),
    )

    op.create_table(
        "companion_links",
        _uuid_pk(),
        sa.Column("care_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "is_creator",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("consent_granted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consent_revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=NOW,
        ),
        sa.ForeignKeyConstraint(
            ["care_profile_id"],
            ["care_profiles.id"],
            name="fk_companion_links_care_profile_id_care_profiles",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_companion_links_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint(
            "care_profile_id",
            "user_id",
            name="uq_companion_links_profile_user",
        ),
        sa.CheckConstraint(
            "role IN ('manager', 'viewer')",
            name="role_valid",
        ),
        sa.CheckConstraint(
            "status IN ('setup', 'active', 'revoked')",
            name="status_valid",
        ),
    )
    op.create_index(
        "ix_companion_links_user_status",
        "companion_links",
        ["user_id", "status"],
    )
    op.create_index(
        "ix_companion_links_profile_status",
        "companion_links",
        ["care_profile_id", "status"],
    )

    op.create_table(
        "pill_boxes",
        _uuid_pk(),
        sa.Column("care_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column(
            "layout_ack_required",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("layout_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "layout_acknowledged_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "layout_acknowledged_by_type",
            sa.String(length=16),
            nullable=True,
        ),
        sa.Column(
            "layout_acknowledged_by_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
        sa.ForeignKeyConstraint(
            ["care_profile_id"],
            ["care_profiles.id"],
            name="fk_pill_boxes_care_profile_id_care_profiles",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("care_profile_id", name="uq_pill_boxes_profile"),
        sa.CheckConstraint("size IN (2, 4, 6)", name="size_valid"),
        sa.CheckConstraint(
            "layout_acknowledged_by_type IS NULL OR "
            "layout_acknowledged_by_type IN ('companion', 'elder')",
            name="ack_type_valid",
        ),
    )

    op.create_table(
        "medications",
        _uuid_pk(),
        sa.Column("care_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("compartment_number", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="active",
        ),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["care_profile_id"],
            ["care_profiles.id"],
            name="fk_medications_care_profile_id_care_profiles",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "compartment_number IS NULL OR compartment_number BETWEEN 1 AND 6",
            name="compartment_range",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'archived')",
            name="status_valid",
        ),
    )
    op.create_index(
        "uq_medications_profile_compartment",
        "medications",
        ["care_profile_id", "compartment_number"],
        unique=True,
        postgresql_where=sa.text("compartment_number IS NOT NULL"),
    )
    op.create_index(
        "ix_medications_profile_status",
        "medications",
        ["care_profile_id", "status"],
    )

    op.create_table(
        "schedules",
        _uuid_pk(),
        sa.Column("medication_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dose_amount", sa.String(length=120), nullable=False),
        sa.Column("times", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "weekdays",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
        ),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["medication_id"],
            ["medications.id"],
            name="fk_schedules_medication_id_medications",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "end_date IS NULL OR end_date >= start_date",
            name="date_range_valid",
        ),
    )
    op.create_index(
        "ix_schedules_medication_cancelled",
        "schedules",
        ["medication_id", "cancelled_at"],
    )

    op.create_table(
        "dose_events",
        _uuid_pk(),
        sa.Column("care_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("medication_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("schedule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dose_amount", sa.String(length=120), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_local_date", sa.Date(), nullable=False),
        sa.Column("scheduled_local_time", sa.Time(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column(
            "confirmation_timing",
            sa.String(length=16),
            nullable=True,
        ),
        sa.Column("pre_confirm_status", sa.String(length=16), nullable=True),
        sa.Column("window_minutes", sa.Integer(), nullable=False),
        sa.Column("snooze_minutes", sa.Integer(), nullable=False),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("late_until_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "first_presented_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "snooze_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("snoozed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["care_profile_id"],
            ["care_profiles.id"],
            name="fk_dose_events_care_profile_id_care_profiles",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["medication_id"],
            ["medications.id"],
            name="fk_dose_events_medication_id_medications",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["schedule_id"],
            ["schedules.id"],
            name="fk_dose_events_schedule_id_schedules",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'confirmed', 'unconfirmed', "
            "'unknown', 'cancelled')",
            name="status_valid",
        ),
        sa.CheckConstraint(
            "(status = 'confirmed' "
            "AND confirmation_timing IS NOT NULL "
            "AND confirmation_timing IN ('on_time', 'late') "
            "AND confirmed_at IS NOT NULL "
            "AND pre_confirm_status IS NOT NULL "
            "AND pre_confirm_status IN ('scheduled', 'unconfirmed', "
            "'unknown')) OR "
            "(status <> 'confirmed' "
            "AND confirmation_timing IS NULL "
            "AND confirmed_at IS NULL "
            "AND pre_confirm_status IS NULL)",
            name="confirmation_consistency",
        ),
        sa.CheckConstraint(
            "snooze_count BETWEEN 0 AND 1",
            name="snooze_count_range",
        ),
        sa.CheckConstraint(
            "(snooze_count = 1) = (snoozed_until IS NOT NULL)",
            name="snoozed_until_consistency",
        ),
    )
    op.create_index(
        "uq_dose_events_schedule_scheduled_active",
        "dose_events",
        ["schedule_id", "scheduled_at"],
        unique=True,
        postgresql_where=sa.text("status <> 'cancelled'"),
    )
    op.create_index(
        "ix_dose_events_profile_local_date",
        "dose_events",
        ["care_profile_id", "scheduled_local_date"],
    )
    op.create_index(
        "ix_dose_events_profile_scheduled_at",
        "dose_events",
        ["care_profile_id", "scheduled_at"],
    )
    op.create_index(
        "ix_dose_events_profile_status_deadline",
        "dose_events",
        ["care_profile_id", "status", "deadline_at"],
    )
    op.create_index(
        "ix_dose_events_profile_status_late_until",
        "dose_events",
        ["care_profile_id", "status", "late_until_at"],
    )
    op.create_index(
        "ix_dose_events_medication_scheduled_at",
        "dose_events",
        ["medication_id", "scheduled_at"],
    )
    op.create_index(
        "ix_dose_events_profile_status_scheduled_at",
        "dose_events",
        ["care_profile_id", "status", "scheduled_at"],
    )
    op.create_index(
        "ix_dose_events_profile_status_confirmed_at",
        "dose_events",
        ["care_profile_id", "status", "confirmed_at"],
    )

    op.create_table(
        "appointments",
        _uuid_pk(),
        sa.Column("care_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("doctor_name", sa.String(length=200), nullable=False),
        sa.Column("specialty", sa.String(length=200), nullable=True),
        sa.Column("location", sa.String(length=300), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["care_profile_id"],
            ["care_profiles.id"],
            name="fk_appointments_care_profile_id_care_profiles",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_appointments_profile_starts_at",
        "appointments",
        ["care_profile_id", "starts_at"],
    )

    op.create_table(
        "auth_sessions",
        _uuid_pk(),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("care_profile_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("refresh_token_hash", sa.String(length=255), nullable=False),
        sa.Column("csrf_token_hash", sa.String(length=255), nullable=False),
        sa.Column("device_label", sa.String(length=120), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_reason", sa.String(length=64), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=NOW,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_auth_sessions_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["care_profile_id"],
            ["care_profiles.id"],
            name="fk_auth_sessions_care_profile_id_care_profiles",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "refresh_token_hash",
            name="uq_auth_sessions_refresh_token_hash",
        ),
        sa.CheckConstraint(
            "actor_type IN ('companion', 'elder')",
            name="actor_type_valid",
        ),
        sa.CheckConstraint(
            "(actor_type = 'companion' AND user_id IS NOT NULL "
            "AND care_profile_id IS NULL) OR "
            "(actor_type = 'elder' AND user_id IS NULL "
            "AND care_profile_id IS NOT NULL)",
            name="actor_reference_valid",
        ),
    )
    op.create_index(
        "ix_auth_sessions_elder_active_profile",
        "auth_sessions",
        ["care_profile_id"],
        unique=True,
        postgresql_where=sa.text("actor_type = 'elder' AND revoked_at IS NULL"),
    )
    op.create_index(
        "ix_auth_sessions_user_id",
        "auth_sessions",
        ["user_id"],
    )
    op.create_index(
        "ix_auth_sessions_profile_revoked",
        "auth_sessions",
        ["care_profile_id", "revoked_at"],
    )

    op.create_table(
        "elder_login_challenges",
        _uuid_pk(),
        sa.Column("care_profile_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column("code_hash", sa.String(length=255), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=NOW,
        ),
        sa.ForeignKeyConstraint(
            ["care_profile_id"],
            ["care_profiles.id"],
            name="fk_elder_login_challenges_care_profile_id_care_profiles",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_elder_login_challenges_created_by_user_id_users",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "attempts >= 0",
            name="attempts_non_negative",
        ),
    )
    op.create_index(
        "ix_elder_login_challenges_profile_expires",
        "elder_login_challenges",
        ["care_profile_id", "expires_at"],
    )

    op.create_table(
        "audit_logs",
        _uuid_pk(),
        sa.Column("actor_type", sa.String(length=16), nullable=False),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("care_profile_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("target_type", sa.String(length=64), nullable=True),
        sa.Column("target_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "meta",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=NOW,
        ),
        sa.CheckConstraint(
            "actor_type IN ('companion', 'elder', 'system')",
            name="actor_type_valid",
        ),
    )
    op.create_index(
        "ix_audit_logs_profile_created_at",
        "audit_logs",
        ["care_profile_id", "created_at"],
    )
    op.create_index(
        "ix_audit_logs_actor_created_at",
        "audit_logs",
        ["actor_type", "actor_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_audit_logs_actor_created_at", table_name="audit_logs")
    op.drop_index("ix_audit_logs_profile_created_at", table_name="audit_logs")
    op.drop_table("audit_logs")

    op.drop_index(
        "ix_elder_login_challenges_profile_expires",
        table_name="elder_login_challenges",
    )
    op.drop_table("elder_login_challenges")

    op.drop_index("ix_auth_sessions_profile_revoked", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions")
    op.drop_index(
        "ix_auth_sessions_elder_active_profile",
        table_name="auth_sessions",
    )
    op.drop_table("auth_sessions")

    op.drop_index(
        "ix_appointments_profile_starts_at",
        table_name="appointments",
    )
    op.drop_table("appointments")

    op.drop_index(
        "ix_dose_events_profile_status_confirmed_at",
        table_name="dose_events",
    )
    op.drop_index(
        "ix_dose_events_profile_status_scheduled_at",
        table_name="dose_events",
    )
    op.drop_index(
        "ix_dose_events_medication_scheduled_at",
        table_name="dose_events",
    )
    op.drop_index(
        "ix_dose_events_profile_status_late_until",
        table_name="dose_events",
    )
    op.drop_index(
        "ix_dose_events_profile_status_deadline",
        table_name="dose_events",
    )
    op.drop_index(
        "ix_dose_events_profile_scheduled_at",
        table_name="dose_events",
    )
    op.drop_index(
        "ix_dose_events_profile_local_date",
        table_name="dose_events",
    )
    op.drop_index(
        "uq_dose_events_schedule_scheduled_active",
        table_name="dose_events",
    )
    op.drop_table("dose_events")

    op.drop_index(
        "ix_schedules_medication_cancelled",
        table_name="schedules",
    )
    op.drop_table("schedules")

    op.drop_index(
        "ix_medications_profile_status",
        table_name="medications",
    )
    op.drop_index(
        "uq_medications_profile_compartment",
        table_name="medications",
    )
    op.drop_table("medications")

    op.drop_table("pill_boxes")

    op.drop_index(
        "ix_companion_links_profile_status",
        table_name="companion_links",
    )
    op.drop_index(
        "ix_companion_links_user_status",
        table_name="companion_links",
    )
    op.drop_table("companion_links")

    op.drop_table("care_profiles")

    op.drop_table("users")
