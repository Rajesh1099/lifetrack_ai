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

def get_user_by_email(db: Session, email: str) -> User | None:  # Receives the database session and email.
    return db.query(User).filter(User.email == email).first()  # Finds and returns the matching user.


def register_user(db: Session, user_data: UserCreate) -> User:  # Handle user registration.
    try:  # Protect the complete registration database transaction.

        # Normalize the email before using it in database operations.
        normalized_email = str(user_data.email).strip().lower()

        # Acquire the transaction-level lock using the normalized email.
        # Google sign-in must acquire the same lock before checking the user.
        lock_email_for_transaction(db, normalized_email)
        
        # Find an existing account using the normalized email.
        existing_user = db.query(User).filter(
          func.lower(User.email) == normalized_email
        ).with_for_update().populate_existing().first()

        if existing_user:  # Check whether an account already exists.
            if existing_user.is_verified:  # Check whether the existing account is verified.
                raise ValueError("Email already registered")  # Reject registration for an existing verified account.

            if existing_user.verification_expires_at is not None and existing_user.verification_expires_at > datetime.now(timezone.utc):  # Check whether the registration window is still active.
                raise ValueError("Email already registered. Please verify your email or request a new verification link.")  # Reject duplicate registration.

            db.delete(existing_user)  # Mark the expired account for deletion.
            db.flush()  # Execute the deletion without committing the transaction.

        new_user = User(  # Create a new user database object.
            email=normalized_email,  # Always store registration emails in lowercase.
            first_name=user_data.first_name,  # Store the first name.
            last_name=user_data.last_name,  # Store the last name.
            password_hash=hash_password(user_data.password),  # Hash the password before storing it.
            verification_expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),  # Set the 15-minute registration deadline
            verification_email_last_requested_at=datetime.now(timezone.utc),  # Record when the initial verification email was requested
        )
        
        db.add(new_user)  # Add the new user to the database session.

        db.flush()  # Insert the user into PostgreSQL without committing the transaction.

        email_job = EmailOutbox(  # Create an email delivery job.
            user_id=new_user.id,  # Associate the job with the newly created user.
            recipient=new_user.email,  # Store the recipient email address.
            email_type="VERIFICATION",  # Identify this as a verification email.
        )

        db.add(email_job)  # Add the email job to the same database transaction.

        db.commit()  # Save both the user and email job atomically.

        db.refresh(new_user)  # Reload the saved user from PostgreSQL.

        return new_user  # Return the registered user.

    except IntegrityError as exc:  # Catch database constraint violations.
        db.rollback()  # Undo the failed database transaction.

        constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)  # Get the PostgreSQL constraint name.

        if constraint_name == "ix_users_email":  # Check whether the email unique index caused the error.
            raise ValueError("Email already registered") from exc  # Return a controlled duplicate-email error.

        raise  # Re-raise unrelated database integrity errors.

    except Exception:  # Handle unexpected failures.
        db.rollback()  # Undo all pending database changes.
        raise  # Preserve the original exception.



