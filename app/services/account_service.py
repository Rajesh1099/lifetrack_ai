
# Purpose: This file contains account-related service functions.
# It handles profile-related operations such as changing a user's password and email.

import hashlib  # Create a secure hash of the submitted OTP.
import hmac  # Compare OTP hashes safely.

from datetime import datetime, timezone, timedelta  # Work with UTC dates and time limits.

from sqlalchemy import func, select, delete #- func: Existing database functions. select: Retrieve database records. delete: Delete database records using SQLAlchemy.
from sqlalchemy.exc import IntegrityError  # Handle database uniqueness conflicts.
from sqlalchemy.orm import Session  # Work with database sessions.

from app.core.config import settings  # Access the application's SECRET_KEY.
from app.core.security import hash_password, verify_password  # Hash and verify passwords.

from app.database.locks import lock_user_for_transaction  # Lock the user before account changes.

from app.models.user import User  # Access user records.
from app.models.refresh_token import RefreshToken  # Access refresh tokens.
from app.models.token_family import TokenFamily  # Access token families.
from app.models.email_outbox import EmailOutbox  # Access queued email jobs.
from app.models.email_change_token import EmailChangeToken  # Access email-change OTP records.
from app.models.account_deletion_audit import AccountDeletionAudit
from app.models.email_verification_otp import EmailVerificationOTP
from app.models.password_reset_token import PasswordResetToken
from app.models.password_history import PasswordHistory
from app.models.google_account import GoogleAccount
from app.models.account_deletion_otp import AccountDeletionOTP  # Import account-deletion OTP records.

from app.services.auth_service import revoke_all_user_sessions  # Revoke all active sessions.

from app.services.password_history_service import (
    validate_password_not_reused,  # Prevent reuse of recent passwords.
    save_current_password_to_history,  # Save the old password hash.
)


# Locking order:
# User -> RefreshToken rows ordered by ID -> TokenFamily rows ordered by family ID -> Commit.

def change_user_password(
    db: Session,
    user_id: int,
    current_password: str,
    new_password: str,
) -> None:
    # Get the current UTC time for session revocation.
    current_time = datetime.now(timezone.utc)

    try:
        # Step 1: Lock the user row first.
        lock_user_for_transaction(db, user_id)

        # Step 2: Fetch the latest user record after acquiring the lock.
        user = db.query(User).filter(
            User.id == user_id
        ).populate_existing().first()

        # Stop if the user record does not exist.
        if user is None:
            raise ValueError("User not found.")

        # Step 3: Check whether this account has an application password.
        if user.password_hash is None:
            raise ValueError(
                "This account uses Google sign-in. "
                "Use the email and login method replacement workflow to set a password."
            )

        # Step 4: Verify the supplied current password.
        if not verify_password(current_password, user.password_hash):
            raise ValueError("Current password is incorrect.")

        # Step 5: Lock active refresh tokens in ascending ID order.
        refresh_token_records = db.query(RefreshToken).filter(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        ).order_by(
            RefreshToken.id
        ).with_for_update().populate_existing().all()

        # Step 6: Lock active token families in ascending family ID order.
        token_families = db.query(TokenFamily).filter(
            TokenFamily.user_id == user_id,
            TokenFamily.revoked_at.is_(None),
        ).order_by(
            TokenFamily.family_id
        ).with_for_update().populate_existing().all()

        # Step 7: Prevent reuse of the current password or last three passwords.
        validate_password_not_reused(db, user, new_password)

        # Step 8: Save the existing password hash before replacing it.
        save_current_password_to_history(db, user)

        # Step 9: Hash the new password and update the user's record.
        user.password_hash = hash_password(new_password)

        # Step 10: Revoke all active sessions across devices.
        revoke_all_user_sessions(
            refresh_token_records,
            token_families,
            current_time,
        )

        # Step 11: Save the password update and session revocations together.
        db.commit()

    except Exception:
        # Undo all database changes if any operation fails.
        db.rollback()
        raise


