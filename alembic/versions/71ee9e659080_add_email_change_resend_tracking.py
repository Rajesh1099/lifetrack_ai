
"""add email change resend tracking

Revision ID: 71ee9e659080
Revises: 436bb0c428e7
Create Date: 2026-12-05 16:21:09.061507

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# Revision identifiers.
revision: str = '71ee9e659080'
down_revision: Union[str, Sequence[str], None] = '436bb0c428e7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create email-change OTP table and resend tracking columns."""

    # Create the table that stores email-change OTP records.
    op.create_table(
        'email_change_tokens',

        # Unique ID for each OTP record.
        sa.Column('id', sa.Integer(), nullable=False),

        # Link the OTP record to its user.
        sa.Column('user_id', sa.Integer(), nullable=False),

        # Store the new email address awaiting verification.
        sa.Column('new_email', sa.String(length=255), nullable=False),

        # Store only the HMAC-SHA256 hash of the OTP.
        sa.Column('otp_hash', sa.String(length=64), nullable=False),

        # Store when the OTP expires.
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),

        # Store when the OTP was used or invalidated.
        sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),

        # Track incorrect OTP attempts.
        sa.Column(
            'attempt_count',
            sa.Integer(),
            server_default='0',
            nullable=False,
        ),

        # Store when the OTP record was created.
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),

        # Link the OTP record to the users table.
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),

        # Set the primary key.
        sa.PrimaryKeyConstraint('id'),
    )

    # Create an index for faster OTP lookups by user.
    op.create_index(
        op.f('ix_email_change_tokens_user_id'),
        'email_change_tokens',
        ['user_id'],
        unique=False,
    )

    # Add resend count with a temporary default for existing users.
    op.add_column(
        'users',
        sa.Column(
            'email_change_resend_count',
            sa.Integer(),
            server_default=sa.text('0'),
            nullable=False,
        ),
    )

    # Add the beginning timestamp of the 24-hour resend window.
    op.add_column(
        'users',
        sa.Column(
            'email_change_resend_window_started_at',
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    # Add the last email-change OTP request timestamp.
    op.add_column(
        'users',
        sa.Column(
            'email_change_last_requested_at',
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    # Remove the temporary database default after existing rows are populated.
    op.alter_column(
        'users',
        'email_change_resend_count',
        server_default=None,
    )


def downgrade() -> None:
    """Remove email-change OTP table and resend tracking columns."""

    # Remove the last-request timestamp.
    op.drop_column(
        'users',
        'email_change_last_requested_at',
    )

    # Remove the resend-window start timestamp.
    op.drop_column(
        'users',
        'email_change_resend_window_started_at',
    )

    # Remove the resend counter.
    op.drop_column(
        'users',
        'email_change_resend_count',
    )

    # Remove the user index from the OTP table.
    op.drop_index(
        op.f('ix_email_change_tokens_user_id'),
        table_name='email_change_tokens',
    )

    # Remove the OTP table.
    op.drop_table('email_change_tokens')
