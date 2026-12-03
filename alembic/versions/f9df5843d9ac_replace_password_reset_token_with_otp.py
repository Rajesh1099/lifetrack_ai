"""replace password reset token with otp

Revision ID: f9df5843d9ac
Revises: a43544a62103
Create Date: 2026-12-03 16:58:21.081500

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f9df5843d9ac'
down_revision: Union[str, Sequence[str], None] = 'a43544a62103'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None



def upgrade() -> None:
    """Upgrade schema."""

    # Remove old password-reset records because their hashes cannot be used as OTP hashes.
    op.execute("DELETE FROM password_reset_tokens")

    # Remove the old token-hash index.
    op.drop_index(
        op.f("ix_password_reset_tokens_token_hash"),
        table_name="password_reset_tokens",
    )

    # Rename the existing hash column instead of adding a new non-null column.
    op.alter_column(
        "password_reset_tokens",
        "token_hash",
        new_column_name="otp_hash",
        existing_type=sa.String(length=64),
        existing_nullable=False,
    )

    # Create a unique index for the new OTP hash column.
    op.create_index(
        op.f("ix_password_reset_tokens_otp_hash"),
        "password_reset_tokens",
        ["otp_hash"],
        unique=True,
    )

    # Add the failed-attempt counter, starting at zero for existing and new records.
    op.add_column(
        "password_reset_tokens",
        sa.Column(
            "attempt_count",
            sa.Integer(),
            server_default="0",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""

    # Remove OTP records because their hashes cannot be used by the old reset-token implementation.
    op.execute("DELETE FROM password_reset_tokens")

    # Remove the OTP-hash index.
    op.drop_index(
        op.f("ix_password_reset_tokens_otp_hash"),
        table_name="password_reset_tokens",
    )

    # Rename the OTP hash column back to the old token-hash column.
    op.alter_column(
        "password_reset_tokens",
        "otp_hash",
        new_column_name="token_hash",
        existing_type=sa.String(length=64),
        existing_nullable=False,
    )

    # Recreate the old unique token-hash index.
    op.create_index(
        op.f("ix_password_reset_tokens_token_hash"),
        "password_reset_tokens",
        ["token_hash"],
        unique=True,
    )

    # Remove the OTP attempt counter.
    op.drop_column("password_reset_tokens", "attempt_count")
