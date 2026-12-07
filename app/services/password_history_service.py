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


#save_current_password_to_history() saves the old password hash before changing it.
def save_current_password_to_history(
    db: Session,
    user: User,
) -> None:
    # Check whether the user has an existing application password.
    if user.password_hash is None:
        return  # Nothing to save for a Google-only user.

    # Create a history record using the user's current password hash.
    password_history = PasswordHistory(
        user_id=user.id,  # Store which user owns this password history record.
        password_hash=user.password_hash,  # Save the existing password hash.
    )

    # Add the history record to the current database transaction.
    db.add(password_history)

    # Insert the record without committing the transaction.
    db.flush()

    # Retrieve all password history records, newest first.
    password_history_records = db.query(PasswordHistory).filter(
        PasswordHistory.user_id == user.id  # Only retrieve this user's history.
    ).order_by(
        PasswordHistory.created_at.desc(),  # Sort by creation time, newest first.
        PasswordHistory.id.desc(),  # Use ID to resolve matching timestamps.
    ).all()

    # Keep only the three most recent previous password records.
    for old_record in password_history_records[3:]:
        db.delete(old_record)  # Mark older records for deletion.

    # Send the deletion changes to the database without committing.
    db.flush()