def generate_email_verification_otp(
    db: Session,  # Receive the database session.
    user: User,  # Receive the user whose email must be verified.
) -> str:
    # Lock the user row to prevent simultaneous OTP generation.
    locked_user = db.query(User).filter(
        User.id == user.id
    ).with_for_update().populate_existing().first()

    # Stop if the user no longer exists.
    if locked_user is None:
        raise ValueError("User not found")

    # Get the current UTC time after acquiring the user lock.
    current_time = datetime.now(timezone.utc)

    # Retrieve all previous unused email-verification OTP records.
    previous_otps = db.query(EmailVerificationOTP).filter(
        EmailVerificationOTP.user_id == locked_user.id,
        EmailVerificationOTP.used_at.is_(None),
    ).order_by(
        EmailVerificationOTP.id
    ).with_for_update().populate_existing().all()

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
    try:
        user = db.query(User).filter(  # Find the user using their email
            User.email == email  # Match the requested email address
        ).with_for_update().populate_existing().first()  # Lock and refresh the user row

        if user is None:  # Check whether the user exists
            raise ValueError("User not found")  # Stop if the user does not exist

        if user.is_verified:  # Check whether the email is already verified
            raise ValueError("Email is already verified")  # No resend is needed

        current_time = datetime.now(timezone.utc)  # Get the current UTC time

        if (
            user.verification_expires_at is None  # Check whether the registration expiry is missing
            or user.verification_expires_at <= current_time  # Check whether registration has expired
        ):
            raise ValueError("Verification window expired. Please register again.")  # Stop expired registrations

        if (
            user.verification_email_last_requested_at is not None  # Check whether a resend was previously requested
            and user.verification_email_last_requested_at > current_time - timedelta(seconds=60)  # Check the 60-second cooldown
        ):
            raise ValueError("Please wait 60 seconds before requesting another verification email.")  # Enforce cooldown

        if user.verification_resend_count >= 5:  # Check whether five manual resends were already used
            raise ValueError("Maximum verification resend attempts reached. Please register again.")  # Enforce resend limit

        existing_email_job = db.query(EmailOutbox).filter(  # Search for an existing verification email job
        EmailOutbox.user_id == user.id,  # Match the current user
        EmailOutbox.email_type == "VERIFICATION",  # Check only verification email jobs
        EmailOutbox.status.in_(["PENDING", "PROCESSING"]),  # Check waiting and currently sending jobs
        ).first()  # Retrieve one matching job

        if existing_email_job is not None:  # Check whether an active pending job exists
            raise ValueError("A verification email is already being processed. Please wait.")  # Prevent a duplicate job

        email_job = EmailOutbox(  # Create a new verification email job
            user_id=user.id,  # Associate the job with the current user
            recipient=user.email,  # Set the recipient email address
            email_type="VERIFICATION",  # Identify this as a verification email
        )

        db.add(email_job)  # Add the email job to the database session

        user.verification_resend_count += 1  # Increase the manual resend count
        user.verification_email_last_requested_at = current_time  # Record the resend request time
        
        db.commit()  # Save the email job and user updates together

        return {"message": "Verification email queued successfully"}  # Return the success response

    except Exception:  # Handle any error during the operation
        db.rollback()  # Undo uncommitted database changes
        raise  # Pass the original error to the caller
    

#Function purpose: verify_user_email() validates the 
# verification link and marks the user's email as verified.


