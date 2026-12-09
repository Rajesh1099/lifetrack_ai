# auth_service.py will handle registration, login, and authentication logic.
#Registration, login, token management, logout, password reset, etc.
'''
The flow is:
1. API layer: FastAPI calls get_db() and obtains a database session.
2. Service layer: auth_service.py receives that already-created session through db: Session.
3. Business logic: The service uses that session to query, insert, update or delete records in PostgreSQL.
4. After the request: FastAPI runs the cleanup in get_db() and closes the session.
'''
import hmac
from app.database.locks import lock_email_for_transaction
from app.database.locks import lock_user_for_transaction  # Lock the user before changing sessions.
from app.core.config import settings
from datetime import datetime, timedelta, timezone  # Provides timezone-aware time and deadline calculations
import logging  # Provides application logging
logger = logging.getLogger(__name__)  # Creates a logger for this service module

import uuid  # Generates unique login-session IDs
import hashlib  # Hashes JWT IDs before storing them
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError  # Handles database constraint violations
from sqlalchemy.orm import Session  # Provides the database session type

from app.models.token_family import TokenFamily  # Imports the login-session model
from app.models.revoked_access_token import RevokedAccessToken  # Imports revoked access-token model
from app.models.user import User  # Imports the User database model
from app.models.refresh_token import RefreshToken  # Imports the refresh-token database model
from app.models.email_outbox import EmailOutbox  # Imports the email outbox model
from app.models.password_reset_token import PasswordResetToken  # Access password-reset token records.

from app.services.password_history_service import (
    validate_password_not_reused,
    save_current_password_to_history,
)

from app.schemas.user import UserCreate  # Imports the registration request schema

from app.core.security import hash_password, verify_password  # Imports password hashing and verification functions
from app.core.tokens import (  # Imports login token functions
    decode_access_token_for_logout,
    create_access_token,
    create_refresh_token,
    hash_refresh_token,
)
import secrets  # Generates cryptographically secure random OTPs.

from app.models.email_verification_otp import EmailVerificationOTP  # Imports email-verification OTP records.


def get_user_by_email(db: Session, email: str) -> User | None:
    # Remove accidental spaces and convert the email to lowercase.
    normalized_email = email.strip().lower()

    # Find the user using a case-insensitive email comparison.
    return (
        db.query(User)
        .filter(func.lower(User.email) == normalized_email)
        .first()
    )




def register_user(db: Session, user_data: UserCreate) -> User:
    # Protect the complete registration database transaction.
    try:
        # Remove accidental spaces and convert the email to lowercase.
        normalized_email = str(user_data.email).strip().lower()

        # Acquire the transaction-level lock using the normalized email.
        # Google sign-in must acquire the same lock before checking the user.
        lock_email_for_transaction(db, normalized_email)

        # Find an existing account using a case-insensitive email comparison.
        existing_user = (
            db.query(User)
            .filter(func.lower(User.email) == normalized_email)
            .with_for_update()
            .populate_existing()
            .first()
        )

        # Check whether an account already exists.
        if existing_user:
            # Reject registration if the existing account is verified.
            if existing_user.is_verified:
                raise ValueError("Email already registered")

            # Reject registration if the verification window is still active.
            if (
                existing_user.verification_expires_at is not None
                and existing_user.verification_expires_at > datetime.now(timezone.utc)
            ):
                raise ValueError(
                    "Email already registered. Please verify your email or request a new verification link."
                )

            # Delete the expired, unverified account.
            db.delete(existing_user)

            # Execute the deletion without committing the transaction.
            db.flush()

        # Create the new user database object.
        new_user = User(
            email=normalized_email,  # Store the email in lowercase.
            first_name=user_data.first_name,  # Store the first name.
            last_name=user_data.last_name,  # Store the last name.
            password_hash=hash_password(user_data.password),  # Store only the hashed password.
            verification_expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),  # Set the 15-minute verification deadline.
            verification_email_last_requested_at=datetime.now(timezone.utc),  # Record the initial verification request time.
        )

        # Add the new user to the database session.
        db.add(new_user)

        # Insert the user into PostgreSQL without committing.
        db.flush()

        # Create an email delivery job for the new user.
        email_job = EmailOutbox(
            user_id=new_user.id,  # Associate the job with the new user.
            recipient=new_user.email,  # Set the recipient email address.
            email_type="VERIFICATION",  # Identify this as a verification email.
        )

        # Add the email job to the same database transaction.
        db.add(email_job)

        # Save the user and email job atomically.
        db.commit()

        # Reload the saved user from PostgreSQL.
        db.refresh(new_user)

        # Return the registered user.
        return new_user

    # Catch database constraint violations.
    except IntegrityError as exc:
        # Undo the failed database transaction.
        db.rollback()

        # Read the PostgreSQL constraint or index name.
        constraint_name = getattr(
            getattr(exc.orig, "diag", None),
            "constraint_name",
            None,
        )

        # Check whether the case-insensitive email unique index caused the error.
        if constraint_name == "uq_users_email_lower":
            # Return a controlled duplicate-email error.
            raise ValueError("Email already registered") from exc

        # Re-raise unrelated database integrity errors.
        raise

    # Handle unexpected failures.
    except Exception:
        # Undo all pending database changes.
        db.rollback()

        # Preserve the original exception.
        raise


