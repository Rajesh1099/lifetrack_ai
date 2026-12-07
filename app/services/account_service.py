
# Purpose: This file contains account-related service functions.
# It handles operations such as changing a user's password and email.
#Profile changes, password changes and email changes.

import hashlib  # Create a secure hash of the submitted OTP.
import hmac  # Compare OTP hashes safely.
from app.core.config import settings  # Access the application's SECRET_KEY.

from datetime import datetime, timezone, timedelta
from app.services.auth_service import revoke_all_user_sessions

from sqlalchemy.orm import Session  # Work with the database.

from app.models.user import User  # Access user records.
from app.models.refresh_token import RefreshToken  # Access refresh tokens.
from app.models.token_family import TokenFamily  # Access token families.

from app.core.security import hash_password, verify_password  # Hash and verify passwords.

from app.services.password_history_service import (
    validate_password_not_reused,  # Prevent reuse of recent passwords.
    save_current_password_to_history,  # Save the old password hash.
)

from app.models.email_outbox import EmailOutbox
from app.models.email_change_token import EmailChangeToken


def change_user_password(
    db: Session,
    user_id: int,
    current_password: str,
    new_password: str,
) -> None:
    # Get the current UTC time for revoking sessions.
    current_time = datetime.now(timezone.utc)

    try:
        # Step 1: Lock all active refresh tokens belonging to this user.
        refresh_token_records = db.query(RefreshToken).filter(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        ).order_by(
            RefreshToken.id
        ).with_for_update().populate_existing().all()

        # Step 2: Lock all active token families belonging to this user.
        token_families = db.query(TokenFamily).filter(
            TokenFamily.user_id == user_id,
            TokenFamily.revoked_at.is_(None),
        ).order_by(
            TokenFamily.family_id
        ).with_for_update().populate_existing().all()

        # Step 3: Lock the user record before checking or changing the password.
        user = db.query(User).filter(
            User.id == user_id
        ).with_for_update().populate_existing().first()

        # Stop if the user record no longer exists.
        if user is None:
            raise ValueError("User not found.")

        
        # Step 4: Check whether this account has an application password.
        if user.password_hash is None:
            raise ValueError(
                "This account uses Google sign-in. "
                "Use the email and login method replacement workflow to set a password."
            )

        # Step 5: Verify the supplied current password.
        if not verify_password(current_password, user.password_hash):
            raise ValueError("Current password is incorrect.")


        # Step 6: Prevent reuse of the current password or last three passwords.
        validate_password_not_reused(db, user, new_password)

        # Step 7: Save the existing password hash before replacing it.
        save_current_password_to_history(db, user)

        # Step 8: Hash the new password and update the user's record.
        user.password_hash = hash_password(new_password)

        # Step 9: Revoke all active sessions using the reusable helper.
        revoke_all_user_sessions(
         refresh_token_records,
         token_families,
         current_time,
        )

        # Step 10: Save the password update and session revocations together.
        db.commit()

    except Exception:
        # Undo all database changes if any operation fails.
        db.rollback()
        raise



'''
1. Purpose of this function
This function handles the first stage of Change Email. It queues an OTP email but does not change the user's registered email address.

It will:
1. Lock the user's database record.
2. Check whether the new email is already registered.
3. Prevent requesting the same email.
4. Enforce the 60-second cooldown.
5. Enforce five resends per 24 hours.
6. Prevent duplicate pending email-change jobs.
7. Create an EMAIL_CHANGE job.
8. Commit the job and resend tracking together.
'''


def request_email_change(
    db: Session,
    user_id: int,
    new_email: str,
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

        # Step 2: Prevent requesting the currently registered email.
        if user.email.lower() == new_email.lower():
            raise ValueError("New email address is the same as the current email.")

        # Step 3: Check whether another user already owns this email.
        existing_user = db.query(User).filter(
            User.email == new_email,
            User.id != user_id,
        ).first()

        # Stop if the email is already registered.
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
                    "Maximum email-change resend attempts reached. Please try again after 24 hours."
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

        # Step 8: Create a new email-change email job.
        email_job = EmailOutbox(
            user_id=user.id,
            recipient=new_email,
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


'''
verify_email_change_otp() checks the OTP sent to the user's new email address.
If the OTP is valid, it updates the email address.

It will perform these steps:
1. Lock the user's active sessions and account records.
2. Find the latest unused email-change OTP.
3. Check whether the OTP has expired.
4. Reject the OTP if five incorrect attempts have already been made.
5. Compare the submitted OTP with its stored HMAC hash.
6. If incorrect, increment and commit the attempt count.
7. If correct, check that the new email is still available.
8. Update the user's email.
9. Mark the OTP as used.
10. Revoke all active sessions across devices.
11. Commit the email update and session revocation together.
'''
def verify_email_change_otp(
    db: Session,
    user_id: int,
    otp: str,
) -> dict:
    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    # Store an error that must be raised after committing failed attempts.
    verification_error = None

    try:
        # Step 1: Lock all active refresh tokens for this user.
        refresh_token_records = db.query(RefreshToken).filter(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        ).order_by(
            RefreshToken.id
        ).with_for_update().populate_existing().all()

        # Step 2: Lock all active token families for this user.
        token_families = db.query(TokenFamily).filter(
            TokenFamily.user_id == user_id,
            TokenFamily.revoked_at.is_(None),
        ).order_by(
            TokenFamily.family_id
        ).with_for_update().populate_existing().all()

        # Step 3: Lock the user record.
        user = db.query(User).filter(
            User.id == user_id
        ).with_for_update().populate_existing().first()

        # Stop if the user does not exist.
        if user is None:
            raise ValueError("User not found.")

        # Step 4: Find the latest unused email-change OTP.
        email_change_token = db.query(EmailChangeToken).filter(
            EmailChangeToken.user_id == user_id,
            EmailChangeToken.used_at.is_(None),
        ).order_by(
            EmailChangeToken.created_at.desc(),
            EmailChangeToken.id.desc(),
        ).with_for_update().first()

        # Stop if there is no unused OTP.
        if email_change_token is None:
            raise ValueError(
                "No active email-change OTP found. Request a new OTP."
            )

        # Step 5: Check whether the OTP has expired.
        if email_change_token.expires_at <= current_time:

            # Mark the expired OTP as used.
            email_change_token.used_at = current_time

            # Save the expired OTP status.
            db.commit()

            # Prepare the error to raise after committing.
            verification_error = (
                "OTP has expired. Please request a new OTP."
            )

        # Step 6: Check whether the maximum incorrect attempts were reached.
        elif email_change_token.attempt_count >= 5:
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

            # Step 8: Compare the submitted hash with the stored hash.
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
                # Step 9: Check whether another user now owns the new email.
                existing_user = db.query(User).filter(
                    User.email.ilike(email_change_token.new_email),
                    User.id != user_id,
                ).first()

                # Stop if the new email is already registered.
                if existing_user is not None:
                    raise ValueError(
                        "This email address is already registered."
                    )

                # Step 10: Update the user's registered email address.
                user.email = email_change_token.new_email

                # Mark the successfully verified OTP as used.
                email_change_token.used_at = current_time

                # Step 11: Revoke all active sessions across devices.
                revoke_all_user_sessions(
                    refresh_token_records,
                    token_families,
                    current_time,
                )

                # Step 12: Save the email update and session revocations together.
                db.commit()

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




