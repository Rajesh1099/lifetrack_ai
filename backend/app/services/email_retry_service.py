
"""
Purpose: Shared email retry logic for the email worker and dispatcher.

This file controls retry delays, retry limits, registration expiry,
and what happens when an email delivery attempt fails.
"""
import logging
from datetime import datetime, timezone, timedelta  # Work with UTC time and retry schedules

from sqlalchemy import select  # Build database SELECT queries
from sqlalchemy.orm import Session  # Work with PostgreSQL sessions

from app.models.email_outbox import EmailOutbox  # Access email job records
from app.models.user import User  # Access user registration information

logger = logging.getLogger(__name__)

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

    # Verification emails require an active, unverified account
    # and a registration window that has not expired.
    if email_job.email_type == "VERIFICATION":
        return (
            user.is_active
            and not user.is_verified
            and is_registration_valid(user)
        )

    # Password-reset emails require an active, verified account.
    if email_job.email_type == "PASSWORD_RESET":
        return user.is_active and user.is_verified

    # Email-change emails require an active, verified account.
    if email_job.email_type == "EMAIL_CHANGE":
        return user.is_active and user.is_verified

    # Reject email types that this service does not support.
    return False


def get_email_retry_delay(retry_count: int) -> int:
    """Calculate the retry delay using the number of failed attempts."""

    # Reject retry counts that do not represent an actual failed attempt.
    if retry_count < 1:
        raise ValueError("Retry count must be at least 1")

    # Convert the retry count into a zero-based list index.
    retry_index = retry_count - 1

    # Use the final delay when all configured delays have been exhausted.
    if retry_index >= len(EMAIL_RETRY_DELAYS):
        return EMAIL_RETRY_DELAYS[-1]

    # Return the configured delay for this retry attempt.
    return EMAIL_RETRY_DELAYS[retry_index]


def mark_email_job_failed(
    db: Session,
    email_job: EmailOutbox,
    error: Exception,
    retry_delay_seconds: int,
    expected_worker_id: str | None = None,
) -> None:
    """Record a failure and schedule a retry or permanently fail the job."""

    # Save the User ID before refreshing the email job.
    user_id = email_job.user_id

    # Lock the User first to maintain the standard locking order.
    user = (
        db.query(User)
        .filter(User.id == user_id)
        .with_for_update()
        .populate_existing()
        .first()
    )

    # Lock and refresh the latest EmailOutbox record after locking User.
    locked_email_job = (
        db.query(EmailOutbox)
        .filter(EmailOutbox.id == email_job.id)
        .with_for_update()
        .populate_existing()
        .first()
    )

    # Stop if the email job no longer exists.
    if locked_email_job is None:
        raise ValueError("Email job not found")

    # Stop if another process has already changed its processing status.
    if locked_email_job.status != "PROCESSING":
        db.rollback()
        return

    # When called by a worker, verify that it still owns this job.
    if (
        expected_worker_id is not None
        and locked_email_job.worker_id != expected_worker_id
    ):
        db.rollback()
        logger.warning(
            "Worker %s no longer owns email job %s; failure update skipped",
            expected_worker_id,
            locked_email_job.id,
        )
        return

    # Increase the number of failed delivery attempts.
    locked_email_job.retry_count += 1

    # Store the error within the database column limit.
    locked_email_job.last_error = str(error)[:2000]

    # Permanently fail the job if all retry attempts are exhausted.
    if locked_email_job.retry_count > MAX_EMAIL_RETRIES:
        locked_email_job.status = "FAILED"
        locked_email_job.published_at = None
        locked_email_job.claimed_by = None
        locked_email_job.claim_expires_at = None
        locked_email_job.worker_id = None
        locked_email_job.worker_lease_expires_at = None
        db.commit()
        return

    # Permanently fail the job if its User no longer exists.
    if user is None:
        locked_email_job.status = "FAILED"
        locked_email_job.published_at = None
        locked_email_job.claimed_by = None
        locked_email_job.claim_expires_at = None
        locked_email_job.worker_id = None
        locked_email_job.worker_lease_expires_at = None
        db.commit()
        return

    # Check whether the User and email job are still valid.
    if not is_email_job_valid(locked_email_job, user):
        locked_email_job.status = "FAILED"
        locked_email_job.published_at = None
        locked_email_job.claimed_by = None
        locked_email_job.claim_expires_at = None
        locked_email_job.worker_id = None
        locked_email_job.worker_lease_expires_at = None
        db.commit()
        return

    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    # Calculate when the next delivery attempt should happen.
    next_attempt_at = current_time + timedelta(
        seconds=retry_delay_seconds
    )

    # Do not retry verification emails after registration expires.
    if (
        locked_email_job.email_type == "VERIFICATION"
        and next_attempt_at >= user.verification_expires_at
    ):
        locked_email_job.status = "FAILED"
        locked_email_job.published_at = None
        locked_email_job.claimed_by = None
        locked_email_job.claim_expires_at = None
        locked_email_job.worker_id = None
        locked_email_job.worker_lease_expires_at = None
        db.commit()
        return

    # Return the failed job to PENDING for another delivery attempt.
    locked_email_job.status = "PENDING"

    # Store the scheduled retry time.
    locked_email_job.next_attempt_at = next_attempt_at

    # Clear the Redis publication timestamp so the dispatcher can publish again.
    locked_email_job.published_at = None

    # Clear the dispatcher claim.
    locked_email_job.claimed_by = None
    locked_email_job.claim_expires_at = None

    # Clear the previous worker identity and lease.
    locked_email_job.worker_id = None
    locked_email_job.worker_lease_expires_at = None

    # Save the retry information.
    db.commit()