def verify_user_email(db: Session, email: str, otp: str) -> str:
    # Find and lock the user row to prevent simultaneous verification requests.
    user = (
        db.query(User)
        .filter(User.email == email)
        .with_for_update()
        .populate_existing()
        .first()
    )

    # Stop if the submitted email does not belong to an account.
    if user is None:
        raise ValueError("User not found")

    # Avoid processing an account that is already verified.
    if user.is_verified:
        return "Email is already verified"

    # Get the current UTC time for all expiry comparisons.
    current_time = datetime.now(timezone.utc)

    # Preserve the original 15-minute registration verification deadline.
    if (
        user.verification_expires_at is None
        or user.verification_expires_at <= current_time
    ):
        raise ValueError("Verification window expired. Please register again.")

    # Find the latest unused OTP belonging to this user and lock its row.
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
        raise ValueError("No valid verification OTP found. Please request a new one.")

    # Check whether the OTP has expired.
    if verification_otp.expires_at <= current_time:
        verification_otp.used_at = current_time

        try:
            db.commit()
        except Exception:
            db.rollback()
            raise

        raise ValueError("Verification OTP has expired. Please request a new one.")

    # Reject an OTP that has already reached the maximum number of attempts.
    if verification_otp.attempt_count >= 5:
        verification_otp.used_at = current_time

        try:
            db.commit()
        except Exception:
            db.rollback()
            raise

        raise ValueError("Maximum OTP attempts exceeded. Please request a new one.")

    # Generate the HMAC-SHA256 hash of the submitted OTP using the application secret.
    submitted_otp_hash = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        otp.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    # Compare the submitted OTP hash with the hash stored in PostgreSQL.
    if not hmac.compare_digest(
        verification_otp.otp_hash,
        submitted_otp_hash,
    ):
        # Increase the failed-attempt counter.
        verification_otp.attempt_count += 1

        # Invalidate the OTP immediately when the fifth attempt is incorrect.
        if verification_otp.attempt_count >= 5:
            verification_otp.used_at = current_time

        try:
            # Save the failed attempt so it cannot be avoided by retrying.
            db.commit()
        except Exception:
            db.rollback()
            raise

        # Return an appropriate error after saving the attempt count.
        if verification_otp.attempt_count >= 5:
            raise ValueError("Maximum OTP attempts exceeded. Please request a new one.")

        raise ValueError("Invalid verification OTP.")

    # Mark the OTP as used so it cannot verify another request.
    verification_otp.used_at = current_time

    # Activate the user's account after successful OTP verification.
    user.is_verified = True

    # Remove the original registration verification deadline.
    user.verification_expires_at = None

    try:
        # Save the verified account and used OTP together in one transaction.
        db.commit()

        # Reload the updated user record from PostgreSQL.
        db.refresh(user)

    except Exception:
        # Undo database changes if saving verification fails.
        db.rollback()
        raise

    # Return the success message to the API endpoint.
    return "Email verified successfully"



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

    try:
        # STEP 1: Find the user using the email address.
        user = get_user_by_email(db, email)

        # STEP 2: Stop if the email does not exist.
        if not user:
            raise ValueError("Invalid email or password")

        # STEP 3: Check whether this account has an application password.
        if user.password_hash is None:
            raise ValueError(
        "This account uses Google sign-in. Please continue with Google."
        )

        # STEP 4: Check whether the entered password is correct.
        if not verify_password(password, user.password_hash):
           raise ValueError("Invalid email or password")

        # STEP 5: Check whether the user verified their email.
        if not user.is_verified:
            raise ValueError("Please verify your email before logging in")

        # STEP 6: Check whether the account is active.
        if not user.is_active:
            raise ValueError("Your account is inactive")

        # STEP 7: Find the user again and lock their database row.
        locked_user = db.query(User).filter(
            User.id == user.id
        ).with_for_update().populate_existing().first()

        # STEP 8: Stop if the user record no longer exists.
        if locked_user is None:
            raise ValueError("User not found")

        # STEP 9: Check whether the latest user record has an application password.
        if locked_user.password_hash is None:
            raise ValueError(
        "This account uses Google sign-in. Please continue with Google."
        )

        # STEP 10: Verify the password again using the latest database record.
        if not verify_password(password, locked_user.password_hash):
           raise ValueError("Invalid email or password")

        # STEP 11: Check email verification again after locking the record.
        if not locked_user.is_verified:
            raise ValueError("Please verify your email before logging in")

        # STEP 12: Check account status again after locking the record.
        if not locked_user.is_active:
            raise ValueError("Your account is inactive")

        
        # STEP 13: Create the user's LifeTrack AI login session.
        # This generates the access token and refresh token.
        session_tokens = create_user_session(db, locked_user.id)

        # STEP 14: Permanently save the session and refresh-token records.
        db.commit()

        # STEP 15: Return the original tokens to the client.
        return session_tokens

    except Exception:
        # STEP 16: Undo uncommitted database changes if anything fails.
        db.rollback()

        # STEP 17: Send the original error back to the caller.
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
def get_refresh_token_record(db: Session, raw_token: str) -> RefreshToken:  # Retrieves the refresh-token database record.
    token_hash = hash_refresh_token(raw_token)  # Hashes the raw refresh token to match the stored hash.

    stored_token = db.query(RefreshToken).filter(  # Start querying the refresh-token record.
    RefreshToken.token_hash == token_hash  # Find the record matching the submitted token hash.
    ).with_for_update().populate_existing().first()  # Lock the row and refresh its latest database values.

    if stored_token is None:  # Checks whether the refresh token exists.
        raise ValueError("Invalid refresh token")  # Rejects unknown refresh tokens.

    return stored_token  # Returns the record, including revoked records.

