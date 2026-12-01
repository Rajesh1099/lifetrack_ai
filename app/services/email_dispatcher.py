'''
The purpose of email_dispatcher.py is to transfer eligible email jobs from PostgreSQL to Redis Streams.
Think of it as a bridge between PostgreSQL and Redis.
'''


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
    db: Session,  # Receive the PostgreSQL database session
    batch_size: int = 100  # Claim at most 100 jobs at once
) -> tuple[list[int], str]:  # Return claimed job IDs and dispatcher ID

    current_time = datetime.now(timezone.utc)  # Get the current UTC time

    dispatcher_id = str(uuid4())  # Generate a unique ID for this dispatcher claim

    lease_expiry = current_time + timedelta(minutes=2)  # Set the claim expiry two minutes from now

    statement = (
        select(EmailOutbox)  # Select email job records
        .where(
            EmailOutbox.status == "PENDING",  # Select jobs waiting for processing
            EmailOutbox.next_attempt_at <= current_time,  # Select jobs ready for processing
            EmailOutbox.published_at.is_(None),  # Select jobs not yet published to Redis
            or_(
                EmailOutbox.claimed_by.is_(None),  # Select jobs that have never been claimed
                EmailOutbox.claim_expires_at <= current_time  # Select jobs whose previous claim expired
            )
        )
        .order_by(EmailOutbox.created_at.asc())  # Select older jobs first
        .limit(batch_size)  # Limit the number of selected jobs
        .with_for_update(skip_locked=True)  # Lock selected rows and skip rows locked by other dispatchers
    )

    jobs = db.scalars(statement).all()  # Execute the query and retrieve selected jobs

    job_ids = [job.id for job in jobs]  # Collect job IDs before committing

    for job in jobs:  # Assign every selected job to this dispatcher
        job.claimed_by = dispatcher_id  # Record which dispatcher owns this job
        job.claim_expires_at = lease_expiry  # Record when this claim expires

    db.commit()  # Save the claims in PostgreSQL and release row locks

    return job_ids, dispatcher_id  # Return claimed job IDs and dispatcher identity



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
    Purpose: Recover email jobs abandoned by crashed workers.

    Jobs are recovered when their worker lease has expired
    or when an older PROCESSING job has no recorded lease.
    """

    current_time = datetime.now(timezone.utc)  # Get the current UTC time

    # Find IDs of PROCESSING jobs whose worker lease has expired or is missing
    statement = (
        select(EmailOutbox.id)  # Select only email job IDs
        .where(
            EmailOutbox.status == "PROCESSING",  # Find jobs currently being processed
            or_(
                EmailOutbox.worker_lease_expires_at.is_(None),  # Include jobs without a recorded lease
                EmailOutbox.worker_lease_expires_at <= current_time  # Include jobs with expired leases
            )
        )
    )

    stuck_job_ids = db.scalars(statement).all()  # Collect the matching job IDs

    recovered_count = 0  # Count jobs processed by recovery

    for job_id in stuck_job_ids:  # Process each potentially abandoned job separately

        # Lock the job and verify that its lease is still expired
        lock_statement = (
            select(EmailOutbox)  # Select the complete email job
            .where(
                EmailOutbox.id == job_id,  # Select this specific job
                EmailOutbox.status == "PROCESSING",  # Confirm it is still processing
                or_(
                    EmailOutbox.worker_lease_expires_at.is_(None),  # Confirm the lease is still missing
                    EmailOutbox.worker_lease_expires_at <= current_time  # Confirm the lease is still expired
                )
            )
            .with_for_update(skip_locked=True)  # Lock it without waiting for another process
            .execution_options(populate_existing=True)  # Refresh its latest database values
        )

        email_job = db.scalar(lock_statement)  # Fetch and lock the job

        if email_job is None:  # Skip if another process changed or locked the job
            continue

        error = RuntimeError(
            "Email worker crashed or its processing lease expired"
        )  # Record why the job is being recovered

        retry_delay = get_email_retry_delay(
            email_job.retry_count + 1
        )  # Calculate the next retry delay

        mark_email_job_failed(
            db,
            email_job,
            error,
            retry_delay
        )  # Apply retry limits, registration expiry and retry scheduling

        recovered_count += 1  # Count this recovered job

    return recovered_count  # Return the number of jobs handled by recovery


if __name__ == "__main__":  # Check whether this file is being run directly
    asyncio.run(run_email_dispatcher())  # Start the asynchronous dispatcher loop        