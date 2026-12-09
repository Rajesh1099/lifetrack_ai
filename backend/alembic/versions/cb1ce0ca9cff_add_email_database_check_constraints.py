"""add email database check constraints

Revision ID: cb1ce0ca9cff
Revises: 0b13cb3a9b85
Create Date: 2026-12-08 18:10:51.939457
"""

from typing import Sequence, Union

from alembic import op


# Revision identifiers used by Alembic.
revision: str = "cb1ce0ca9cff"
down_revision: Union[str, Sequence[str], None] = "0b13cb3a9b85"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add database check constraints for email-related tables."""

    # Allow only supported email job statuses.
    op.create_check_constraint(
        "ck_email_outbox_status",
        "email_outbox",
        "status IN ('PENDING', 'PROCESSING', 'SENT', 'FAILED')",
    )

    # Allow only supported email job types.
    op.create_check_constraint(
        "ck_email_outbox_email_type",
        "email_outbox",
        "email_type IN ('VERIFICATION', 'PASSWORD_RESET', 'EMAIL_CHANGE')",
    )

    # Prevent negative email retry counts.
    op.create_check_constraint(
        "ck_email_outbox_retry_count",
        "email_outbox",
        "retry_count >= 0",
    )

    # Prevent negative email-change OTP attempt counts.
    op.create_check_constraint(
        "ck_email_change_tokens_attempt_count",
        "email_change_tokens",
        "attempt_count >= 0",
    )


def downgrade() -> None:
    """Remove the email-related database check constraints."""

    # Remove the email-change OTP attempt constraint.
    op.drop_constraint(
        "ck_email_change_tokens_attempt_count",
        "email_change_tokens",
        type_="check",
    )

    # Remove the email retry count constraint.
    op.drop_constraint(
        "ck_email_outbox_retry_count",
        "email_outbox",
        type_="check",
    )

    # Remove the email job type constraint.
    op.drop_constraint(
        "ck_email_outbox_email_type",
        "email_outbox",
        type_="check",
    )

    # Remove the email job status constraint.
    op.drop_constraint(
        "ck_email_outbox_status",
        "email_outbox",
        type_="check",
    )