#handles token validity checks.
def validate_refresh_token(db: Session, raw_token: str) -> RefreshToken:  # Validates an existing refresh token.
    stored_token = get_refresh_token_record(db, raw_token)  # Retrieves the matching database record.

    if stored_token.revoked_at is not None:  # Checks whether the token was already revoked.
        raise ValueError("Refresh token has been revoked")  # Rejects revoked tokens.

    current_time = datetime.now(timezone.utc)  # Gets the current UTC time.

    if stored_token.expires_at <= current_time:  # Checks whether the 7-day token expiry has passed.
        raise ValueError("Refresh token has expired")  # Rejects expired tokens.

    return stored_token  # Returns the validated refresh-token record.


def refresh_tokens(db: Session, raw_token: str) -> dict:  # Rotate access and refresh tokens within the same login session.
    try:  # Start the token rotation transaction.
        old_token = get_refresh_token_record(db, raw_token)  # Retrieve and lock the submitted refresh-token row.

        current_time = datetime.now(timezone.utc)  # Get the current UTC time.

        token_family = db.query(TokenFamily).filter(  # Start retrieving the associated login session.
        TokenFamily.family_id == old_token.family_id  # Find the session belonging to this refresh token.
        ).with_for_update().populate_existing().first()  # Lock the row and refresh its latest database values.

        if token_family is None:  # Check whether the associated session exists.
            raise ValueError("Token family not found")  # Reject tokens without a valid session.

        if token_family.user_id != old_token.user_id:  # Check whether the session belongs to the refresh-token owner.
            raise ValueError("Token family user mismatch")  # Reject inconsistent session ownership.
        
        user = db.query(User).filter(  # Retrieve the user who owns this refresh token.
        User.id == old_token.user_id  # Find the user using the refresh token's user ID.
        ).with_for_update().populate_existing().first()  # Lock the user row and read its latest database values.

        if user is None:  # Check whether the user account still exists.
           raise ValueError("User account not found")  # Reject tokens belonging to a deleted account.

        if not user.is_active:  # Check whether the account has been deactivated.
           raise ValueError("Your account is inactive")  # Reject refresh requests from inactive users.
         
        if old_token.revoked_at is not None:  # Check whether this refresh token was already used or revoked.
            if token_family.revoked_at is None:  # Check whether the associated session is still active.
                token_family.revoked_at = current_time  # Revoke the entire session because token reuse was detected.
                db.commit()  # Persist the session revocation before returning the error.

            raise ValueError("Refresh token reuse detected. Session revoked")  # Reject the reused refresh token.

        if token_family.revoked_at is not None:  # Check whether the entire session was already revoked.
            raise ValueError("Token family has been revoked")  # Reject tokens belonging to a revoked session.

        if token_family.expires_at <= current_time:  # Check the fixed 30-day session expiry.
            token_family.revoked_at = current_time  # Mark the expired session as revoked.
            db.commit()  # Persist the session revocation.
            raise ValueError("Token family has expired. Please log in again")  # Require a fresh login.

        if old_token.expires_at <= current_time:  # Check whether the seven-day refresh-token expiry has passed.
            raise ValueError("Refresh token has expired. Please log in again")  # Reject an expired refresh token.

        access_token, access_token_id_hash, access_token_expires_at = create_access_token(  # Generate a new access token.
            old_token.user_id,  # Keep the same user.
            old_token.family_id  # Keep the same login session.
        )

        new_refresh_token = create_refresh_token()  # Generate a new secure refresh token.

        new_token_hash = hash_refresh_token(new_refresh_token)  # Hash the new refresh token before database storage.

        old_token.revoked_at = current_time  # Revoke the previous refresh token.

        revoked_access_token = RevokedAccessToken(  # Create a record to revoke the previous access token.
            token_id_hash=old_token.access_token_id_hash,  # Store the previous access token's hashed JTI.
            expires_at=old_token.access_token_expires_at,  # Store the previous access token's expiry.
            revoked_at=current_time,  # Record when the access token was revoked.
        )

        db.add(revoked_access_token)  # Add the access-token revocation record.

        replacement_token = RefreshToken(  # Create the replacement refresh-token database record.
            token_hash=new_token_hash,  # Store only the hashed replacement refresh token.
            user_id=old_token.user_id,  # Keep the same user.
            family_id=old_token.family_id,  # Keep the same login session.
            access_token_id_hash=access_token_id_hash,  # Link the replacement refresh token to the new access token.
            access_token_expires_at=access_token_expires_at,  # Store the new access token's expiry.
            expires_at=min(current_time + timedelta(days=7), token_family.expires_at),  # Apply both inactivity and absolute session expiry.
        )

        db.add(replacement_token)  # Add the replacement refresh-token record.

        db.commit()  # Save all rotation and revocation changes atomically.

        return {  # Return the newly generated tokens.
            "access_token": access_token,  # Return the new access JWT.
            "refresh_token": new_refresh_token,  # Return the new raw refresh token.
            "token_type": "bearer",  # Identify the authentication scheme.
        }

    except Exception:  # Handle failures during token rotation.
        db.rollback()  # Roll back any uncommitted database changes.
        raise  # Pass the original error to the API layer.