def request_email_change(
    db: Session,
    user_id: int,
    new_email: str,
) -> dict:
    """
    Queue an OTP email for the requested new email address.

    This function does not change the user's registered email.
    The email is changed only after the OTP is successfully verified.
    """

    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    # Remove surrounding spaces and convert the email to lowercase.
    normalized_new_email = new_email.strip().lower()

    try:
        # Stop if the submitted email is empty after normalization.
        if not normalized_new_email:
            raise ValueError("Email address cannot be empty.")

        # Step 1: Lock and refresh the user's database record.
        user = db.query(User).filter(
            User.id == user_id
        ).with_for_update().populate_existing().first()

        # Stop if the user does not exist.
        if user is None:
            raise ValueError("User not found.")

        # Step 2: Prevent requesting the currently registered email.
        if user.email.lower() == normalized_new_email:
            raise ValueError("New email address is the same as the current email.")

        # Step 3: Check ownership without considering letter case.
        existing_user = db.query(User).filter(
            func.lower(User.email) == normalized_new_email,
            User.id != user_id,
        ).first()

        # Stop if another user already owns this email.
        if existing_user is not None:
            raise ValueError("This email address is already registered.")

        # Step 4: Enforce the 60-second cooldown for subsequent requests.
        if (
            user.email_change_last_requested_at is not None
            and user.email_change_last_requested_at
            > current_time - timedelta(seconds=60)
        ):
            raise ValueError(
                "Please wait 60 seconds before requesting another email-change OTP."
            )

        # Step 5: Check whether the 24-hour resend window has expired.
        if (
            user.email_change_resend_window_started_at is None
            or user.email_change_resend_window_started_at
            <= current_time - timedelta(hours=24)
        ):
            # Start a fresh 24-hour resend window.
            user.email_change_resend_window_started_at = current_time

            # Reset the resend count for the new window.
            user.email_change_resend_count = 0

        # Step 6: Count this request as a resend only after the initial request.
        if user.email_change_last_requested_at is not None:

            # Stop if five manual resends have already been used.
            if user.email_change_resend_count >= 5:
                raise ValueError(
                    "Maximum email-change resend attempts reached. "
                    "Please try again after 24 hours."
                )

            # Increase the manual resend count.
            user.email_change_resend_count += 1

        # Step 7: Prevent duplicate pending or processing email-change jobs.
        existing_email_job = db.query(EmailOutbox).filter(
            EmailOutbox.user_id == user.id,
            EmailOutbox.email_type == "EMAIL_CHANGE",
            EmailOutbox.status.in_(["PENDING", "PROCESSING"]),
        ).first()

        # Stop if another email-change job is already active.
        if existing_email_job is not None:
            raise ValueError(
                "An email-change OTP is already being processed. Please wait."
            )

        # Step 8: Create a new email-change email job using the normalized email.
        email_job = EmailOutbox(
            user_id=user.id,
            recipient=normalized_new_email,
            email_type="EMAIL_CHANGE",
        )

        # Add the email job to the database session.
        db.add(email_job)

        # Step 9: Record when this email-change request was made.
        user.email_change_last_requested_at = current_time

        # Step 10: Save the email job and resend tracking together.
        db.commit()

        # Return the success response.
        return {
            "message": "Email-change OTP queued successfully."
        }

    except Exception:
        # Undo all database changes if any operation fails.
        db.rollback()
        raise


