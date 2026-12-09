#Purpose: This file is responsible for picking up email jobs from Redis and actually sending those emails to users.
#Purpose of the entire file: Receive email jobs from Redis, send them through SMTP, and update their status in PostgreSQL.
'''Purpose of this addition: Each running worker needs a unique identity so Redis can distinguish one worker from another.

For example, if we run two workers:
- Worker 1 → email-worker-1
- Worker 2 → email-worker-2
Redis uses these names to track which worker received each message.

Remember these three things:
- Retry logic = Try sending the email again after failure.
- Heartbeat = Tell the dispatcher the worker is still alive.
- Worker lease = Temporary ownership of the email job.
'''

import hmac  # Create and verify keyed hashes securely
from app.core.config import settings  # Access the application's secret key
import asyncio  # Run synchronous SMTP operations without blocking the async worker
import socket  # Get the machine's hostname
import logging  # Record worker events
from uuid import uuid4  # Generate a unique ID for this worker process
import secrets  # Generate cryptographically secure random tokens
import hashlib  # Generate SHA-256 hashes of reset tokens



from redis.exceptions import ResponseError  # Handle Redis errors
from sqlalchemy import select  # Build database SELECT queries
from sqlalchemy.orm import Session  # Work with PostgreSQL sessions

from datetime import datetime, timezone, timedelta
from typing import Any  # Support flexible Redis message data types

from app.core.redis import redis_client  # Connect to Redis
from app.core.redis_constants import EMAIL_OUTBOX_STREAM  # Get the Redis stream name
from app.core.redis_constants import EMAIL_OUTBOX_GROUP  # Get the Redis consumer group name

from app.database.session import SessionLocal  # Create PostgreSQL database sessions
from app.models.email_outbox import EmailOutbox  # Access email job records
from app.models.user import User  # Access user records
from app.models.password_reset_token import PasswordResetToken  # Access password-reset token records
from app.models.account_deletion_otp import AccountDeletionOTP  # Access account-deletion OTP records.

from app.services.email_templates import (
    build_verification_email,  # Build account-verification emails.
    build_password_reset_email,  # Build password-reset emails.
    build_email_change_email,  # Build email-change emails.
    build_account_deletion_email,  # Build account-deletion confirmation emails.
)
from app.services.email_service import send_email  # Send emails through SMTP

from app.services.email_retry_service import (
    get_email_retry_delay,  # Calculate the next retry delay
    mark_email_job_failed,  # Update a failed email job
    is_registration_valid,
)

from app.services.auth_service import generate_email_verification_otp

from app.models.email_change_token import EmailChangeToken  # Access email-change OTP records

CONSUMER_NAME = f"email-worker-{socket.gethostname()}-{uuid4()}" # Identify this Redis consumer
WORKER_ID = CONSUMER_NAME # Give this running worker a unique database identity

logger = logging.getLogger(__name__)  # Create a logger for this worker

WORKER_LEASE_SECONDS = 60  # Keep a worker's processing lease valid for 60 seconds
WORKER_HEARTBEAT_SECONDS = 20  # Renew the lease every 20 seconds

async def create_email_consumer_group() -> None:  # Create the Redis consumer group
    try:  # Try creating the group
        await redis_client.xgroup_create(  # Ask Redis to create the group
            name=EMAIL_OUTBOX_STREAM,  # Specify the stream
            groupname=EMAIL_OUTBOX_GROUP,  # Specify the group name
            id="0",  # Start reading from the beginning of the stream
            mkstream=True  # Create the stream if it doesn't exist
        )

        logger.info("Email consumer group created successfully")  # Log successful creation

    #BUSYGROUP means the consumer group already exists.
    except ResponseError as exc:  # Catch Redis response errors
        if "BUSYGROUP" in str(exc):  # Check whether the group already exists
            logger.info("Email consumer group already exists")  # Log existing group
        else:  # Handle other Redis errors
            raise  # Re-raise the unexpected error
        