def logout_user(db: Session, raw_token: str, access_token: str) -> dict:  # Accepts the database session and both authentication tokens.
    try:  # Starts the database transaction.
        stored_token = validate_refresh_token(db, raw_token)  # Validates and locks the submitted refresh-token record.

        payload = decode_access_token_for_logout(access_token)  # Validate the JWT signature and claims while allowing an expired access token.

        if int(payload["sub"]) != stored_token.user_id:  # Checks whether both tokens belong to the same user.
            raise ValueError("Access and refresh tokens belong to different users")  # Rejects tokens belonging to different users.

        if payload["family_id"] != stored_token.family_id:  # Checks whether both tokens belong to the same login session.
            raise ValueError("Access and refresh tokens belong to different sessions")  # Rejects tokens from different sessions.

        token_id = payload["jti"]  # Extracts the unique ID of the access token.
        token_id_hash = hashlib.sha256(token_id.encode()).hexdigest()  # Hashes the access-token ID before database storage.

        if token_id_hash != stored_token.access_token_id_hash:  # Checks whether this access token is paired with the submitted refresh token.
            raise ValueError("Access and refresh tokens are not a matching pair")  # Rejects mismatched token pairs.

        current_time = datetime.now(timezone.utc)  # Gets the current UTC time.

        token_family = db.query(TokenFamily).filter(  # Start retrieving the associated login session.
        TokenFamily.family_id == stored_token.family_id  # Find the session belonging to this refresh token.
        ).with_for_update().populate_existing().first()  # Lock the row and refresh its latest database values.

        if token_family is None:  # Checks whether the associated login session exists.
            raise ValueError("Token family not found")  # Rejects tokens without a valid session.

        if token_family.user_id != stored_token.user_id:  # Checks whether the session belongs to the refresh-token owner.
            raise ValueError("Token family user mismatch")  # Rejects inconsistent session ownership.

        if token_family.revoked_at is not None:  # Checks whether this session was already revoked.
            raise ValueError("This session has already been logged out")  # Rejects an already revoked session.
        
        if token_family.expires_at <= current_time:  # Check whether the absolute 30-day session lifetime has expired.
            raise ValueError("Token family has expired. Please log in again")  # Reject logout using an expired session.

        expires_at = datetime.fromtimestamp(payload["exp"], timezone.utc)  # Converts the access-token expiry timestamp into UTC datetime.

        revoked_token = RevokedAccessToken(  # Creates the access-token revocation record.
            token_id_hash=token_id_hash,  # Stores the hashed access-token ID.
            expires_at=expires_at,  # Stores the original access-token expiry.
            revoked_at=current_time,  # Records when the access token was revoked.
        )

        stored_token.revoked_at = current_time  # Marks the submitted refresh token as revoked.

        token_family.revoked_at = current_time  # Revokes the entire login session on this device.

        db.add(revoked_token)  # Adds the access-token revocation record.

        db.commit()  # Saves all logout changes in one database transaction.

        return {"message": "Successfully logged out"}  # Confirms successful logout.

    except Exception:  # Handles failures during logout.
        db.rollback()  # Reverts uncommitted database changes.
        raise  # Passes the original error to the API layer.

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
        