def verify_email_change_otp(
    db: Session,
    user_id: int,
    otp: str,
) -> dict:
    """
    Verify the OTP sent to the user's new email address.

    If the OTP is valid, update the registered email and revoke all sessions.
    """

    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    # Store errors that must be raised after committing failed attempts.
    verification_error = None

    try:
        # Step 1: Lock the user row before changing account or session data.
        lock_user_for_transaction(db, user_id)

        # Step 2: Fetch the user after acquiring the lock.
        user = db.query(User).filter(
            User.id == user_id
        ).populate_existing().first()

        # Stop if the user does not exist.
        if user is None:
            raise ValueError("User not found.")

        # Step 3: Lock all active refresh tokens for this user.
        refresh_token_records = db.query(RefreshToken).filter(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        ).order_by(
            RefreshToken.id
        ).with_for_update().populate_existing().all()

        # Step 4: Lock all active token families for this user.
        token_families = db.query(TokenFamily).filter(
            TokenFamily.user_id == user_id,
            TokenFamily.revoked_at.is_(None),
        ).order_by(
            TokenFamily.family_id
        ).with_for_update().populate_existing().all()

        # Step 5: Find and lock the latest unused email-change OTP.
        email_change_token = db.query(EmailChangeToken).filter(
            EmailChangeToken.user_id == user_id,
            EmailChangeToken.used_at.is_(None),
        ).order_by(
            EmailChangeToken.created_at.desc(),
            EmailChangeToken.id.desc(),
        ).with_for_update().populate_existing().first()

        # Stop if there is no unused OTP.
        if email_change_token is None:
            raise ValueError(
                "No active email-change OTP found. Request a new OTP."
            )

        # Step 6: Check whether the OTP has expired.
        if email_change_token.expires_at <= current_time:

            # Mark the expired OTP as used.
            email_change_token.used_at = current_time

            # Save the expired OTP status.
            db.commit()

            # Prepare the error to raise after committing.
            verification_error = (
                "OTP has expired. Please request a new OTP."
            )

        # Step 7: Check whether the maximum incorrect attempts were reached.
        elif email_change_token.attempt_count >= 5:
            raise ValueError(
                "Maximum OTP attempts reached. Please request a new OTP."
            )

        else:
            # Step 8: Normalize the email stored with the OTP.
            normalized_new_email = email_change_token.new_email.strip().lower()

            # Step 9: Generate the HMAC-SHA256 hash of the submitted OTP.
            submitted_otp_hash = hmac.new(
                settings.SECRET_KEY.encode("utf-8"),
                otp.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()

            # Step 10: Compare the submitted hash with the stored hash.
            otp_is_valid = hmac.compare_digest(
                email_change_token.otp_hash,
                submitted_otp_hash,
            )

            # Handle an incorrect OTP.
            if not otp_is_valid:

                # Increase the incorrect attempt count.
                email_change_token.attempt_count += 1

                # Invalidate the OTP after the fifth incorrect attempt.
                if email_change_token.attempt_count >= 5:
                    email_change_token.used_at = current_time

                # Save the attempt count before returning an error.
                db.commit()

                # Prepare the error message.
                verification_error = "Invalid OTP."

            else:
                # Step 11: Check whether another user now owns the new email.
                existing_user = db.query(User).filter(
                    func.lower(User.email) == normalized_new_email,
                    User.id != user_id,
                ).first()

                # Stop if the new email is already registered.
                if existing_user is not None:
                    raise ValueError(
                        "This email address is already registered."
                    )

                # Step 12: Update the user's registered email address.
                user.email = normalized_new_email

                # Mark the successfully verified OTP as used.
                email_change_token.used_at = current_time

                # Step 13: Revoke all active sessions across devices.
                revoke_all_user_sessions(
                    refresh_token_records,
                    token_families,
                    current_time,
                )

                # Step 14: Save the email update and session revocation together.
                try:
                    # The database unique index is the final ownership check.
                    db.commit()

                except IntegrityError:
                    # Undo the entire transaction if the email is no longer unique.
                    db.rollback()

                    # Return a clear error instead of exposing a database exception.
                    raise ValueError(
                        "This email address is already registered."
                    ) from None

    except Exception:
        # Undo database changes if an operation fails.
        db.rollback()
        raise

    # Raise failed-verification errors after their changes are committed.
    if verification_error is not None:
        raise ValueError(verification_error)

    # Return success after the email has been changed.
    return {
        "message": "Email address changed successfully. Please log in again."
    }



'''
historical record containing only:
- Original user ID
- Email address
- Account creation date
- Deletion date
'''
def create_account_deletion_audit(
    db: Session,  # Receive the current database session.
    user: User,  # Receive the account whose deletion is being recorded.
) -> AccountDeletionAudit:
    # Capture the current UTC time as the account deletion time.
    deleted_at = datetime.now(timezone.utc)

    # Create a permanent audit record using only the agreed historical details.
    audit_record = AccountDeletionAudit(
        user_id=user.id,  # Preserve the original user ID.
        email=user.email,  # Preserve the email used by the deleted account.
        account_created_at=user.created_at,  # Preserve when the account was created.
        deleted_at=deleted_at,  # Record when deletion was requested and processed.
    )

    # Add the audit record to the current database transaction.
    db.add(audit_record)

    # Return the record; the caller controls when the transaction commits.
    return audit_record


'''
Account deletion must not race with another security operation. 
We’ll follow the locking order already established in your project:
1. User
2. RefreshToken rows, ordered by ID
3. TokenFamily rows, ordered by family ID
This helper only locks the session records. It does not delete anything yet.
'''
def lock_user_sessions_for_deletion(
    db: Session,  # Receive the current database session.
    user_id: int,  # Receive the ID of the account being deleted.
) -> None:
    # Lock all refresh-token records for this user in a consistent order.
    db.scalars(
        select(RefreshToken)
        .where(RefreshToken.user_id == user_id)
        .order_by(RefreshToken.id)
        .with_for_update()
    ).all()

    # Lock all token-family records for this user in a consistent order.
    db.scalars(
        select(TokenFamily)
        .where(TokenFamily.user_id == user_id)
        .order_by(TokenFamily.family_id)
        .with_for_update()
    ).all()
    
    
'''
Your database has several tables linked to a user. 
PostgreSQL will reject deletion of the User row if dependent records still reference it.
'''    
def delete_user_related_records(
    db: Session,  # Receive the current database session.
    user_id: int,  # Receive the ID of the account being deleted.
) -> None:
    # Delete queued emails so pending jobs cannot be sent after deletion.
    db.execute(
        delete(EmailOutbox).where(EmailOutbox.user_id == user_id)
    )
    
    db.execute(
    delete(AccountDeletionOTP).where(AccountDeletionOTP.user_id == user_id)
)  # Delete all account-deletion OTP records belonging to this user.

    # Delete email-verification OTP records.
    db.execute(
        delete(EmailVerificationOTP).where(EmailVerificationOTP.user_id == user_id)
    )

    # Delete password-reset OTP records.
    db.execute(
        delete(PasswordResetToken).where(PasswordResetToken.user_id == user_id)
    )

    # Delete the user's saved password history.
    db.execute(
        delete(PasswordHistory).where(PasswordHistory.user_id == user_id)
    )

    # Delete pending email-change verification records.
    db.execute(
        delete(EmailChangeToken).where(EmailChangeToken.user_id == user_id)
    )

    # Delete the Google account link, if one exists.
    db.execute(
        delete(GoogleAccount).where(GoogleAccount.user_id == user_id)
    )

    # Delete refresh tokens before deleting their token families.
    db.execute(
        delete(RefreshToken).where(RefreshToken.user_id == user_id)
    )

    # Delete token families belonging to this user.
    db.execute(
        delete(TokenFamily).where(TokenFamily.user_id == user_id)
    )


'''
Purpose: This function coordinates the deletion steps in one database transaction.

It will:
1. Create the permanent audit record.
2. Lock the user's active session records.
3. Delete all existing related records.
4. Delete the User record.
5. Commit everything together.
6. Roll back everything if any step fails.
'''
#User → RefreshToken → TokenFamily → operation-specific records.
def permanently_delete_user(
    db: Session,  # Receive the current database session.
    user_id: int,  # Receive the authenticated user's ID.
    otp: str,  # Receive the six-digit OTP submitted by the user.
    email: str,  # Receive the registered email entered for confirmation.
) -> None:
    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    # Store verification errors that must be raised after committing failed attempts.
    verification_error = None

    try:
        # Step 1: Lock the User row first.
        lock_user_for_transaction(db, user_id)

        # Fetch the latest User record after acquiring the lock.
        user = db.query(User).filter(
            User.id == user_id
        ).populate_existing().first()

        # Stop if the account no longer exists.
        if user is None:
            raise ValueError("User not found.")

        # Step 2: Normalize the submitted email address.
        normalized_email = email.strip().lower()

        # Compare the submitted email with the registered email.
        if user.email.strip().lower() != normalized_email:
            raise ValueError("Email address does not match the registered account.")

        # Step 3: Lock refresh tokens and token families.
        # Maintain the standard lock order: User -> RefreshToken -> TokenFamily.
        lock_user_sessions_for_deletion(db, user_id)

        # Step 4: Find and lock the latest unused account-deletion OTP.
        account_deletion_otp = db.query(AccountDeletionOTP).filter(
            AccountDeletionOTP.user_id == user_id,
            AccountDeletionOTP.used_at.is_(None),
        ).order_by(
            AccountDeletionOTP.created_at.desc(),
            AccountDeletionOTP.id.desc(),
        ).with_for_update().populate_existing().first()

        # Stop if no unused account-deletion OTP exists.
        if account_deletion_otp is None:
            raise ValueError(
                "No active account-deletion OTP found. Please request a new OTP."
            )

        # Step 5: Check whether the OTP has expired.
        if account_deletion_otp.expires_at <= current_time:

            # Invalidate the expired OTP.
            account_deletion_otp.used_at = current_time

            # Save the invalidation before returning the error.
            db.commit()

            # Prepare the expiry error.
            verification_error = "OTP has expired. Please request a new OTP."

        # Step 6: Check whether five incorrect attempts have already occurred.
        elif account_deletion_otp.attempt_count >= 5:
            raise ValueError(
                "Maximum OTP attempts reached. Please request a new OTP."
            )

        else:
            # Step 7: Generate the HMAC-SHA256 hash of the submitted OTP.
            submitted_otp_hash = hmac.new(
                settings.SECRET_KEY.encode("utf-8"),
                otp.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()

            # Compare the submitted hash with the stored OTP hash safely.
            otp_is_valid = hmac.compare_digest(
                account_deletion_otp.otp_hash,
                submitted_otp_hash,
            )

            # Handle an incorrect OTP.
            if not otp_is_valid:

                # Increase the incorrect attempt count.
                account_deletion_otp.attempt_count += 1

                # Invalidate the OTP after the fifth incorrect attempt.
                if account_deletion_otp.attempt_count >= 5:
                    account_deletion_otp.used_at = current_time

                # Save the failed attempt before returning an error.
                db.commit()

                # Prepare the verification error.
                verification_error = "Invalid OTP."

            else:
                # Step 8: Mark the successfully verified OTP as used.
                account_deletion_otp.used_at = current_time

                # Step 9: Create the permanent account-deletion audit record.
                create_account_deletion_audit(db, user)

                # Step 10: Delete all existing records linked to this user.
                delete_user_related_records(db, user_id)

                # Step 11: Delete the User database record.
                db.execute(
                    delete(User).where(User.id == user_id)
                )

                # Step 12: Commit OTP verification, audit creation,
                # and all account deletions in one transaction.
                db.commit()

    except Exception:
        # Undo database changes if any operation fails.
        db.rollback()

        # Pass the original error back to the caller.
        raise

    # Raise OTP verification errors after saving failed attempts.
    if verification_error is not None:
        raise ValueError(verification_error)
    

def request_account_deletion_otp(
    db: Session,  # Receive the database session.
    user_id: int,  # Receive the ID of the account requesting deletion.
) -> dict:
    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    try:
        # Step 1: Lock and refresh the user's database record.
        user = db.query(User).filter(
            User.id == user_id
        ).with_for_update().populate_existing().first()

        # Stop if the user does not exist.
        if user is None:
            raise ValueError("User not found.")

        # Do not allow inactive accounts to request deletion OTPs.
        if not user.is_active:
            raise ValueError("User account is inactive.")

        # Only verified email addresses can receive deletion OTPs.
        if not user.is_verified:
            raise ValueError("User email is not verified.")

        # Step 2: Enforce the 60-second resend cooldown.
        if (
            user.account_deletion_last_requested_at is not None
            and user.account_deletion_last_requested_at
            > current_time - timedelta(seconds=60)
        ):
            raise ValueError(
                "Please wait 60 seconds before requesting another account-deletion OTP."
            )

        # Step 3: Check whether the 24-hour resend window has expired.
        if (
            user.account_deletion_resend_window_started_at is None
            or user.account_deletion_resend_window_started_at
            <= current_time - timedelta(hours=24)
        ):
            # Start a fresh 24-hour resend window.
            user.account_deletion_resend_window_started_at = current_time

            # Reset the manual resend count.
            user.account_deletion_resend_count = 0

        # Step 4: Count subsequent requests as manual resends.
        if user.account_deletion_last_requested_at is not None:

            # Stop if five manual resends have already been used.
            if user.account_deletion_resend_count >= 5:
                raise ValueError(
                    "Maximum account-deletion OTP resend attempts reached. "
                    "Please try again after 24 hours."
                )

            # Increase the manual resend count.
            user.account_deletion_resend_count += 1

        # Step 5: Prevent duplicate pending or processing email jobs.
        existing_email_job = db.query(EmailOutbox).filter(
            EmailOutbox.user_id == user.id,
            EmailOutbox.email_type == "ACCOUNT_DELETION",
            EmailOutbox.status.in_(["PENDING", "PROCESSING"]),
        ).first()

        # Stop if another account-deletion email is already being processed.
        if existing_email_job is not None:
            raise ValueError(
                "An account-deletion OTP email is already being processed. "
                "Please wait."
            )

        # Step 6: Create an account-deletion email job.
        email_job = EmailOutbox(
            user_id=user.id,  # Associate the email job with the account owner.
            recipient=user.email,  # Always send to the registered email address.
            email_type="ACCOUNT_DELETION",  # Identify the email as an account-deletion OTP.
        )

        # Add the email job to the database session.
        db.add(email_job)

        # Step 7: Record when this OTP request was made.
        user.account_deletion_last_requested_at = current_time

        # Step 8: Save the email job and resend tracking together.
        db.commit()

        # Return a response without exposing the OTP.
        return {
            "message": "Account-deletion OTP email queued successfully."
        }

    except Exception:
        # Undo database changes if any operation fails.
        db.rollback()
        raise    
    
    