def generate_email_verification_otp(
    db: Session,  # Receive the database session.
    user: User,  # Receive the user whose email must be verified.
) -> str:
    # Lock the user row to prevent simultaneous OTP generation.
    locked_user = (
        db.query(User)
        .filter(User.id == user.id)
        .with_for_update()
        .populate_existing()
        .first()
    )

    # Stop if the user no longer exists.
    if locked_user is None:
        raise ValueError("User not found")

    # Get the current UTC time after acquiring the user lock.
    current_time = datetime.now(timezone.utc)

    # Retrieve all previous unused email-verification OTP records.
    # Order them by ID to maintain a consistent locking order.
    previous_otps = (
        db.query(EmailVerificationOTP)
        .filter(
            EmailVerificationOTP.user_id == locked_user.id,
            EmailVerificationOTP.used_at.is_(None),
        )
        .order_by(EmailVerificationOTP.id)
        .with_for_update()
        .populate_existing()
        .all()
    )

    # Invalidate every previous unused email-verification OTP.
    for previous_otp in previous_otps:
        previous_otp.used_at = current_time

    # Generate a cryptographically secure six-digit OTP.
    raw_otp = f"{secrets.randbelow(1_000_000):06d}"

    # Create an HMAC-SHA256 hash using the application's secret key.
    otp_hash = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        raw_otp.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    # Set the OTP expiry to five minutes from now.
    expires_at = current_time + timedelta(minutes=5)

    # Create the new email-verification OTP database record.
    verification_otp_record = EmailVerificationOTP(
        otp_hash=otp_hash,
        user_id=locked_user.id,
        expires_at=expires_at,
        attempt_count=0,
    )

    # Add the OTP record to the database session.
    db.add(verification_otp_record)

    # Send the INSERT to PostgreSQL without committing yet.
    db.flush()

    # Return the original OTP for email delivery.
    return raw_otp


#Function purpose: resend_verification_email() checks whether a user 
# can request another verification email and queues the email job.

def resend_verification_email(db: Session, email: str) -> dict:
    # Protect the complete resend database transaction.
    try:
        # Remove accidental spaces and convert the email to lowercase.
        normalized_email = email.strip().lower()

        # Find the user using a case-insensitive email comparison.
        # Lock and refresh the user row to prevent concurrent resend operations.
        user = (
            db.query(User)
            .filter(func.lower(User.email) == normalized_email)
            .with_for_update()
            .populate_existing()
            .first()
        )

        # Stop if the user does not exist.
        if user is None:
            raise ValueError("User not found")

        # Stop if the email is already verified.
        if user.is_verified:
            raise ValueError("Email is already verified")

        # Get the current UTC time.
        current_time = datetime.now(timezone.utc)

        # Check whether the registration verification window is missing or expired.
        if (
            user.verification_expires_at is None
            or user.verification_expires_at <= current_time
        ):
            raise ValueError("Verification window expired. Please register again.")

        # Enforce the 60-second resend cooldown.
        if (
            user.verification_email_last_requested_at is not None
            and user.verification_email_last_requested_at
            > current_time - timedelta(seconds=60)
        ):
            raise ValueError(
                "Please wait 60 seconds before requesting another verification email."
            )

        # Enforce the maximum of five manual resends.
        if user.verification_resend_count >= 5:
            raise ValueError(
                "Maximum verification resend attempts reached. Please register again."
            )

        # Check whether an active verification email job already exists.
        existing_email_job = (
            db.query(EmailOutbox)
            .filter(
                EmailOutbox.user_id == user.id,
                EmailOutbox.email_type == "VERIFICATION",
                EmailOutbox.status.in_(["PENDING", "PROCESSING"]),
            )
            .first()
        )

        # Prevent creating another job while an existing job is active.
        if existing_email_job is not None:
            raise ValueError(
                "A verification email is already being processed. Please wait."
            )

        # Create a new verification email delivery job.
        email_job = EmailOutbox(
            user_id=user.id,  # Associate the job with the current user.
            recipient=user.email,  # Use the normalized email stored in the database.
            email_type="VERIFICATION",  # Identify this as a verification email.
        )

        # Add the email job to the database session.
        db.add(email_job)

        # Increase the manual resend count.
        user.verification_resend_count += 1

        # Record when this resend was requested.
        user.verification_email_last_requested_at = current_time

        # Save the email job and user updates atomically.
        db.commit()

        # Return the successful queue response.
        return {"message": "Verification email queued successfully"}

    # Handle errors during the resend operation.
    except Exception:
        # Undo all uncommitted database changes.
        db.rollback()

        # Preserve the original exception.
        raise