def logout_all_devices(db: Session, user_id: int) -> dict:
    try:
        # Get the current UTC time for revoking sessions.
        current_time = datetime.now(timezone.utc)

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

        # Step 3: Lock the user record.
        user = db.query(User).filter(
            User.id == user_id
        ).with_for_update().populate_existing().first()

        # Stop if the user record does not exist.
        if user is None:
            raise ValueError("User not found")

        # Step 4: Reuse the common session-revocation function.
        revoke_all_user_sessions(
            refresh_token_records,
            token_families,
            current_time,
        )

        # Step 5: Save all session revocations together.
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
    try:
        # Find the account using the submitted email.
        user = get_user_by_email(db, email)

        # Return the generic message if the account does not exist or is not eligible.
        if user is None or not user.is_active or not user.is_verified:
            return "If an account exists, password-reset instructions will be sent to its registered email address."
        
        # Check whether the account has an application password.
        # Google-only users must use Google sign-in instead of password reset.
        if user.password_hash is None:
            return "If an account exists, password-reset instructions will be sent to its registered email address."
        
        # Lock the user row to prevent simultaneous requests bypassing rate limits.
        locked_user = db.query(User).filter(
            User.id == user.id
        ).with_for_update().populate_existing().first()

        # Recheck the account after acquiring the database lock.
        if locked_user is None or not locked_user.is_active or not locked_user.is_verified:
            db.rollback()
            return "If an account exists, password-reset instructions will be sent to its registered email address."

        # Get the current UTC time.
        current_time = datetime.now(timezone.utc)

        # Calculate the beginning of the rolling 24-hour window.
        window_start = current_time - timedelta(hours=24)

        # Count all password-reset requests created in the last 24 hours.
        recent_request_count = db.query(EmailOutbox).filter(
            EmailOutbox.user_id == locked_user.id,
            EmailOutbox.email_type == "PASSWORD_RESET",
            EmailOutbox.created_at >= window_start,
        ).count()

        # Find the latest password-reset request within the same window.
        latest_request = db.query(EmailOutbox).filter(
            EmailOutbox.user_id == locked_user.id,
            EmailOutbox.email_type == "PASSWORD_RESET",
            EmailOutbox.created_at >= window_start,
        ).order_by(
            EmailOutbox.created_at.desc(),
            EmailOutbox.id.desc(),
        ).first()

        # Check whether the 60-second cooldown has been reached.
        if latest_request is not None:
            elapsed_seconds = (
                current_time - latest_request.created_at
            ).total_seconds()

            if elapsed_seconds < 60:
                db.rollback()
                return "Please wait 60 seconds before requesting another password-reset email."

        # Check whether five requests have already been made within 24 hours.
        if recent_request_count >= 5:
            db.rollback()
            return "The password-reset request limit has been reached. Please try again after 24 hours."

        # Create a password-reset email job.
        email_job = EmailOutbox(
            user_id=locked_user.id,
            recipient=locked_user.email,
            email_type="PASSWORD_RESET",
        )

        # Add the email job to the database session.
        db.add(email_job)

        # Save the job so the dispatcher can publish it to Redis.
        db.commit()

        # Return the generic success message.
        return "If an account exists, password-reset instructions will be sent to its registered email address."

    except Exception:
        # Undo unfinished database changes if something fails.
        db.rollback()

        # Pass the original error to the API layer.
        raise

