'''
The purpose of email_dispatcher.py is to transfer eligible email jobs from PostgreSQL to Redis Streams.
Think of it as a bridge between PostgreSQL and Redis.
'''

from app.models.user import User  # Access user records

from sqlalchemy import select,or_, update  # Build SELECT queries, OR conditions, and UPDATE queries  

from sqlalchemy.orm import Session  # Work with PostgreSQL using SQLAlchemy

from app.core.redis import redis_client  # Access the shared Redis connection

from app.core.redis_constants import EMAIL_OUTBOX_STREAM  # Import the Redis Stream name

from app.models.email_outbox import EmailOutbox  # Access email job records

from app.services.email_retry_service import get_email_retry_delay, mark_email_job_failed

from datetime import datetime, timezone, timedelta  # Work with current time and lease duration
from uuid import uuid4  # Generate a unique dispatcher ID
import logging  # Import logging to record dispatcher errors
import asyncio  # Provide sleep between dispatcher cycles
from app.database.session import SessionLocal  # Create PostgreSQL sessions for the dispatcher

logger = logging.getLogger(__name__)  # Create a logger for this module


#Purpose: Convert a PostgreSQL email job into a Redis Stream message so that an email worker can process it later.
    
async def publish_email_job(outbox_id: int) -> None:
    await redis_client.xadd(
        EMAIL_OUTBOX_STREAM,
        {
            "outbox_id": str(outbox_id)
        }
    )


#Purpose: Fetch eligible jobs from PostgreSQL, publish them to Redis, and update their published_at timestamp.
async def dispatch_pending_email_jobs(
    db: Session  # Receive the PostgreSQL database session
) -> int:  # Return the number of successfully published jobs

    job_ids, dispatcher_id = claim_pending_email_jobs(db)  # Claim eligible jobs and get their IDs

    if not job_ids:  # Check whether any jobs were claimed
        return 0  # Return zero when there are no jobs

    published_count = 0  # Track successfully published jobs

    for outbox_id in job_ids:  # Process each claimed job separately

        try:  # Handle Redis publication errors for this job

          await publish_email_job(outbox_id)  # Publish the job ID to Redis

        except Exception:  # Catch Redis connection or publication errors
            
           logger.exception(  # Record the error with its traceback
            "Failed to publish email outbox job %s to Redis", outbox_id
        )

           continue  # Skip this job and allow the next job to be processed

        statement = (
            update(EmailOutbox)  # Prepare an UPDATE query for the email outbox
            .where(
                EmailOutbox.id == outbox_id,  # Match the current email job
                EmailOutbox.claimed_by == dispatcher_id,  # Ensure this dispatcher still owns the claim
                EmailOutbox.status == "PENDING",  # Update only pending jobs
                EmailOutbox.published_at.is_(None)  # Update only jobs not already published
            )
            .values(
                published_at=datetime.now(timezone.utc),  # Record the successful publication time
                claimed_by=None,  # Release the dispatcher claim
                claim_expires_at=None  # Clear the lease expiry
            )
        )

        try:  # Handle PostgreSQL update errors
            result = db.execute(statement)  # Execute the UPDATE query

            db.commit()  # Commit this job's update independently

            if result.rowcount == 1:  # Check whether exactly one job was updated
                published_count += 1  # Count this successfully recorded publication

        except Exception:  # Catch database update errors
            db.rollback()  # Roll back the current database transaction
            raise  # Pass the error to the caller

    return published_count  # Return the number of successfully recorded publications
                


def claim_pending_email_jobs(
    db: Session,  # Receive the PostgreSQL database session.
    batch_size: int = 100,  # Claim at most 100 email jobs at once.
) -> tuple[list[int], str]:  # Return claimed job IDs and dispatcher ID.

    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    # Generate a unique identity for this dispatcher.
    dispatcher_id = str(uuid4())

    # Give this dispatcher claim a two-minute validity period.
    lease_expiry = current_time + timedelta(minutes=2)

    # Build a query to find email jobs eligible for publishing.
    statement = (
        select(EmailOutbox)
        .where(
            EmailOutbox.status == "PENDING",  # Only select pending jobs.
            EmailOutbox.next_attempt_at <= current_time,  # Only select jobs whose retry time has arrived.
            EmailOutbox.published_at.is_(None),  # Only select jobs not currently published.
            or_(
                EmailOutbox.claimed_by.is_(None),  # Include jobs without an existing claim.
                EmailOutbox.claim_expires_at <= current_time,  # Include jobs with expired claims.
            ),
        )
        # Lock jobs in a consistent order to avoid inconsistent multi-row locking.
        .order_by(
            EmailOutbox.created_at.asc(),
            EmailOutbox.id.asc(),
        )
        .limit(batch_size)  # Limit the number of jobs claimed in this batch.
        .with_for_update(skip_locked=True)  # Skip jobs locked by another dispatcher.
        .execution_options(populate_existing=True)  # Refresh existing SQLAlchemy objects.
    )

    # Execute the query and retrieve the locked email jobs.
    jobs = db.scalars(statement).all()

    # Collect job IDs before committing the transaction.
    job_ids = [job.id for job in jobs]

    # Assign the selected jobs to this dispatcher.
    for job in jobs:
        job.claimed_by = dispatcher_id  # Record the dispatcher identity.
        job.claim_expires_at = lease_expiry  # Record when its claim expires.

    # Save all claims and release the database row locks.
    db.commit()

    # Return the claimed job IDs and dispatcher identity.
    return job_ids, dispatcher_id



