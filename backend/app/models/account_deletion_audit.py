'''
Purpose of this file: Store a permanent history of account deletions, even after the corresponding user account is removed.
Fields we will store
Field	Why we need it
id	Unique audit record ID
user_id	Original user ID, retained as historical reference
email	Email address at the time of deletion
account_created_at	When the original account was registered
deleted_at	When the account was deleted
'''


from datetime import datetime  # Import the datetime type for timestamp fields.

from sqlalchemy import String, DateTime  # Import database column types.
from sqlalchemy.orm import Mapped, mapped_column  # Import SQLAlchemy typed column definitions.

from app.database.base import Base  # Import the shared SQLAlchemy model base.


class AccountDeletionAudit(Base):  # Define the permanent account-deletion history model.
    __tablename__ = "account_deletion_audits"  # Set the PostgreSQL table name.

    id: Mapped[int] = mapped_column(primary_key=True)  # Store the unique audit record ID.

    user_id: Mapped[int] = mapped_column(nullable=False, index=True)  # Store the original user ID without a foreign key.

    email: Mapped[str] = mapped_column(String(255), nullable=False, index=True)  # Store the email address used by the deleted account.

    account_created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)  # Store when the original account was created.

    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)  # Store when the account deletion was completed.
