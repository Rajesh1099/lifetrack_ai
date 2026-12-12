'''
Our Finance application will eventually have several API endpoints:
- Create a financial profile.
- View a financial profile.
- Update a financial profile.
- Add income sources.
- Record income.
- Manage expenses.
- Calculate cash flow and savings.
If we put all the database operations directly inside API endpoint functions, those endpoints will become large and difficult to maintain.

Instead, we use a layered architecture.

A user sends a request to create a financial profile.
1. FastAPI receives the request.
2. The API endpoint validates the authenticated user and request data.
3. The service handles profile creation.
4. SQLAlchemy communicates with PostgreSQL.
5. The API returns the result.
'''




from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.financial_profile import FinancialProfile


def create_financial_profile(
    db: Session,
    user_id: int,
    preferred_currency: str,
    financial_year_start_month: int,
) -> FinancialProfile:
    """
    Create one financial profile for a user.

    A user can have only one financial profile.
    """

    # Step 1: Check whether this user already has a financial profile.
    existing_profile = db.scalar(
        select(FinancialProfile).where(
            FinancialProfile.user_id == user_id
        )
    )

    # Step 2: Reject the request if a profile already exists.
    if existing_profile is not None:
        raise ValueError("Financial profile already exists.")

    # Step 3: Create a new SQLAlchemy model object.
    # This prepares the data but does not save it to PostgreSQL yet.
    profile = FinancialProfile(
        user_id=user_id,
        preferred_currency=preferred_currency,
        financial_year_start_month=financial_year_start_month,
    )

    try:
        # Step 4: Add the new object to the current database session.
        db.add(profile)

        # Step 5: Commit the transaction to save the profile in PostgreSQL.
        db.commit()

        # Step 6: Retrieve database-generated values such as ID and timestamps.
        db.refresh(profile)

        # Step 7: Return the saved financial profile.
        return profile

    except IntegrityError as exc:
        # Undo the failed transaction and reset the SQLAlchemy session.
        db.rollback()

        # The unique constraint protects against duplicate profiles.
        raise ValueError("Financial profile already exists.") from exc

    except Exception:
        # Undo the transaction if any other unexpected error occurs.
        db.rollback()
        raise


def get_financial_profile(
    db: Session,
    user_id: int,
) -> FinancialProfile | None:
    """
    Retrieve only the financial profile belonging to this user.

    Returns None if the user has not created a profile.
    """

    # Find a profile using the authenticated user's ID.
    profile = db.scalar(
        select(FinancialProfile).where(
            FinancialProfile.user_id == user_id
        )
    )

    # Return the profile, or None if no matching record exists.
    return profile


def update_financial_profile(
    db: Session,
    user_id: int,
    update_data: dict,
) -> FinancialProfile | None:
    """
    Update the financial profile belonging to this user.

    Only the fields supplied in update_data are changed.
    """

    # Step 1: Retrieve the profile belonging to this user.
    profile = get_financial_profile(
        db=db,
        user_id=user_id,
    )

    # Step 2: Stop if the user does not have a financial profile.
    if profile is None:
        return None

    try:
        # Step 3: Update only the fields supplied by the API.
        for field, value in update_data.items():
            setattr(profile, field, value)

        # Step 4: Save the updated profile in PostgreSQL.
        db.commit()

        # Step 5: Refresh the object with the latest database values.
        db.refresh(profile)

        # Step 6: Return the updated profile.
        return profile

    except Exception:
        # Roll back the transaction if the update fails.
        db.rollback()
        raise



def delete_financial_profile(
    db: Session,
    user_id: int,
) -> bool:
    """
    Delete the financial profile belonging to this user.

    Returns True if deleted, or False if no profile exists.
    """

    # Step 1: Retrieve the profile belonging to this user.
    profile = get_financial_profile(
        db=db,
        user_id=user_id,
    )

    # Step 2: If no profile exists, stop the operation.
    if profile is None:
        return False

    try:
        # Step 3: Mark the profile for deletion in SQLAlchemy.
        db.delete(profile)

        # Step 4: Commit the transaction to apply the deletion in PostgreSQL.
        db.commit()

        # Step 5: Return True to indicate successful deletion.
        return True

    except Exception:
        # If deletion fails, roll back the transaction.
        db.rollback()
        raise


