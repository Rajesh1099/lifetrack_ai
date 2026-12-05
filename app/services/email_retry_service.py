
"""
Purpose: Shared email retry logic for the email worker and dispatcher.

This file controls retry delays, retry limits, registration expiry,
and what happens when an email delivery attempt fails.
"""

from datetime import datetime, timezone, timedelta  # Work with UTC time and retry schedules

from sqlalchemy import select  # Build database SELECT queries
from sqlalchemy.orm import Session  # Work with PostgreSQL sessions

from app.models.email_outbox import EmailOutbox  # Access email job records
from app.models.user import User  # Access user registration information


EMAIL_RETRY_DELAYS = [30, 60, 120, 300, 600]  # Retry after 30 seconds, 1, 2, 5 and 10 minutes

MAX_EMAIL_RETRIES = 5  # Allow five automatic retries after the initial attempt


def get_email_job_user(db: Session, user_id: int) -> User | None:
    """Fetch the user associated with an email job."""

    statement = select(User).where(User.id == user_id)  # Find the user using their ID

    user = db.scalar(statement)  # Execute the query and retrieve the user

    return user  # Return the user or None if the user does not exist


def is_registration_valid(user: User) -> bool:
    """Check whether the user's registration window is still active."""

    if user.verification_expires_at is None:  # Check whether an expiry time exists
        return False  # Treat missing expiry as invalid

    current_time = datetime.now(timezone.utc)  # Get the current UTC time

    return user.verification_expires_at > current_time  # Return True only if registration has not expired


def is_email_job_valid(email_job: EmailOutbox, user: User) -> bool:
    """Check whether an email job is eligible for retry."""

    if email_job.email_type == "VERIFICATION":  # Check whether this is a verification email
        return is_registration_valid(user)  # Require an active registration window

    if email_job.email_type == "PASSWORD_RESET":  # Check whether this is a password-reset email
        return True  # Do not apply registration expiry to password-reset emails
    
    if email_job.email_type == "EMAIL_CHANGE":  # Check whether this is an email change
        return True  
    return False  # Reject unsupported email types


def get_email_retry_delay(retry_count: int) -> int:
    """Calculate the retry delay using the number of failed attempts."""

    retry_index = retry_count - 1  # Convert the attempt count into a zero-based list index

    if retry_index >= len(EMAIL_RETRY_DELAYS):  # Check whether the retry count exceeds configured delays
        return EMAIL_RETRY_DELAYS[-1]  # Return the final configured delay as a fallback

    return EMAIL_RETRY_DELAYS[retry_index]  # Return the delay corresponding to this retry attempt


def mark_email_job_failed(
    db: Session,  # Receive the PostgreSQL database session
    email_job: EmailOutbox,  # Receive the email job that failed
    error: Exception,  # Receive the actual exception
    retry_delay_seconds: int  # Receive the delay before the next retry
) -> None:
    """Record a failure and schedule a retry or permanently fail the job."""

    email_job.retry_count += 1  # Increase the number of failed delivery attempts

    email_job.last_error = str(error)[:2000]  # Store the error within the database column limit

    if email_job.retry_count > MAX_EMAIL_RETRIES:  # Check whether all retry attempts have been exhausted
        email_job.status = "FAILED"  # Permanently stop retrying this email
        email_job.published_at = None  # Clear the Redis publication timestamp
        email_job.claimed_by = None  # Clear the dispatcher claim
        email_job.claim_expires_at = None  # Clear the dispatcher claim expiry
        email_job.worker_id = None  # Clear the worker identity
        email_job.worker_lease_expires_at = None  # Clear the worker lease
        db.commit()  # Save the permanent failure
        return  # Stop without scheduling another retry

    user = get_email_job_user(db, email_job.user_id)  # Fetch the user associated with this email job

    if user is None or not is_email_job_valid(email_job, user):  # Check whether the user and email job are valid
        email_job.status = "FAILED"  # Permanently stop retrying this email
        email_job.published_at = None  # Clear the Redis publication timestamp
        email_job.claimed_by = None  # Clear the dispatcher claim
        email_job.claim_expires_at = None  # Clear the dispatcher claim expiry
        email_job.worker_id = None  # Clear the worker identity
        email_job.worker_lease_expires_at = None  # Clear the worker lease
        db.commit()  # Save the permanent failure
        return  # Stop without scheduling another retry

    current_time = datetime.now(timezone.utc)  # Get the current UTC time

    next_attempt_at = current_time + timedelta(seconds=retry_delay_seconds)  # Calculate the next retry time

    if (
        email_job.email_type == "VERIFICATION"  # Apply registration expiry only to verification emails
        and next_attempt_at >= user.verification_expires_at  # Check whether retry would happen after registration expires
    ):
        email_job.status = "FAILED"  # Permanently stop retrying this email
        email_job.published_at = None  # Clear the Redis publication timestamp
        email_job.claimed_by = None  # Clear the dispatcher claim
        email_job.claim_expires_at = None  # Clear the dispatcher claim expiry
        email_job.worker_id = None  # Clear the worker identity
        email_job.worker_lease_expires_at = None  # Clear the worker lease
        db.commit()  # Save the permanent failure
        return  # Stop without scheduling another retry

    email_job.status = "PENDING"  # Return the failed job to PENDING so the dispatcher can retry it

    email_job.next_attempt_at = next_attempt_at  # Schedule the next retry

    email_job.published_at = None  # Allow the dispatcher to publish the job again

    email_job.claimed_by = None  # Clear the dispatcher claim

    email_job.claim_expires_at = None  # Clear the dispatcher claim expiry

    email_job.worker_id = None  # Clear the worker identity because this attempt has ended

    email_job.worker_lease_expires_at = None  # Clear the old worker lease before the next attempt

    db.commit()  # Save the failure details and retry schedule
