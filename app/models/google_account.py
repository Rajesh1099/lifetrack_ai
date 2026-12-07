
# Import datetime so we can store when the Google account was linked or updated.
from datetime import datetime

# Import SQLAlchemy column types and database helpers.
from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func

# Import tools for defining database fields and relationships.
from sqlalchemy.orm import Mapped, mapped_column, relationship

# Import the common Base class used by all database models.
from app.database.base import Base


# Define the GoogleAccount database model.
class GoogleAccount(Base):

    # Tell SQLAlchemy the database table name for this model.
    __tablename__ = "google_accounts"

    '''
    __table_args__: A special SQLAlchemy setting for additional database table rules.
UniqueConstraint: Tells the database that duplicate values are not allowed for the specified column.
"user_id": The column that must contain unique values.
name: The name given to this database constraint. It helps us identify it in database errors and migrations.
    '''
    
    # Add database rules that involve multiple columns.
    __table_args__ = (
        # Allow only one Google account to be linked to each LifeTrack AI user.
        UniqueConstraint("user_id", name="uq_google_accounts_user_id"),
    )

    # Store the unique ID of this GoogleAccount database record.
    id: Mapped[int] = mapped_column(primary_key=True)

    # Store the ID of the LifeTrack AI user who owns this Google identity.
    # ForeignKey connects this field to the users table.
    # CASCADE deletes this Google identity record if its LifeTrack AI user is deleted.
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    # Store Google's stable user identifier, called "sub".
    # Unique prevents the same Google identity from linking to multiple users.
    # Index helps the database find a Google identity faster during login.
    google_sub: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )

    # Store the email address returned by Google when the identity is verified.
    # This is the Google identity's email, not necessarily the LifeTrack AI primary email.
    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    # Store the date and time when this Google identity was first linked.
    # The database automatically fills this field when a record is created.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Store the date and time when this Google identity record was last updated.
    # onupdate automatically changes the timestamp when the record is updated.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Create a Python relationship to the corresponding LifeTrack AI User object.
    # back_populates connects this relationship to User.google_account.
    user = relationship("User", back_populates="google_account")