#Function purpose: verify_user_email() validates the 
# verification link and marks the user's email as verified.

def verify_user_email(db: Session, email: str, otp: str) -> str:
    # Protect the complete verification database transaction.
    try:
        # Remove accidental spaces and convert the email to lowercase.
        normalized_email = email.strip().lower()

        # Find and lock the user using a case-insensitive email comparison.
        user = (
            db.query(User)
            .filter(func.lower(User.email) == normalized_email)
            .with_for_update()
            .populate_existing()
            .first()
        )

        # Stop if the submitted email does not belong to an account.
        if user is None:
            raise ValueError("User not found")

        # Release the transaction if the account is already verified.
        if user.is_verified:
            db.rollback()
            return "Email is already verified"

        # Get the current UTC time for expiry comparisons.
        current_time = datetime.now(timezone.utc)

        # Check whether the registration verification deadline is missing or expired.
        if (
            user.verification_expires_at is None
            or user.verification_expires_at <= current_time
        ):
            raise ValueError("Verification window expired. Please register again.")

        # Find and lock the latest unused OTP belonging to this user.
        verification_otp = (
            db.query(EmailVerificationOTP)
            .filter(
                EmailVerificationOTP.user_id == user.id,
                EmailVerificationOTP.used_at.is_(None),
            )
            .order_by(EmailVerificationOTP.id.desc())
            .with_for_update()
            .populate_existing()
            .first()
        )

        # Reject the request if no unused verification OTP exists.
        if verification_otp is None:
            raise ValueError(
                "No valid verification OTP found. Please request a new one."
            )

        # Check whether the OTP has expired.
        if verification_otp.expires_at <= current_time:
            # Mark the expired OTP as used.
            verification_otp.used_at = current_time

            # Save the OTP invalidation.
            db.commit()

            # Reject the expired OTP.
            raise ValueError(
                "Verification OTP has expired. Please request a new one."
            )

        # Check whether the OTP has already reached the maximum attempts.
        if verification_otp.attempt_count >= 5:
            # Invalidate the OTP after the maximum attempts.
            verification_otp.used_at = current_time

            # Save the OTP invalidation.
            db.commit()

            # Reject further attempts.
            raise ValueError(
                "Maximum OTP attempts exceeded. Please request a new one."
            )

        # Generate the HMAC-SHA256 hash of the submitted OTP.
        submitted_otp_hash = hmac.new(
            settings.SECRET_KEY.encode("utf-8"),
            otp.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        # Compare the submitted OTP hash with the stored hash securely.
        if not hmac.compare_digest(
            verification_otp.otp_hash,
            submitted_otp_hash,
        ):
            # Increase the failed-attempt counter.
            verification_otp.attempt_count += 1

            # Invalidate the OTP when the fifth attempt is incorrect.
            if verification_otp.attempt_count >= 5:
                verification_otp.used_at = current_time

            # Save the failed attempt so it cannot be avoided by retrying.
            db.commit()

            # Reject the OTP after the maximum number of attempts.
            if verification_otp.attempt_count >= 5:
                raise ValueError(
                    "Maximum OTP attempts exceeded. Please request a new one."
                )

            # Reject an incorrect OTP.
            raise ValueError("Invalid verification OTP.")

        # Mark the OTP as used so it cannot be reused.
        verification_otp.used_at = current_time

        # Activate the user's account after successful verification.
        user.is_verified = True

        # Remove the original registration verification deadline.
        user.verification_expires_at = None

        # Save the verified account and used OTP in one transaction.
        db.commit()

        # Reload the updated user record from PostgreSQL.
        db.refresh(user)

        # Return the successful verification message.
        return "Email verified successfully"

    # Handle any error during the verification operation.
    except Exception:
        # Roll back any uncommitted database changes.
        # This is harmless if a previous commit already succeeded.
        db.rollback()

        # Preserve the original exception.
        raise


#User lock → TokenFamily INSERT → RefreshToken INSERT → Commit
def create_user_session(db: Session, user_id: int) -> dict:
    """
Create a LifeTrack AI login session for an authenticated user.

This function creates the token family, access token, and refresh token.
The calling function is responsible for committing or rolling back.
"""

    # STEP 1: Get the current time in UTC.
    now = datetime.now(timezone.utc)

    # STEP 2: Generate a unique ID for this login session.
    family_id = str(uuid.uuid4())

    # STEP 3: Set the maximum lifetime of this session to 30 days.
    family_expires_at = now + timedelta(days=30)

    # STEP 4: Create the login-session database object.
    token_family = TokenFamily(
        family_id=family_id,  # Unique identifier for this session.
        user_id=user_id,  # User who owns this session.
        created_at=now,  # Time when the session started.
        expires_at=family_expires_at,  # Maximum session expiry.
    )

    # STEP 5: Add the session record to the database transaction.
    db.add(token_family)

    # STEP 6: Execute the pending INSERT without permanently committing.
    db.flush()

    # STEP 7: Generate the LifeTrack AI access token.
    # Also receive its associated JTI hash and expiry time.
    access_token, access_token_id_hash, access_token_expires_at = create_access_token(
        user_id,
        family_id,
    )

    # STEP 8: Generate and store the associated refresh-token record.
    refresh_token = save_refresh_token(
        db,  # Current database session.
        user_id,  # User who owns the token.
        family_id,  # Login session associated with the token.
        access_token_id_hash,  # Hash of the access token's JTI.
        access_token_expires_at,  # Access token expiry time.
        family_expires_at,  # Maximum session expiry.
    )

    # STEP 9: Return the original tokens to the calling function.
    return {
        "access_token": access_token,  # Token used for protected APIs.
        "refresh_token": refresh_token,  # Token used to obtain new tokens.
        "token_type": "bearer",  # Authentication scheme.
    }


    
'''
Validate user credentials and account status.
Create a TokenFamily record with a unique family_id and 30-day expiry.
Generate an access token using the user's ID and family_id.
Receive the access token and its jti hash.
Generate a refresh token and store its hash, family_id, and associated access-token jti hash.
Return the original access and refresh tokens to the client.
'''

def login_user(db: Session, email: str, password: str) -> dict:
    # Protect the complete login database transaction.
    try:
        # Find the user using the normalized email lookup helper.
        user = get_user_by_email(db, email)

        # Reject the login if the email does not exist.
        if not user:
            raise ValueError("Invalid email or password")

        # Check whether the account has an application password.
        if user.password_hash is None:
            raise ValueError(
                "This account uses Google sign-in. Please continue with Google."
            )

        # Verify the submitted password against the current password hash.
        if not verify_password(password, user.password_hash):
            raise ValueError("Invalid email or password")

        # Check whether the user's email has been verified.
        if not user.is_verified:
            raise ValueError("Please verify your email before logging in")

        # Check whether the account is active.
        if not user.is_active:
            raise ValueError("Your account is inactive")

        # Lock and refresh the user row before creating a login session.
        locked_user = (
            db.query(User)
            .filter(User.id == user.id)
            .with_for_update()
            .populate_existing()
            .first()
        )

        # Reject the login if the user record no longer exists.
        if locked_user is None:
            raise ValueError("User not found")

        # Recheck whether the account still has an application password.
        if locked_user.password_hash is None:
            raise ValueError(
                "This account uses Google sign-in. Please continue with Google."
            )

        # Verify the password again using the latest database record.
        if not verify_password(password, locked_user.password_hash):
            raise ValueError("Invalid email or password")

        # Recheck email verification after acquiring the user lock.
        if not locked_user.is_verified:
            raise ValueError("Please verify your email before logging in")

        # Recheck account status after acquiring the user lock.
        if not locked_user.is_active:
            raise ValueError("Your account is inactive")

        # Create the login session while holding the user row lock.
        # This generates the access token and refresh token.
        session_tokens = create_user_session(db, locked_user.id)

        # Save the session and refresh-token records.
        db.commit()

        # Return the generated tokens to the client.
        return session_tokens

    # Handle errors during the login operation.
    except Exception:
        # Undo unfinished database changes and release database locks.
        db.rollback()

        # Preserve the original exception.
        raise


def save_refresh_token(
    db: Session,  # Database session.
    user_id: int,  # User who owns the token.
    family_id: str,  # Login session ID.
    access_token_id_hash: str,  # Hashed jti of the associated access token.
    access_token_expires_at: datetime,  # Expiry of the associated access token.
    family_expires_at: datetime,  # Maximum lifetime of the session.
) -> str:
    now = datetime.now(timezone.utc)  # Gets the current UTC time.

    if family_expires_at <= now:  # Checks whether the login session has already expired.
        raise ValueError("Session has expired")  # Prevents creating a refresh token for an expired session.

    refresh_token = create_refresh_token()  # Generates a secure random refresh token.
    token_hash = hash_refresh_token(refresh_token)  # Hashes the refresh token for storage.
    expires_at = min(now + timedelta(days=7), family_expires_at)  # Enforces both expiry limits.

    db_token = RefreshToken(  # Creates the refresh-token database record.
        token_hash=token_hash,  # Stores the hashed refresh token.
        user_id=user_id,  # Associates the token with its user.
        family_id=family_id,  # Associates the token with its login session.
        access_token_id_hash=access_token_id_hash,  # Stores the associated access-token ID hash.
        access_token_expires_at=access_token_expires_at,  # Stores the associated access-token expiry.
        expires_at=expires_at,  # Stores the refresh-token expiry.
    )

    db.add(db_token)  # Adds the record to the current database transaction.

    return refresh_token  # Returns the original token to the client.


#handles database retrieval and row locking.

def get_refresh_token_record(db: Session, raw_token: str) -> RefreshToken:
    # Hash the raw refresh token to match the stored database hash.
    token_hash = hash_refresh_token(raw_token)

    # Find the matching refresh-token record without acquiring a row lock.
    stored_token = db.query(RefreshToken).filter(
        RefreshToken.token_hash == token_hash
    ).first()

    # Reject unknown refresh tokens.
    if stored_token is None:
        raise ValueError("Invalid refresh token")

    # Return the record, including revoked records.
    # The caller must acquire the User lock before locking this token.
    return stored_token



#User → RefreshToken → TokenFamily → Commit

def refresh_tokens(db: Session, raw_token: str) -> dict:
    try:
        # Step 1: Find the token without locking it.
        # We need its user ID before acquiring database locks.
        token_reference = get_refresh_token_record(db, raw_token)

        # Remember the user ID before acquiring locks.
        user_id = token_reference.user_id

        # Get the current UTC time for expiry and revocation checks.
        current_time = datetime.now(timezone.utc)

        # Step 2: Lock the user before locking session records.
        lock_user_for_transaction(db, user_id)

        # Step 3: Fetch the latest user record after acquiring the lock.
        user = db.query(User).filter(
            User.id == user_id
        ).populate_existing().first()

        # Reject tokens belonging to a deleted account.
        if user is None:
            raise ValueError("User account not found")

        # Reject refresh requests from inactive users.
        if not user.is_active:
            raise ValueError("Your account is inactive")

        # Step 4: Re-fetch and lock the submitted refresh-token row.
        # This ensures we validate its latest database state.
        old_token = db.query(RefreshToken).filter(
            RefreshToken.token_hash == hash_refresh_token(raw_token)
        ).with_for_update().populate_existing().first()

        # Reject the request if the token disappeared before locking.
        if old_token is None:
            raise ValueError("Invalid refresh token")

        # Verify that the locked token still belongs to the identified user.
        if old_token.user_id != user_id:
            raise ValueError("Invalid refresh token")

        # Step 5: Lock the associated token family.
        token_family = db.query(TokenFamily).filter(
            TokenFamily.family_id == old_token.family_id
        ).with_for_update().populate_existing().first()

        # Reject tokens whose associated session does not exist.
        if token_family is None:
            raise ValueError("Token family not found")

        # Verify that the session belongs to the refresh-token owner.
        if token_family.user_id != old_token.user_id:
            raise ValueError("Token family user mismatch")

        # Check whether this refresh token was already used or revoked.
        if old_token.revoked_at is not None:
            # Revoke the entire session if it is still active.
            if token_family.revoked_at is None:
                token_family.revoked_at = current_time

                # Persist the session revocation before returning the error.
                db.commit()

            # Reject the reused refresh token.
            raise ValueError("Refresh token reuse detected. Session revoked")

        # Reject tokens belonging to an already revoked session.
        if token_family.revoked_at is not None:
            raise ValueError("Token family has been revoked")

        # Check the fixed 30-day session expiry.
        if token_family.expires_at <= current_time:
            # Mark the expired session as revoked.
            token_family.revoked_at = current_time

            # Persist the session revocation.
            db.commit()

            # Require a fresh login.
            raise ValueError("Token family has expired. Please log in again")

        # Check whether the seven-day refresh-token expiry has passed.
        if old_token.expires_at <= current_time:
            raise ValueError("Refresh token has expired. Please log in again")

        # Generate a new access token for the same user and login session.
        access_token, access_token_id_hash, access_token_expires_at = create_access_token(
            user_id,
            old_token.family_id,
        )

        # Generate a new secure refresh token.
        new_refresh_token = create_refresh_token()

        # Hash the new refresh token before storing it.
        new_token_hash = hash_refresh_token(new_refresh_token)

        # Revoke the previous refresh token.
        old_token.revoked_at = current_time

        # Create a record to revoke the previous access token.
        revoked_access_token = RevokedAccessToken(
            token_id_hash=old_token.access_token_id_hash,
            expires_at=old_token.access_token_expires_at,
            revoked_at=current_time,
        )

        # Add the previous access-token revocation record.
        db.add(revoked_access_token)

        # Create the replacement refresh-token database record.
        replacement_token = RefreshToken(
            token_hash=new_token_hash,
            user_id=user_id,
            family_id=old_token.family_id,
            access_token_id_hash=access_token_id_hash,
            access_token_expires_at=access_token_expires_at,
            expires_at=min(
                current_time + timedelta(days=7),
                token_family.expires_at,
            ),
        )

        # Add the replacement refresh-token record.
        db.add(replacement_token)

        # Save all rotation and revocation changes atomically.
        db.commit()

        # Return the newly generated tokens.
        return {
            "access_token": access_token,
            "refresh_token": new_refresh_token,
            "token_type": "bearer",
        }

    except Exception:
        # Undo uncommitted database changes if anything fails.
        db.rollback()

        # Pass the original error to the API layer.
        raise



def logout_user(db: Session, raw_token: str, access_token: str) -> dict:
    try:
        # Step 1: Find the refresh-token record without locking it.
        # We need its user ID before acquiring database locks.
        token_reference = get_refresh_token_record(db, raw_token)

        # Step 2: Validate the access-token signature and claims.
        # Expired access tokens are allowed during logout.
        payload = decode_access_token_for_logout(access_token)

        # Check whether both tokens belong to the same user.
        if int(payload["sub"]) != token_reference.user_id:
            raise ValueError("Access and refresh tokens belong to different users")

        # Check whether both tokens belong to the same login session.
        if payload["family_id"] != token_reference.family_id:
            raise ValueError("Access and refresh tokens belong to different sessions")

        # Extract the unique ID of the access token.
        token_id = payload["jti"]

        # Hash the access-token ID before comparing it with the database value.
        token_id_hash = hashlib.sha256(token_id.encode()).hexdigest()

        # Check whether this access token is paired with the submitted refresh token.
        if token_id_hash != token_reference.access_token_id_hash:
            raise ValueError("Access and refresh tokens are not a matching pair")

        # Remember the user ID before acquiring database locks.
        user_id = token_reference.user_id

        # Get the current UTC time for expiry and revocation checks.
        current_time = datetime.now(timezone.utc)

        # Step 3: Lock the user before locking session records.
        lock_user_for_transaction(db, user_id)

        # Fetch the latest user record after acquiring the lock.
        user = db.query(User).filter(
            User.id == user_id
        ).populate_existing().first()

        # Reject tokens belonging to a deleted account.
        if user is None:
            raise ValueError("User account not found")

        # Step 4: Re-fetch and lock the submitted refresh-token row.
        stored_token = db.query(RefreshToken).filter(
            RefreshToken.token_hash == hash_refresh_token(raw_token)
        ).with_for_update().populate_existing().first()

        # Reject the request if the token no longer exists.
        if stored_token is None:
            raise ValueError("Invalid refresh token")

        # Verify that the locked token still belongs to the identified user.
        if stored_token.user_id != user_id:
            raise ValueError("Invalid refresh token")

        # Recheck that the locked refresh token matches the submitted access token.
        if stored_token.family_id != payload["family_id"]:
            raise ValueError("Access and refresh tokens belong to different sessions")

        if stored_token.access_token_id_hash != token_id_hash:
            raise ValueError("Access and refresh tokens are not a matching pair")

        # Reject a refresh token that has already been revoked.
        if stored_token.revoked_at is not None:
            raise ValueError("Refresh token has been revoked")

        # Reject an expired refresh token.
        if stored_token.expires_at <= current_time:
            raise ValueError("Refresh token has expired")

        # Step 5: Lock the associated token family.
        token_family = db.query(TokenFamily).filter(
            TokenFamily.family_id == stored_token.family_id
        ).with_for_update().populate_existing().first()

        # Check whether the associated login session exists.
        if token_family is None:
            raise ValueError("Token family not found")

        # Verify that the session belongs to the refresh-token owner.
        if token_family.user_id != stored_token.user_id:
            raise ValueError("Token family user mismatch")

        # Reject a session that was already revoked.
        if token_family.revoked_at is not None:
            raise ValueError("This session has already been logged out")

        # Reject a session whose absolute 30-day lifetime has expired.
        if token_family.expires_at <= current_time:
            raise ValueError("Token family has expired. Please log in again")

        # Convert the access-token expiry timestamp into a UTC datetime.
        expires_at = datetime.fromtimestamp(payload["exp"], timezone.utc)

        # Create the access-token revocation record.
        revoked_token = RevokedAccessToken(
            token_id_hash=token_id_hash,
            expires_at=expires_at,
            revoked_at=current_time,
        )

        # Mark the submitted refresh token as revoked.
        stored_token.revoked_at = current_time

        # Revoke the entire login session on this device.
        token_family.revoked_at = current_time

        # Add the access-token revocation record.
        db.add(revoked_token)

        # Save all logout changes in one database transaction.
        db.commit()

        # Confirm successful logout.
        return {"message": "Successfully logged out"}

    except Exception:
        # Revert uncommitted database changes if anything fails.
        db.rollback()

        # Pass the original error to the API layer.
        raise


#This helper does not create a new session or token. It invalidates existing sessions.
def revoke_all_user_sessions(
    refresh_token_records: list[RefreshToken],
    token_families: list[TokenFamily],
    current_time: datetime,
) -> None:
    # Revoke every active refresh token.
    for refresh_token in refresh_token_records:
        refresh_token.revoked_at = current_time

    # Revoke every active token family.
    for token_family in token_families:
        token_family.revoked_at = current_time
        


#User → RefreshToken → TokenFamily → Commit
def logout_all_devices(db: Session, user_id: int) -> dict:
    try:
        # Get the current UTC time for revoking sessions.
        current_time = datetime.now(timezone.utc)

        # Step 1: Lock the user row before changing session records.
        lock_user_for_transaction(db, user_id)

        # Step 2: Fetch the user after acquiring the lock.
        user = db.query(User).filter(
            User.id == user_id
        ).populate_existing().first()

        # Stop if the user record does not exist.
        if user is None:
            raise ValueError("User not found")

        # Step 3: Lock all active refresh tokens belonging to this user.
        refresh_token_records = db.query(RefreshToken).filter(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        ).order_by(
            RefreshToken.id
        ).with_for_update().populate_existing().all()

        # Step 4: Lock all active token families belonging to this user.
        token_families = db.query(TokenFamily).filter(
            TokenFamily.user_id == user_id,
            TokenFamily.revoked_at.is_(None),
        ).order_by(
            TokenFamily.family_id
        ).with_for_update().populate_existing().all()

        # Step 5: Reuse the common session-revocation function.
        revoke_all_user_sessions(
            refresh_token_records,
            token_families,
            current_time,
        )

        # Step 6: Save all session revocations together.
        db.commit()

        return {"message": "Successfully logged out from all devices"}

    except Exception:
        # Undo database changes if anything fails.
        db.rollback()
        raise


#Function purpose: Handle a user's password-reset request.
'''It will:
1. Receive the email address.
2. Search for the user in PostgreSQL.
3. If the account exists, create a PASSWORD_RESET email job.
4. Commit the job so the dispatcher can publish it to Redis.
5. Return the same generic response whether the account exists or not. '''


def forgot_password(db: Session, email: str) -> str:
    # Use the same response for every password-reset request.
    generic_response = (
        "If an account exists, password-reset instructions will be sent "
        "to its registered email address."
    )

    # Protect the complete password-reset request transaction.
    try:
        # Find the account using the normalized, case-insensitive email helper.
        user = get_user_by_email(db, email)

        # Return the generic response if the account does not exist.
        if user is None:
            # Release the database transaction.
            db.rollback()
            return generic_response

        # Lock the user row before checking mutable account state.
        locked_user = (
            db.query(User)
            .filter(User.id == user.id)
            .with_for_update()
            .populate_existing()
            .first()
        )

        # Return the generic response if the account disappeared.
        if locked_user is None:
            # Release the database transaction.
            db.rollback()
            return generic_response

        # Check account eligibility after acquiring the user lock.
        if (
            not locked_user.is_active
            or not locked_user.is_verified
            or locked_user.password_hash is None
        ):
            # Release the database transaction.
            db.rollback()
            return generic_response

        # Get the current UTC time.
        current_time = datetime.now(timezone.utc)

        # Calculate the beginning of the rolling 24-hour window.
        window_start = current_time - timedelta(hours=24)

        # Count password-reset requests created within the last 24 hours.
        recent_request_count = (
            db.query(EmailOutbox)
            .filter(
                EmailOutbox.user_id == locked_user.id,
                EmailOutbox.email_type == "PASSWORD_RESET",
                EmailOutbox.created_at >= window_start,
            )
            .count()
        )

        # Find the latest password-reset request within the same window.
        latest_request = (
            db.query(EmailOutbox)
            .filter(
                EmailOutbox.user_id == locked_user.id,
                EmailOutbox.email_type == "PASSWORD_RESET",
                EmailOutbox.created_at >= window_start,
            )
            .order_by(
                EmailOutbox.created_at.desc(),
                EmailOutbox.id.desc(),
            )
            .first()
        )

        # Enforce the 60-second cooldown.
        if latest_request is not None:
            # Calculate how many seconds have passed since the latest request.
            elapsed_seconds = (
                current_time - latest_request.created_at
            ).total_seconds()

            # Return the generic response if the cooldown is still active.
            if elapsed_seconds < 60:
                # Release the database transaction.
                db.rollback()
                return generic_response

        # Enforce the maximum of five requests within 24 hours.
        if recent_request_count >= 5:
            # Release the database transaction.
            db.rollback()
            return generic_response

        # Create a password-reset email delivery job.
        email_job = EmailOutbox(
            user_id=locked_user.id,  # Associate the job with the locked user.
            recipient=locked_user.email,  # Use the registered email address.
            email_type="PASSWORD_RESET",  # Identify this as a password-reset email.
        )

        # Add the email job to the database session.
        db.add(email_job)

        # Save the email job so the dispatcher can publish it to Redis.
        db.commit()

        # Return the same generic response used for all other outcomes.
        return generic_response

    # Handle unexpected errors during the password-reset request.
    except Exception:
        # Undo unfinished database changes and release database locks.
        db.rollback()

        # Preserve the original exception.
        raise


#Purpose of this function: Validate the reset link, change the user's password, 
# invalidate all outstanding reset links, and log the user out from every device.

def reset_password(
    db: Session,
    email: str,
    otp: str,
    new_password: str,
) -> None:
    # Protect the complete password-reset transaction.
    try:
        # Remove accidental spaces and convert the email to lowercase.
        normalized_email = email.strip().lower()

        # Find the user using a case-insensitive email comparison.
        user_reference = (
            db.query(User)
            .filter(func.lower(User.email) == normalized_email)
            .first()
        )

        # Reject the request if the account does not exist.
        if user_reference is None:
            raise ValueError("Invalid or expired password reset OTP")

        # Remember the user ID before acquiring database locks.
        user_id = user_reference.id

        # Step 1: Lock the user before locking session records.
        lock_user_for_transaction(db, user_id)

        # Step 2: Fetch the latest user record after acquiring the lock.
        user = (
            db.query(User)
            .filter(User.id == user_id)
            .populate_existing()
            .first()
        )

        # Reject unavailable accounts without revealing their status.
        if (
            user is None
            or not user.is_active
            or not user.is_verified
            or user.password_hash is None
        ):
            raise ValueError("Invalid or expired password reset OTP")

        # Step 3: Lock active refresh tokens in ascending ID order.
        refresh_token_records = (
            db.query(RefreshToken)
            .filter(
                RefreshToken.user_id == user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .order_by(RefreshToken.id)
            .with_for_update()
            .populate_existing()
            .all()
        )

        # Step 4: Lock active token families in family ID order.
        token_families = (
            db.query(TokenFamily)
            .filter(
                TokenFamily.user_id == user_id,
                TokenFamily.revoked_at.is_(None),
            )
            .order_by(TokenFamily.family_id)
            .with_for_update()
            .populate_existing()
            .all()
        )

        # Step 5: Lock all unused password-reset OTP records in ID order.
        reset_tokens = (
            db.query(PasswordResetToken)
            .filter(
                PasswordResetToken.user_id == user_id,
                PasswordResetToken.used_at.is_(None),
            )
            .order_by(PasswordResetToken.id)
            .with_for_update()
            .populate_existing()
            .all()
        )

        # Get the latest unused OTP record.
        reset_token = reset_tokens[-1] if reset_tokens else None

        # Reject the request if no unused OTP exists.
        if reset_token is None:
            raise ValueError("Invalid or expired password reset OTP")

        # Get the current UTC time.
        current_time = datetime.now(timezone.utc)

        # Reject an expired OTP.
        if reset_token.expires_at <= current_time:
            raise ValueError("Invalid or expired password reset OTP")

        # Reject an OTP that has already reached its attempt limit.
        if reset_token.attempt_count >= 5:
            raise ValueError("Invalid or expired password reset OTP")

        # Generate the HMAC-SHA256 hash of the submitted OTP.
        submitted_otp_hash = hmac.new(
            settings.SECRET_KEY.encode("utf-8"),
            otp.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        # Compare the submitted OTP hash with the stored hash securely.
        if not hmac.compare_digest(
            submitted_otp_hash,
            reset_token.otp_hash,
        ):
            # Increase the failed-attempt count.
            reset_token.attempt_count += 1

            # Invalidate the OTP after five incorrect attempts.
            if reset_token.attempt_count >= 5:
                reset_token.used_at = current_time

            # Save the failed attempt so rollback cannot undo the counter.
            db.commit()

            # Reject the incorrect OTP.
            raise ValueError("Invalid or expired password reset OTP")

        # Reject the new password if it matches the current or previous three passwords.
        validate_password_not_reused(db, user, new_password)

        # Save the current password hash before replacing it.
        save_current_password_to_history(db, user)

        # Store the newly hashed password.
        user.password_hash = hash_password(new_password)

        # Mark every unused password-reset OTP for this user as used.
        for token_record in reset_tokens:
            token_record.used_at = current_time

        # Revoke every active refresh token for this user.
        for refresh_token in refresh_token_records:
            refresh_token.revoked_at = current_time

        # Revoke every active token family, invalidating existing access tokens.
        for token_family in token_families:
            token_family.revoked_at = current_time

        # Save the password change and all session revocations atomically.
        db.commit()

    # Handle errors during the password-reset operation.
    except Exception:
        # Undo unfinished database changes and release database locks.
        db.rollback()

        # Preserve the original exception.
        raise

   

      
    
     
     



    
    