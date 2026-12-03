# Purpose: This file contains reusable functions for checking password reuse
# and saving previous password hashes.

from sqlalchemy.orm import Session

from app.models.user import User
from app.models.password_history import PasswordHistory
from app.core.security import verify_password


class PasswordReuseError(ValueError):
    # Identify password reuse errors separately from other ValueErrors.
    pass


def validate_password_not_reused(
    db: Session,
    user: User,
    new_password: str,
) -> None:
    # Check whether the new password matches the user's current password.
    if verify_password(new_password, user.password_hash):
        raise PasswordReuseError(
            "New password must be different from your current password"
        )

    # Retrieve the user's three most recently used previous passwords.
    previous_passwords = db.query(PasswordHistory).filter(
        PasswordHistory.user_id == user.id
    ).order_by(
        PasswordHistory.created_at.desc(),
        PasswordHistory.id.desc(),
    ).limit(3).all()

    # Compare the new password against each previous password hash.
    for previous_password in previous_passwords:
        if verify_password(new_password, previous_password.password_hash):
            raise PasswordReuseError(
                "You cannot reuse any of your last three passwords"
            )


def save_current_password_to_history(
    db: Session,
    user: User,
) -> None:
    # Save the current password hash before the user's password is changed.
    password_history = PasswordHistory(
        user_id=user.id,
        password_hash=user.password_hash,
    )

    # Add the previous password to the current database transaction.
    db.add(password_history)

    # Flush so the new history record receives its database ID.
    db.flush()

    # Retrieve all password history records, newest first.
    password_history_records = db.query(PasswordHistory).filter(
        PasswordHistory.user_id == user.id
    ).order_by(
        PasswordHistory.created_at.desc(),
        PasswordHistory.id.desc(),
    ).all()

    # Delete records older than the latest three previous passwords.
    for old_record in password_history_records[3:]:
        db.delete(old_record)

    # Send the deletions to the database without committing the transaction.
    db.flush()