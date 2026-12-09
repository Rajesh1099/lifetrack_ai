'''
Field	Purpose
id	Unique email job ID
user_id	Links the job to the registered user
recipient	Email address receiving the message
email_type	Identifies the email type
status	PENDING, PROCESSING, SENT or FAILED
retry_count	Number of sending attempts
next_attempt_at	When the next retry is allowed
published_at	When the dispatcher published the job to Redis
sent_at	Successful sending timestamp
last_error	Stores the latest SMTP failure
created_at	Job creation timestamp
updated_at	Last job update timestamp
'''

from sqlalchemy import CheckConstraint

from datetime import datetime

from sqlalchemy import (
    String,
    DateTime,
    Integer,
    ForeignKey,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class EmailOutbox(Base):

    __tablename__ = "email_outbox"
    
    __table_args__ = (
        # Allow only supported email delivery statuses.
        CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'SENT', 'FAILED')",
            name="ck_email_outbox_status",
        ),

        CheckConstraint(
            "email_type IN ('VERIFICATION', 'PASSWORD_RESET', 'EMAIL_CHANGE', 'ACCOUNT_DELETION')",
            name="ck_email_outbox_email_type",
        ),

        # Prevent negative retry counts.
        CheckConstraint(
            "retry_count >= 0",
            name="ck_email_outbox_retry_count",
        ),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True
    )
    
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    recipient: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )
    
    email_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="PENDING",
        nullable=False,
        index=True
    )
    
    #When the dispatcher published the job to Redis
    published_at: Mapped[datetime | None] = mapped_column(  # Store when the dispatcher last published this job to Redis
        DateTime(timezone=True),  # Store the publication time with timezone information
        nullable=True  # NULL means the job has not been published yet
    )

    #When the email was successfully sent
    sent_at: Mapped[datetime | None] = mapped_column(  # Store when the email was successfully sent
        DateTime(timezone=True),  # Store the sending time with timezone information
        nullable=True  # NULL means the email has not been sent successfully
    )

    last_error: Mapped[str | None] = mapped_column(  # Store the latest error received during email sending
        String(2000),  # Allow up to 2000 characters for the error message
        nullable=True  # NULL means no sending error has occurred
    )

    #job creation time #When the email job was created
    created_at: Mapped[datetime] = mapped_column(  # Store when this email job was created
        DateTime(timezone=True),  # Store the creation time with timezone information
        server_default=func.now(),  # Let PostgreSQL set the current time automatically
        nullable=False  # Every job must have a creation time
    )

    #database update #When the email job was last modified
    updated_at: Mapped[datetime] = mapped_column(  # Store when this email job was last updated
        DateTime(timezone=True),  # Store the update time with timezone information
        server_default=func.now(),  # Set the current time when the job is created
        onupdate=func.now(),  # Update the time whenever SQLAlchemy updates this record
        nullable=False  # Every job must have an update time
    )
    
    
    claimed_by: Mapped[str | None] = mapped_column(  # Store the ID of the dispatcher that claimed this job
        String(100),  # Allow a dispatcher ID up to 100 characters
        nullable=True  # NULL means no dispatcher currently owns this job
    )

    claim_expires_at: Mapped[datetime | None] = mapped_column(  # Store when the dispatcher's claim expires
        DateTime(timezone=True),  # Store the expiry time with timezone information
        nullable=True  # NULL means no active lease exists
    )
    
    retry_count: Mapped[int] = mapped_column(  # Count how many email delivery attempts have failed
        Integer,  # Store the retry count as an integer
        default=0,  # Start every new email job with zero failures
        nullable=False  # Always maintain a retry count
    )

    next_attempt_at: Mapped[datetime] = mapped_column(  # Store when this email job becomes eligible for delivery
        DateTime(timezone=True),  # Store the retry time with timezone information
        server_default=func.now(),  # Make new jobs eligible immediately by default
        nullable=False,  # Every job must have an eligibility time
        index=True  # Help PostgreSQL find jobs that are ready for delivery
    )
    
    worker_id: Mapped[str | None] = mapped_column(  # Identify the worker currently processing this email
        String(100),  # Store the worker's unique ID
        nullable=True  # NULL means no worker currently owns the job
    )

    worker_lease_expires_at: Mapped[datetime | None] = mapped_column(  # Store when the worker's processing lease expires
        DateTime(timezone=True),  # Store the expiry time with timezone information
        nullable=True  # NULL means no active worker lease exists
    )
