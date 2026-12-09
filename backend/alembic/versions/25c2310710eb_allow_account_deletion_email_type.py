"""allow account deletion email type

Revision ID: 25c2310710eb
Revises: ea68ee3e6e34
Create Date: 2026-12-09 16:56:08.249472

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '25c2310710eb'
down_revision: Union[str, Sequence[str], None] = 'ea68ee3e6e34'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""

    # Remove the old email-type restriction.
    op.drop_constraint(
        "ck_email_outbox_email_type",
        "email_outbox",
        type_="check",
    )

    # Create the updated restriction that allows account-deletion emails.
    op.create_check_constraint(
        "ck_email_outbox_email_type",
        "email_outbox",
        "email_type IN ('VERIFICATION', 'PASSWORD_RESET', 'EMAIL_CHANGE', 'ACCOUNT_DELETION')",
    )


def downgrade() -> None:
    """Downgrade schema."""

    # Remove the updated email-type restriction.
    op.drop_constraint(
        "ck_email_outbox_email_type",
        "email_outbox",
        type_="check",
    )

    # Restore the original restriction.
    op.create_check_constraint(
        "ck_email_outbox_email_type",
        "email_outbox",
        "email_type IN ('VERIFICATION', 'PASSWORD_RESET', 'EMAIL_CHANGE')",
    )