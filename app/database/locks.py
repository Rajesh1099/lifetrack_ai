
"""
Purpose:
Provide reusable PostgreSQL transaction locks
for operations involving the same email address.
"""

from sqlalchemy import text
from sqlalchemy.orm import Session


def lock_email_for_transaction(
    db: Session,
    email: str,
) -> None:
    """
    Lock an email address until the current transaction ends.

    This prevents concurrent registration and Google login
    operations from creating duplicate accounts.
    """

    # Normalize the email so both flows generate the same lock key.
    normalized_email = email.strip().lower()

    # Acquire a PostgreSQL transaction-level advisory lock.
    # Requests using the same email must wait for this transaction.
    db.execute(
        text(
            """
            SELECT pg_advisory_xact_lock(
                hashtextextended(:email, 0)
            )
            """
        ),
        {"email": normalized_email},
    )
