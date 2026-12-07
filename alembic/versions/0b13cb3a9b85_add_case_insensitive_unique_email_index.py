
"""add case insensitive unique email index

Revision ID: 0b13cb3a9b85
Revises: d6a77ce5ce81
Create Date: 2026-12-07 17:54:15.689933
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# Revision identifiers used by Alembic.
revision: str = "0b13cb3a9b85"
down_revision: Union[str, Sequence[str], None] = "d6a77ce5ce81"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Remove the old case-sensitive unique email index.
    op.drop_index("ix_users_email", table_name="users")

    # Create a unique index using lowercase email values.
    # PostgreSQL will now reject duplicate emails regardless of casing.
    op.create_index(
        "uq_users_email_lower",
        "users",
        [sa.text("lower(email)")],
        unique=True,
    )


def downgrade() -> None:
    # Remove the case-insensitive unique index.
    op.drop_index("uq_users_email_lower", table_name="users")

    # Restore the original case-sensitive unique email index.
    op.create_index(
        "ix_users_email",
        "users",
        ["email"],
        unique=True,
    )