async def read_email_jobs(batch_size: int = 10) -> list:  # Read up to 10 email jobs from Redis
    raw_messages = await redis_client.xreadgroup(  # Ask Redis for new email jobs
        groupname=EMAIL_OUTBOX_GROUP,  # Identify our consumer group
        consumername=CONSUMER_NAME,  # Identify this worker
        streams={EMAIL_OUTBOX_STREAM: ">"},  # Read new messages from the stream
        count=batch_size,  # Limit the number of messages
        block=5000  # Wait up to 5 seconds for messages
    )

    messages = []  # Create an empty list to store individual Redis messages

    for stream_name, stream_messages in raw_messages:  # Go through each stream and its messages
        messages.extend(stream_messages)  # Add individual message ID and data pairs to the list

    return messages  # Return the flat list of individual messages


#The purpose of get_email_job() is to fetch an email job from PostgreSQL and 
# lock its database row so another transaction cannot modify it 
# until the current transaction finishes.
def get_email_job(db: Session, outbox_id: int) -> EmailOutbox | None:
    statement = (
        select(EmailOutbox)
        .where(EmailOutbox.id == outbox_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    email_job = db.scalar(statement)

    return email_job


#Function purpose: get_email_job_user() retrieves the user associated with an email job.

def get_email_job_user(db: Session, user_id: int) -> User | None:  # Fetch and lock the user linked to an email job
    statement = (  # Build the database query
        select(User)  # Select the user record
        .where(User.id == user_id)  # Find the user with the given ID
        .with_for_update()  # Lock the user row until the transaction commits or rolls back
        .execution_options(populate_existing=True)  # Refresh the user with the latest database values
    )

    user = db.scalar(statement)  # Execute the query and retrieve the locked user
    return user  # Return the user, or None if not found


#send_verification_email_job()
#Finds the user associated with the email job.
'''Checks whether the user still needs verification.
Checks whether the original 15-minute registration window is valid.
Generates a six-digit OTP and stores its HMAC hash in PostgreSQL.
Commits the OTP before sending the email.
Sends the raw OTP to the user's email address.'''
async def send_verification_email_job(
    db: Session,
    email_job: EmailOutbox,
) -> User:
    # Find and lock the user associated with this email job.
    user = get_email_job_user(db, email_job.user_id)

    # Stop processing if the associated user does not exist.
    if user is None:
        raise ValueError("User associated with email job was not found")

    # Do not send verification emails to inactive accounts.
    if not user.is_active:
        raise ValueError("User account is inactive")

    # Do not send a verification email if the user is already verified.
    if user.is_verified:
        raise ValueError("User email is already verified")

    # Check whether the original 15-minute registration window is active.
    if not is_registration_valid(user):
        raise ValueError("Registration verification window has expired")

    # Generate a six-digit OTP and store its HMAC hash in PostgreSQL.
    raw_otp = generate_email_verification_otp(db, user)

    # Prepare the verification email using the raw six-digit OTP.
    subject, body, html_body = build_verification_email(
        user,
        raw_otp,
    )

    # Commit the OTP record before attempting email delivery.
    db.commit()

    # Run the blocking SMTP operation in a separate thread.
    await asyncio.to_thread(
        send_email,
        email_job.recipient,
        subject,
        body,
        html_body,
    )

    # Return the user after the email has been submitted.
    return user



#Function purpose: Generate a secure random token, 
# calculate its SHA-256 hash, save only the hash in PostgreSQL, 
# and return the original token for the email.
#Purpose of this file: It processes email jobs, generates verification or 
# password-reset tokens, builds email content, and sends emails.

#Purpose of this change: Before generating a new password-reset token, 
# invalidate all previous unused reset tokens belonging to that user.

def generate_password_reset_otp(
    db: Session,  # Receive the database session.
    user: User,  # Receive the user requesting a password reset.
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

    # Retrieve all previously generated OTP records that are unused.
    previous_reset_tokens = db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == locked_user.id,
        PasswordResetToken.used_at.is_(None),
    ).order_by(
        PasswordResetToken.id
    ).with_for_update().populate_existing().all()

    # Invalidate every previous unused OTP.
    for previous_token in previous_reset_tokens:
        previous_token.used_at = current_time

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

    # Create the new password-reset OTP database record.
    reset_token_record = PasswordResetToken(
        otp_hash=otp_hash,
        user_id=locked_user.id,
        expires_at=expires_at,
        attempt_count=0,
    )

    # Add the OTP record to the database session.
    db.add(reset_token_record)

    # Send the INSERT to PostgreSQL without committing yet.
    db.flush()

    # Return the original OTP for the email.
    return raw_otp

'''Function purpose: This new function will:
1. Fetch the user associated with the email job.
2. Generate a password-reset token.
3. Save the token hash in PostgreSQL.
4. Build the password-reset email.
5. Commit the database transaction.
6. Send the email through SMTP.'''

async def send_password_reset_email_job(
    db: Session,  # Receive the database session.
    email_job: EmailOutbox,  # Receive the password-reset email job.
) -> User:
    # Find and lock the User associated with this email job.
    user = get_email_job_user(db, email_job.user_id)

    # Stop if the User no longer exists.
    if user is None:
        raise ValueError("User associated with email job was not found")

    # Do not send password-reset emails to inactive accounts.
    if not user.is_active:
        raise ValueError("User account is inactive")

    # Do not send password-reset emails to unverified accounts.
    if not user.is_verified:
        raise ValueError("User email is not verified")

    # Generate a new six-digit OTP and save its hash in PostgreSQL.
    raw_otp = generate_password_reset_otp(db, user)

    # Build the password-reset email containing the OTP.
    subject, body, html_body = build_password_reset_email(
        user,
        raw_otp,
    )

    # Commit the OTP record before attempting email delivery.
    db.commit()

    # Run the blocking SMTP operation in a separate thread.
    await asyncio.to_thread(
        send_email,
        email_job.recipient,
        subject,
        body,
        html_body,
    )

    # Return the User after the email has been submitted.
    return user


#Purpose: Records that SMTP successfully accepted the email and updates the user's latest successful verification email timestamp.
def mark_email_job_sent(
    db: Session,
    email_job: EmailOutbox,
) -> None:
    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    # Lock the User row first to maintain the standard locking order.
    locked_user = db.scalar(
        select(User)
        .where(User.id == email_job.user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    # Stop if the associated user no longer exists.
    if locked_user is None:
        raise ValueError("User associated with email job was not found")

    # Lock and refresh the EmailOutbox row after locking the User.
    locked_email_job = db.scalar(
        select(EmailOutbox)
        .where(EmailOutbox.id == email_job.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    # Stop if the email job no longer exists.
    if locked_email_job is None:
        raise ValueError("Email job was not found")

    # Verify that the job is still being processed by this worker.
    if (
        locked_email_job.status != "PROCESSING"
        or locked_email_job.worker_id != WORKER_ID
    ):
        raise ValueError(
            "Worker no longer owns this email job"
        )

    # Mark the email job as successfully sent.
    locked_email_job.status = "SENT"

    # Record when the email was successfully submitted to SMTP.
    locked_email_job.sent_at = current_time

    # Clear any previous delivery error.
    locked_email_job.last_error = None

    # Clear the Redis publication timestamp.
    locked_email_job.published_at = None

    # Clear the dispatcher claim.
    locked_email_job.claimed_by = None

    # Clear the dispatcher claim expiry.
    locked_email_job.claim_expires_at = None

    # Clear the worker identity because processing is complete.
    locked_email_job.worker_id = None

    # Clear the worker lease because processing is complete.
    locked_email_job.worker_lease_expires_at = None

    # Update the user's latest successful verification email timestamp.
    if locked_email_job.email_type == "VERIFICATION":
        locked_user.verification_email_last_sent_at = current_time

    # Save the EmailOutbox and User updates in one transaction.
    db.commit()


#Purpose: When a worker successfully processes a Redis message, it must acknowledge that message to Redis.
async def acknowledge_email_job(message_id: str) -> None:  # Acknowledge a processed Redis message
    await redis_client.xack(  # Tell Redis that this message has been processed
        EMAIL_OUTBOX_STREAM,  # Specify the Redis Stream
        EMAIL_OUTBOX_GROUP,  # Specify the consumer group
        message_id  # Specify the ID of the processed message
    )
    

#Purpose: Redis messages contain an outbox_id field. We need to extract that ID so the worker can retrieve the corresponding email job from PostgreSQL.
def extract_outbox_id(message_data: dict) -> int:  # Extract and validate the PostgreSQL outbox ID
    raw_outbox_id = message_data.get("outbox_id")  # Read the outbox_id field from Redis

    if raw_outbox_id is None:  # Check whether the field exists
        raise ValueError("Redis message does not contain outbox_id")  # Reject a missing ID

    outbox_id = int(raw_outbox_id)  # Convert the Redis string into an integer

    if outbox_id <= 0:  # Check whether the ID is positive
        raise ValueError("outbox_id must be a positive integer")  # Reject zero or negative IDs

    return outbox_id  # Return the validated ID 


#Purpose: This is where we start connecting the pieces.
#Function purpose — process_email_message(): It processes one Redis message from beginning to end: 
# claims the job, 
# sends the email, records success or failure, and acknowledges the Redis message.
async def process_email_message(
    db: Session,
    message_id: str,
    message_data: dict,
) -> None:

    # Extract the PostgreSQL email job ID from the Redis message.
    try:
        outbox_id = extract_outbox_id(message_data)

    except (ValueError, TypeError):
        # Log the invalid message so it can be investigated.
        logger.exception("Invalid Redis email message: %s", message_id)

        # Acknowledge the invalid message to prevent repeated processing.
        await acknowledge_email_job(message_id)
        return

    # Fetch and lock the corresponding EmailOutbox database row.
    email_job = get_email_job(db, outbox_id)

    # Stop if the database job does not exist.
    if email_job is None:
        logger.warning("Email job %s was not found", outbox_id)

        # Acknowledge the message because there is no job to process.
        await acknowledge_email_job(message_id)
        return

    # Only process jobs that are still waiting to be sent.
    if email_job.status != "PENDING":
        # Release the database transaction and its row lock.
        db.rollback()

        # Acknowledge messages that do not need processing.
        await acknowledge_email_job(message_id)
        return

    # Save values needed later before committing the transaction.
    email_type = email_job.email_type
    retry_count = email_job.retry_count

    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    # Mark the email job as currently being processed.
    email_job.status = "PROCESSING"

    # Record which worker owns this email job.
    email_job.worker_id = WORKER_ID

    # Give this worker an initial 60-second processing lease.
    email_job.worker_lease_expires_at = (
        current_time + timedelta(seconds=WORKER_LEASE_SECONDS)
    )

    # Save the processing status and release the EmailOutbox row lock.
    db.commit()

    # Start renewing the worker lease immediately after claiming the job.
    heartbeat_task = asyncio.create_task(
        renew_worker_lease(outbox_id)
    )

    try:
        try:
            # Handle account-verification email jobs.
            if email_type == "VERIFICATION":
               await send_verification_email_job(
               db,
               email_job,
            )

            elif email_type == "PASSWORD_RESET":
                await send_password_reset_email_job(
                db,
                email_job,
            )

            elif email_type == "EMAIL_CHANGE":
                await send_email_change_email_job(
                db,
                email_job,
            )
                
            elif email_type == "ACCOUNT_DELETION":
                await send_account_deletion_email_job(db, email_job)    

            # Reject email types that this worker does not support.
            else:
                raise ValueError(
                    f"Unsupported email type: {email_type}"
                )

            # Mark the job as sent after SMTP succeeds.
            mark_email_job_sent(
                db,
                email_job,
            )

        except Exception as exc:
            # Roll back unfinished database changes after a failure.
            db.rollback()

            # Record the email delivery failure.
            logger.exception(
                "Email job %s failed",
                outbox_id,
            )

            # Calculate the delay before the next retry attempt.
            retry_delay = get_email_retry_delay(
                retry_count + 1
            )

            # Schedule another attempt or permanently fail the job.
            mark_email_job_failed(
                db,
                email_job,
                exc,
                retry_delay,
                expected_worker_id=WORKER_ID,
            )

    finally:
        # Stop the heartbeat when processing finishes or fails.
        heartbeat_task.cancel()

        try:
            # Wait until the heartbeat task has stopped.
            await heartbeat_task

        except asyncio.CancelledError:
            # Heartbeat cancellation is expected here.
            pass

        except Exception:
            # Log unexpected errors raised by the heartbeat.
            logger.exception(
                "Heartbeat task failed for email job %s",
                outbox_id,
            )

    # Acknowledge the Redis message after recording the result.
    await acknowledge_email_job(message_id)

    
'''
Important
- XREADGROUP reads new messages.
- XAUTOCLAIM recovers abandoned pending messages.
- XACK acknowledges messages after processing.
'''
#Purpose: Handle messages that were delivered to a worker but never acknowledged because the worker crashed or stopped unexpectedly.
async def recover_pending_email_jobs(  # Recover messages abandoned by another worker
    min_idle_time_ms: int = 60000,  # Recover messages idle for at least 60 seconds
    #This means Redis can transfer a pending message to another worker if it has remained idle for at least 60 seconds.
    batch_size: int = 10  # Recover up to 10 messages at a time
) -> list[Any]:
    result = await redis_client.xautoclaim(  # Ask Redis to transfer abandoned messages to this worker
        name=EMAIL_OUTBOX_STREAM,  # Specify the Redis Stream
        groupname=EMAIL_OUTBOX_GROUP,  # Specify the consumer group
        consumername=CONSUMER_NAME,  # Assign recovered messages to this worker
        min_idle_time=min_idle_time_ms,  # Require messages to be idle for at least 60 seconds
        start_id="0-0",  # Start scanning pending messages from the beginning
        count=batch_size  # Limit the number of recovered messages
    )

    return result[1]  # Return the recovered messages
    #List of messages means Recovered messages
          

#Purpose: So far, we can read messages and process one message at a time. Now we need a function that takes multiple messages and sends each one to process_email_message().
async def process_email_messages(  # Process multiple Redis email messages
    db: Session,  # Receive the PostgreSQL database session
    messages: list  # Receive a list of Redis messages
) -> None:
    for message_id, message_data in messages:  # Loop through each Redis message
        try:  # Handle errors for this individual message
            await process_email_message(  # Process the current email message
                db,  # Pass the PostgreSQL session
                message_id,  # Pass the Redis message ID
                message_data  # Pass the Redis message fields
            )

        except Exception:  # Catch unexpected errors while processing this message
            db.rollback()  # Roll back any unfinished database transaction
            logger.exception("Unexpected error processing Redis message %s", message_id)  # Log the failure



#Purpose: Every time the worker processes email messages, it needs a PostgreSQL database session to fetch jobs, retrieve users and update delivery statuses.
async def run_email_worker() -> None:  # Keep the email worker running continuously
    await create_email_consumer_group()  # Ensure the Redis consumer group exists

    while True:  # Repeat continuously to check for email jobs
        db = SessionLocal()  # Create a new PostgreSQL session

        try:
            recovered_messages = await recover_pending_email_jobs()  # Recover messages abandoned by another worker

            if recovered_messages:  # Check whether any abandoned messages were recovered
                await process_email_messages(db, recovered_messages)  # Process recovered messages

            new_messages = await read_email_jobs()  # Read new messages from Redis

            if new_messages:  # Check whether Redis returned new messages
                await process_email_messages(db, new_messages)  # Process the new messages

        except asyncio.CancelledError:  # Handle an intentional worker shutdown
            raise  # Allow the shutdown signal to propagate

        except Exception:  # Catch unexpected errors so the worker can continue
            db.rollback()  # Undo any unfinished database transaction
            logger.exception("Unexpected error in email worker loop")  # Record the error

        finally:
            db.close()  # Release the PostgreSQL session


#Purpose of renew_worker_lease(): This function tells PostgreSQL that a 
# particular worker is still processing an email job. 
# It extends the worker's lease by 60 seconds every 20 seconds.
async def renew_worker_lease(outbox_id: int) -> None:
    # Keep renewing the lease until this heartbeat task is cancelled.
    while True:
        await asyncio.sleep(WORKER_HEARTBEAT_SECONDS)  # Wait 20 seconds before renewing

        db = SessionLocal()  # Create a separate database session for this heartbeat

        try:
            current_time = datetime.now(timezone.utc)  # Get the current UTC time

            statement = (
                select(EmailOutbox)  # Find the email job
                .where(
                    EmailOutbox.id == outbox_id,  # Match the current email job
                    EmailOutbox.status == "PROCESSING",  # Renew only jobs still processing
                    EmailOutbox.worker_id == WORKER_ID,  # Renew only this worker's lease
                )
                .with_for_update()  # Lock the row while updating its lease
            )

            email_job = db.scalar(statement)  # Retrieve the matching email job

            if email_job is None:  # Check whether this worker still owns the job
                logger.warning(
                    "Worker %s no longer owns email job %s",
                    WORKER_ID,
                    outbox_id,
                )
                return  # Stop heartbeat if ownership has changed

            email_job.worker_lease_expires_at = (
                current_time + timedelta(seconds=WORKER_LEASE_SECONDS)
            )  # Extend the lease by another 60 seconds

            db.commit()  # Save the renewed lease in PostgreSQL

        except Exception:
            db.rollback()  # Undo the failed database transaction
            logger.exception(
                "Failed to renew lease for email job %s; heartbeat will retry",
                outbox_id,
            )  # Record the error without permanently stopping the heartbeat

        finally:
            db.close()  # Always close the heartbeat's database session


'''
generate_email_change_otp() will:
- Generate a six-digit OTP.
- Store only its HMAC-SHA256 hash in PostgreSQL.
- Set its expiry to five minutes.
- Invalidate any previous unused OTP for that user.
- Return the plain OTP so the worker can include it in the email.
'''

def generate_email_change_otp(
    db: Session,  # Receive the synchronous database session.
    user: User,  # Receive the user requesting the email change.
    new_email: str,  # Receive the new email address.
) -> str:
    # Lock the user row to prevent concurrent OTP generation.
    db.execute(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
    )

    # Find and lock previous unused email-change OTP records.
    previous_tokens = (
        db.execute(
            select(EmailChangeToken)
            .where(
                EmailChangeToken.user_id == user.id,
                EmailChangeToken.used_at.is_(None),
            )
            .order_by(EmailChangeToken.id)  # Lock OTP records in a consistent order.
            .with_for_update()  # Lock the selected OTP records.
        )
        .scalars()
        .all()
    )

    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    # Invalidate previous unused OTP records.
    for token in previous_tokens:
        token.used_at = current_time

    # Generate a secure six-digit OTP.
    otp = f"{secrets.randbelow(1_000_000):06d}"

    # Generate an HMAC-SHA256 hash of the OTP.
    otp_hash = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        otp.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    # Create the OTP record with a five-minute expiry.
    email_change_token = EmailChangeToken(
        user_id=user.id,
        new_email=new_email,
        otp_hash=otp_hash,
        expires_at=current_time + timedelta(minutes=5),
    )

    # Add the new OTP record to the current transaction.
    db.add(email_change_token)

    # Flush changes without committing the transaction.
    db.flush()

    # Return the plain OTP for email delivery.
    return otp



async def send_email_change_email_job(
    db: Session,  # Receive the database session.
    email_job: EmailOutbox,  # Receive the email-change email job.
) -> User:
    # Find and lock the User associated with this email job.
    user = get_email_job_user(db, email_job.user_id)

    # Stop if the User no longer exists.
    if user is None:
        raise ValueError("User associated with email job was not found")

    # Do not send email-change emails to inactive accounts.
    if not user.is_active:
        raise ValueError("User account is inactive")

    # Do not send email-change emails to unverified accounts.
    if not user.is_verified:
        raise ValueError("User email is not verified")

    # Generate a new OTP for the requested email address.
    raw_otp = generate_email_change_otp(
        db,
        user,
        email_job.recipient,
    )

    # Build the email containing the new email address and OTP.
    subject, body, html_body = build_email_change_email(
        user,
        email_job.recipient,
        raw_otp,
    )

    # Commit the OTP record before attempting email delivery.
    db.commit()

    # Run the blocking SMTP operation in a separate thread.
    await asyncio.to_thread(
        send_email,
        email_job.recipient,
        subject,
        body,
        html_body,
    )

    # Return the User after the email has been submitted.
    return user


def generate_account_deletion_otp(db: Session, user: User) -> str:
    # Get the current UTC time.
    now = datetime.now(timezone.utc)

    # Lock previous unused account-deletion OTP records for this user.
    previous_otps = db.execute(
        select(AccountDeletionOTP)
        .where(
            AccountDeletionOTP.user_id == user.id,
            AccountDeletionOTP.used_at.is_(None),
        )
        .order_by(AccountDeletionOTP.id)
        .with_for_update()
    ).scalars().all()

    # Mark previous unused OTPs as used so they cannot be reused.
    for previous_otp in previous_otps:
        previous_otp.used_at = now

    # Generate a cryptographically secure six-digit OTP.
    otp = f"{secrets.randbelow(1_000_000):06d}"

    # Create an HMAC-SHA256 hash using the application's secret key.
    otp_hash = hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        otp.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    # Create the new OTP database record.
    account_deletion_otp = AccountDeletionOTP(
        user_id=user.id,  # Associate the OTP with the account owner.
        otp_hash=otp_hash,  # Store the hash instead of the actual OTP.
        expires_at=now + timedelta(minutes=5),  # Expire the OTP after five minutes.
    )

    # Add the new OTP record to the current database transaction.
    db.add(account_deletion_otp)

    # Send pending database changes to PostgreSQL without committing.
    db.flush()

    # Return the original OTP so the email worker can send it.
    return otp


async def send_account_deletion_email_job(
    db: Session,  # Receive the database session.
    email_job: EmailOutbox,  # Receive the account-deletion email job.
) -> User:
    # Find and lock the User associated with this email job.
    user = get_email_job_user(db, email_job.user_id)

    # Stop if the User no longer exists.
    if user is None:
        raise ValueError("User associated with email job was not found")

    # Do not send account-deletion emails to inactive accounts.
    if not user.is_active:
        raise ValueError("User account is inactive")

    # Do not send account-deletion emails to unverified accounts.
    if not user.is_verified:
        raise ValueError("User email is not verified")

    # Ensure the recipient is still the user's registered email address.
    if email_job.recipient.strip().lower() != user.email.strip().lower():
        raise ValueError("Account-deletion email recipient does not match registered email")

    # Generate a new six-digit OTP and save its hash in PostgreSQL.
    raw_otp = generate_account_deletion_otp(db, user)

    # Build the account-deletion email containing the OTP.
    subject, body, html_body = build_account_deletion_email(
        user,
        raw_otp,
    )

    # Commit the OTP record before attempting email delivery.
    db.commit()

    # Run the blocking SMTP operation in a separate thread.
    await asyncio.to_thread(
        send_email,
        user.email,
        subject,
        body,
        html_body,
    )

    # Return the User after the email has been submitted.
    return user


#Purpose: We have created run_email_worker(), but Python needs an entry point to start that function when we run the worker file directly.
if __name__ == "__main__":  # Check whether this file is being run directly
    asyncio.run(run_email_worker())  # Start the asynchronous email worker loop  
    
    
      