#Purpose: This loop continuously checks PostgreSQL for pending email jobs and sends eligible jobs to Redis.
async def run_email_dispatcher() -> None:
    while True:  # Keep the dispatcher running continuously

        db = SessionLocal()  # Create a new PostgreSQL session

        try:
            recovered_count = recover_stuck_processing_email_jobs(db)  # Recover jobs abandoned by crashed workers

            if recovered_count:  # Check whether any jobs were recovered
                logger.warning(  # Log the recovery information
                    "Recovered %s stuck email jobs",
                    recovered_count
                )

            published_count = await dispatch_pending_email_jobs(db)  # Publish eligible jobs to Redis

            if published_count:  # Check whether any jobs were published
                logger.info(  # Log the publication information
                    "Published %s email jobs to Redis",
                    published_count
                )

        except asyncio.CancelledError:  # Handle intentional dispatcher shutdown
            raise  # Allow the shutdown signal to propagate

        except Exception:  # Handle unexpected dispatcher errors
            db.rollback()  # Undo unfinished database transactions
            logger.exception("Unexpected error in email dispatcher loop")  # Log the error

        finally:
            db.close()  # Release the PostgreSQL session

        await asyncio.sleep(5)  # Wait five seconds before the next cycle




def recover_stuck_processing_email_jobs(db: Session) -> int:
    """
    Recover email jobs abandoned by crashed workers.

    Lock order:
    1. User
    2. EmailOutbox
    """

    # Get the current UTC time.
    current_time = datetime.now(timezone.utc)

    # Find IDs of jobs whose worker leases have expired or are missing.
    statement = (
        select(EmailOutbox.id)
        .where(
            EmailOutbox.status == "PROCESSING",
            or_(
                EmailOutbox.worker_lease_expires_at.is_(None),
                EmailOutbox.worker_lease_expires_at <= current_time,
            ),
        )
    )

    # Collect potentially abandoned job IDs without locking them.
    stuck_job_ids = db.scalars(statement).all()

    # Count successfully recovered jobs.
    recovered_count = 0

    # Process each potentially abandoned job separately.
    for job_id in stuck_job_ids:

        try:
            # Read the associated User ID without acquiring a row lock.
            user_id = db.scalar(
                select(EmailOutbox.user_id)
                .where(
                    EmailOutbox.id == job_id,
                    EmailOutbox.status == "PROCESSING",
                )
            )

            # Skip if the job no longer exists or is no longer processing.
            if user_id is None:
                db.rollback()
                continue

            # Lock the User first to follow the standard locking order.
            user = db.scalar(
                select(User)
                .where(User.id == user_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )

            # Get the current time again after waiting for the User lock.
            current_time = datetime.now(timezone.utc)

            # Lock EmailOutbox only after acquiring the User lock.
            email_job = db.scalar(
                select(EmailOutbox)
                .where(
                    EmailOutbox.id == job_id,
                    EmailOutbox.status == "PROCESSING",
                    EmailOutbox.user_id == user_id,
                    or_(
                        EmailOutbox.worker_lease_expires_at.is_(None),
                        EmailOutbox.worker_lease_expires_at <= current_time,
                    ),
                )
                .with_for_update(skip_locked=True)
                .execution_options(populate_existing=True)
            )

            # Skip if another transaction changed or locked the job.
            if email_job is None:
                db.rollback()
                continue

            # Record why the email job is being recovered.
            error = RuntimeError(
                "Email worker crashed or its processing lease expired"
            )

            # Calculate the delay before the next retry.
            retry_delay = get_email_retry_delay(
                email_job.retry_count + 1
            )

            # Apply existing retry limits and scheduling rules.
            # The User and EmailOutbox locks are already acquired in order.
            mark_email_job_failed(
                db,
                email_job,
                error,
                retry_delay,
            )

            # Count this successfully handled recovery.
            recovered_count += 1

        except Exception:
            # Roll back locks and unfinished changes for this job.
            db.rollback()

            # Log the recovery failure and continue with other jobs.
            logger.exception(
                "Failed to recover stuck email job %s",
                job_id,
            )

    # Return the number of recovered jobs.
    return recovered_count



if __name__ == "__main__":  # Check whether this file is being run directly
    asyncio.run(run_email_dispatcher())  # Start the asynchronous dispatcher loop        