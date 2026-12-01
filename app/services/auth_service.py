# auth_service.py will handle registration, login, and authentication logic.
'''
The flow is:
1. API layer: FastAPI calls get_db() and obtains a database session.
2. Service layer: auth_service.py receives that already-created session through db: Session.
3. Business logic: The service uses that session to query, insert, update or delete records in PostgreSQL.
4. After the request: FastAPI runs the cleanup in get_db() and closes the session.
'''
from datetime import datetime, timedelta, timezone  # Provides timezone-aware time and deadline calculations.
import logging  # Provides application logging.
import smtplib  # Provides SMTP-specific exception types.
logger = logging.getLogger(__name__)  # Creates a logger for this service module.
import uuid  # Generates unique login-session IDs.
from sqlalchemy.exc import IntegrityError  # Handles database constraint violations such as duplicate emails.
from app.models.token_family import TokenFamily  # Imports the login-session model.
import hashlib  # Hashes JWT IDs before storing them.
from app.core.tokens import decode_access_token_for_logout  # Decodes access tokens during logout, including expired tokens.
from app.models.revoked_access_token import RevokedAccessToken  # Imports revoked access-token model.
from html import escape  # Safely escape user-provided text before inserting it into HTML
from sqlalchemy.orm import Session  # Imports the database session type.
from app.models.user import User  # Imports the User database model.
from app.schemas.user import UserCreate  # Imports the registration request schema.
from app.core.security import hash_password,verify_password  # Imports the password hashing n verify function.
from app.models.refresh_token import RefreshToken  # Imports the refresh token database model.
from app.core.tokens import create_access_token,create_refresh_token, hash_refresh_token  # Imports token generation and hashing functions.
from app.services.email_service import send_email
from app.core.email_tokens import generate_email_token,verify_email_token
from app.core.config import settings
from textwrap import dedent  # Remove common indentation from multiline HTML
from app.models.email_outbox import EmailOutbox  # Import the email outbox model


def get_user_by_email(db: Session, email: str) -> User | None:  # Receives the database session and email.
    return db.query(User).filter(User.email == email).first()  # Finds and returns the matching user.


def send_verification_email_to_user(user: User) -> bool:  # Generate and send the verification email.
    email_token = generate_email_token(user.email)  # Generate a fresh verification token.

    verification_link = (  # Construct the verification URL.
        f"{settings.BACKEND_BASE_URL}"  # Add the backend base URL.
        f"{settings.API_V1_PREFIX}/auth/verify-email?token={email_token}"  # Add the verification endpoint and token.
    )

    safe_first_name = escape(user.first_name)  # Escape HTML-sensitive characters in the first name.

    subject = "Verify your LifeTrack AI account"  # Set the email subject.

    body = (  # Create the plain-text email.
        f"Hello {user.first_name},\n\n"  # Greet the user.
        "Welcome to LifeTrack AI!\n"  # Welcome the user.
        "Please verify your email using this link:\n\n"  # Explain the required action.
        f"{verification_link}\n\n"  # Include the verification link.
        "This link expires in 5 minutes.\n"  # Explain token expiry.
        "If you did not create this account, ignore this email."  # Add a security notice.
    )

    html_body = dedent(f""" 
    <!DOCTYPE html>
    <html>
    <body style="margin:0; padding:0; background-color:#f1f5f9; font-family:Arial,sans-serif;">
        <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#f1f5f9; padding:30px 10px;">
            <tr>
                <td align="center">
                    <table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px; background-color:#ffffff; border-radius:12px; overflow:hidden;">
                        <tr>
                            <td align="center" style="background-color:#142d4e; padding:30px 20px;">
                                <h1 style="color:#ffffff; margin:0; font-size:28px;">LifeTrack AI</h1>
                                <p style="color:#c7d8ed; margin:8px 0 0; font-size:12px; letter-spacing:2px;">YOUR PERSONAL LIFE ASSISTANT</p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding:35px 30px; color:#334155;">
                                <h2 style="color:#172b4d; text-align:center; font-size:24px;">Verify your email</h2>
                                <p style="font-size:15px;">Hello {safe_first_name},</p>
                                <p style="font-size:15px; line-height:1.7;">Welcome to LifeTrack AI! Please verify your email address to activate your account.</p>
                                <table align="center" cellpadding="0" cellspacing="0" style="margin:30px auto;">
                                    <tr>
                                        <td align="center" style="background-color:#2563eb; border-radius:8px;">
                                            <a href="{escape(verification_link, quote=True)}" style="display:inline-block; padding:15px 28px; color:#ffffff; text-decoration:none; font-weight:bold; font-size:15px;">Verify Email Address</a>
                                        </td>
                                    </tr>
                                </table>
                                <p style="font-size:13px; color:#64748b; text-align:center;">This verification link expires in <strong>5 minutes</strong>.</p>
                                <hr style="border:none; border-top:1px solid #e2e8f0; margin:30px 0;">
                                <p style="font-size:12px; color:#64748b; line-height:1.6;">If you did not create this account, you can safely ignore this email.</p>
                            </td>
                        </tr>
                        <tr>
                            <td align="center" style="background-color:#f8fafc; padding:20px;">
                                <p style="font-size:11px; color:#94a3b8; margin:0;">© LifeTrack AI. All rights reserved.</p>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """)

    try:  # Attempt to send the email.
        send_email(user.email, subject, body, html_body)  # Send the plain-text and HTML versions.
        user.verification_email_last_sent_at = datetime.now(timezone.utc)  # Record the successful email delivery attempt time.
        return True  # Report that sending succeeded.
    except (smtplib.SMTPException, OSError):  # Catch SMTP and network failures.
        logger.exception("Verification email delivery failed for user_id=%s", user.id)  # Log the sending failure.
        return False  # Report that sending failed.