#Purpose of this function: Validate the reset link, change the user's password, 
# invalidate all outstanding reset links, and log the user out from every device.

def reset_password(
    db: Session,
    email: str,
    otp: str,
    new_password: str,
) -> None:
    # Start a transaction so password-reset changes remain consistent.
    try:
        # Find the account using the submitted email address.
        user_reference = db.query(User).filter(
            User.email == email
        ).first()

        # Reject the request if the account does not exist.
        if user_reference is None:
            raise ValueError("Invalid or expired password reset OTP")

        # Remember the user ID before acquiring database locks.
        user_id = user_reference.id

        # Lock active refresh tokens first to maintain the existing lock order.
        refresh_token_records = db.query(RefreshToken).filter(
            RefreshToken.user_id == user_id,
            RefreshToken.revoked_at.is_(None),
        ).order_by(
            RefreshToken.id
        ).with_for_update().populate_existing().all()

        # Lock active token families.
        token_families = db.query(TokenFamily).filter(
            TokenFamily.user_id == user_id,
            TokenFamily.revoked_at.is_(None),
        ).order_by(
            TokenFamily.family_id
        ).with_for_update().populate_existing().all()

        # Lock the user record.
        user = db.query(User).filter(
            User.id == user_id
        ).with_for_update().populate_existing().first()

        # Reject unavailable accounts.
        if user is None or not user.is_active or not user.is_verified:
            raise ValueError("Password reset is not available for this account")
        
        # Check whether the account has an application password.
        # Google-only users cannot create a password through password reset.
        if user.password_hash is None:
           raise ValueError("Invalid or expired password reset OTP")

        # Lock all unused OTP records belonging to this user.
        reset_tokens = db.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == user_id,
            PasswordResetToken.used_at.is_(None),
        ).order_by(
            PasswordResetToken.id
        ).with_for_update().populate_existing().all()

        # Get the latest unused OTP record.
        reset_token = reset_tokens[-1] if reset_tokens else None

        # Reject requests when no unused OTP exists.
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

        # Generate the HMAC hash of the submitted OTP.
        submitted_otp_hash = hmac.new(
            settings.SECRET_KEY.encode("utf-8"),
            otp.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        # Compare hashes securely without ordinary string comparison.
        if not hmac.compare_digest(
            submitted_otp_hash,
            reset_token.otp_hash,
        ):
            # Increase the failed-attempt count.
            reset_token.attempt_count += 1

            # Invalidate the OTP after five incorrect attempts.
            if reset_token.attempt_count >= 5:
                reset_token.used_at = current_time

            # Commit the failed attempt so rollback cannot undo the count.
            db.commit()

            # Return an error after saving the failed attempt.
            raise ValueError("Invalid or expired password reset OTP")

        # Reject the new password if it matches the current or previous three passwords.
        validate_password_not_reused(db, user, new_password)

        # Save the current password hash before replacing it.
        save_current_password_to_history(db, user)

        # Store the newly hashed password.
        user.password_hash = hash_password(new_password)

        # Mark every unused OTP for this user as used.
        for token_record in reset_tokens:
            token_record.used_at = current_time

        # Revoke every active refresh token for this user.
        for refresh_token in refresh_token_records:
            refresh_token.revoked_at = current_time

        # Revoke every active token family, invalidating existing access tokens.
        for token_family in token_families:
            token_family.revoked_at = current_time

        # Save the password change and all revocations together.
        db.commit()

    # Roll back unfinished changes if any operation fails.
    except Exception:
        db.rollback()
        raise




   

      
    
     
     



    
    