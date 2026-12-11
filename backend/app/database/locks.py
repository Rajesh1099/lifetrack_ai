'''
Purpose of this file: Provide reusable PostgreSQL locks to prevent 
concurrent transactions from interfering with operations 
involving the same email address or user account.
'''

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



'''
Purpose of the new function: Lock a user's database row 
until the current transaction commits or rolls back. All operations that create, 
revoke, or modify sessions will acquire this lock first.
'''

def lock_user_for_transaction(
    db: Session,
    user_id: int,
) -> None:
    """
    Lock a user row until the current transaction ends.

    This ensures account and session operations for the same
    user execute one at a time.

    Raises:
        LookupError: If the requested user does not exist.
    """

    # Acquire an exclusive PostgreSQL row lock for this user.
    result = db.execute(
        text(
            """
            SELECT id
            FROM users
            WHERE id = :user_id
            FOR UPDATE
            """
        ),
        {"user_id": user_id},
    )

    # Check whether PostgreSQL found and locked the requested user.
    if result.scalar_one_or_none() is None:
        raise LookupError(f"User with ID {user_id} does not exist.")