def register_user(db: Session, user_data: UserCreate) -> User:  # Handle user registration.
    try:  # Protect the complete registration database transaction.

        existing_user = db.query(User).filter(  # Start querying the existing user.
            User.email == user_data.email  # Find the account matching the submitted email.
        ).with_for_update().populate_existing().first()  # Lock the existing row and refresh its database values.

        if existing_user:  # Check whether an account already exists.
            if existing_user.is_verified:  # Check whether the existing account is verified.
                raise ValueError("Email already registered")  # Reject registration for an existing verified account.

            if existing_user.verification_expires_at is not None and existing_user.verification_expires_at > datetime.now(timezone.utc):  # Check whether the registration window is still active.
                raise ValueError("Email already registered. Please verify your email or request a new verification link.")  # Reject duplicate registration.

            db.delete(existing_user)  # Mark the expired account for deletion.
            db.flush()  # Execute the deletion without committing the transaction.

        new_user = User(  # Create a new user database object.
            email=user_data.email,  # Store the user's email.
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
    
def verify_user_email(db: Session, token: str) -> str:  # Verify the user's email using the token.
    email = verify_email_token(token)  # Decode the token and extract the email address.

    user = db.query(User).filter(  # Start querying the user from the database.
    User.email == email  # Find the user matching the verified email.
    ).with_for_update().populate_existing().first()  # Lock the user row and refresh its database values.

    if not user:  # Check whether the user exists.
        raise ValueError("User not found")  # Stop if the account does not exist.

    if user.is_verified:  # Check whether the email is already verified.
        return "Email is already verified"  # Avoid verifying the same account again.

    current_time = datetime.now(timezone.utc)  # Get the current UTC time.

    if user.verification_expires_at is None or user.verification_expires_at <= current_time:  # Check whether the original 15-minute registration deadline has expired.
        raise ValueError("Verification window expired. Please register again.")  # Reject verification after the registration deadline.

    user.is_verified = True  # Mark the user's email as verified.
    user.verification_expires_at = None  # Remove the verification deadline.

    try:  # Attempt to save the verification changes.
      db.commit()  # Persist the verification status and deadline update.
      db.refresh(user)  # Reload the updated user from the database.
    except Exception:  # Handle database errors.
      db.rollback()  # Roll back the failed transaction and release the row lock.
      raise  # Propagate the original exception.

    return "Email verified successfully"  # Return the success message.

    
    
'''
Validate user credentials and account status.
Create a TokenFamily record with a unique family_id and 30-day expiry.
Generate an access token using the user's ID and family_id.
Receive the access token and its jti hash.
Generate a refresh token and store its hash, family_id, and associated access-token jti hash.
Return the original access and refresh tokens to the client.
'''



def login_user(db: Session, email: str, password: str) -> dict:  # Receives the database session, email and password.
    try:  # Protect the complete login database transaction.
        user = get_user_by_email(db, email)  # Finds the user using their email address.

        if not user:  # Checks whether the email exists in the database.
            raise ValueError("Invalid email or password")  # Rejects an unknown email.

        if not verify_password(password, user.password_hash):  # Compares the entered password with the stored hash.
            raise ValueError("Invalid email or password")  # Rejects an incorrect password.

        if not user.is_verified:  # Checks whether the user has verified their email.
            raise ValueError("Please verify your email before logging in")  # Prevents unverified users from logging in.

        if not user.is_active:  # Checks whether the user account is active.
            raise ValueError("Your account is inactive")  # Prevents inactive users from logging in.

        locked_user = db.query(User).filter(  # Starts a query for the user who is logging in.
            User.id == user.id  # Finds the same user by database ID.
        ).with_for_update().populate_existing().first()  # Locks the row and refreshes database values.

        if locked_user is None:  # Checks whether the user still exists.
            raise ValueError("User not found")  # Stops login if the user record no longer exists.

        if not verify_password(password, locked_user.password_hash):  # Rechecks the password against the latest database record.
            raise ValueError("Invalid email or password")  # Rejects login if the password is no longer valid.

        if not locked_user.is_verified:  # Rechecks verification after acquiring the lock.
            raise ValueError("Please verify your email before logging in")  # Prevents login if verification was revoked.

        if not locked_user.is_active:  # Rechecks account status after acquiring the lock.
            raise ValueError("Your account is inactive")  # Prevents login if the account was deactivated.

        now = datetime.now(timezone.utc)  # Gets the current UTC time.
        family_id = str(uuid.uuid4())  # Generates a unique ID for this login session.
        family_expires_at = now + timedelta(days=30)  # Sets the fixed 30-day session expiry.

        token_family = TokenFamily(  # Creates the login-session database record.
            family_id=family_id,  # Stores the unique session ID.
            user_id=locked_user.id,  # Associates the session with the locked user.
            created_at=now,  # Stores when the login session started.
            expires_at=family_expires_at,  # Stores the fixed 30-day expiry.
        )

        db.add(token_family)  # Adds the family record to the pending database transaction.

        access_token, access_token_id_hash, access_token_expires_at = create_access_token(locked_user.id, family_id)  # Creates the access token and captures its JTI hash and expiry.

        refresh_token = save_refresh_token(  # Creates and adds the associated refresh-token record.
            db,  # Passes the current database session.
            locked_user.id,  # Passes the locked user's ID.
            family_id,  # Passes the login session ID.
            access_token_id_hash,  # Links the refresh token to this access token.
            access_token_expires_at,  # Passes the access token's expiry time.
            family_expires_at,  # Enforces the family's maximum lifetime.
        )

        db.commit()  # Saves the family and refresh-token records together.

        return {  # Returns the authentication tokens.
            "access_token": access_token,  # Provides the access token to the client.
            "refresh_token": refresh_token,  # Provides the refresh token to the client.
            "token_type": "bearer",  # Identifies the authentication scheme.
        }

    except Exception:  # Handles validation and database failures.
        db.rollback()  # Reverts pending database changes and releases locks.
        raise  # Passes the original error to the caller.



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


def logout_all_devices(db: Session, user_id: int) -> dict:  # Accepts the database session and authenticated user's ID.
    try:  # Starts the database transaction.
        current_time = datetime.now(timezone.utc)  # Gets the current UTC time.

        user = db.query(User).filter(  # Starts a query for the user.
            User.id == user_id  # Finds the user requesting logout.
        ).with_for_update().first()  # Locks the user row to synchronize session changes.

        if user is None:  # Checks whether the user exists.
            raise ValueError("User not found")  # Stops if the user record does not exist.

        token_families = db.query(TokenFamily).filter(  # Starts a query for the user's login sessions.
        TokenFamily.user_id == user_id,  # Selects only sessions belonging to this user.
        TokenFamily.revoked_at.is_(None),  # Selects only sessions that are still active.
        ).with_for_update().populate_existing().all()  # Locks the rows and refreshes their latest database values.

        for token_family in token_families:  # Iterates through every active login session.
            token_family.revoked_at = current_time  # Revokes the current session.

        db.commit()  # Saves all session revocations together.

        return {"message": "Successfully logged out from all devices"}  # Confirms logout from all devices.

    except Exception:  # Handles failures during logout-all.
        db.rollback()  # Reverts uncommitted database changes.
        raise  # Passes the original error to the API layer.

      
    
     
     



    
    