'''
Functions we need
Function	Responsibility
create_income_source	Create a source
get_income_source	Get one source belonging to the user
get_income_sources	List the user's sources
update_income_source	Update a source
'''


from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.income_source import IncomeSource
from app.models.income_record import IncomeRecord


def create_income_source(
    db: Session,
    user_id: int,
    source_data: dict,
) -> IncomeSource:
    """
    Create an income source for the authenticated user.

    user_id comes from the authenticated session, not the request body.
    """

    income_source = IncomeSource(
        user_id=user_id,
        **source_data,
    )

    try:
        db.add(income_source)
        db.commit()
        db.refresh(income_source)

        return income_source

    except Exception:
        db.rollback()
        raise


def get_income_source(
    db: Session,
    user_id: int,
    income_source_id: int,
) -> IncomeSource | None:
    """
    Retrieve one income source belonging to the specified user.
    """

    return (
        db.query(IncomeSource)
        .filter(
            IncomeSource.id == income_source_id,
            IncomeSource.user_id == user_id,
        )
        .first()
    )


def get_income_sources(
    db: Session,
    user_id: int,
    active_only: bool = False,
) -> list[IncomeSource]:
    """
    Retrieve all income sources belonging to the specified user.

    When active_only is True, return only active sources.
    """

    query = db.query(IncomeSource).filter(
        IncomeSource.user_id == user_id
    )

    if active_only:
        query = query.filter(IncomeSource.is_active.is_(True))

    return query.order_by(IncomeSource.created_at.desc()).all()


def update_income_source(
    db: Session,
    user_id: int,
    income_source_id: int,
    update_data: dict,
) -> IncomeSource | None:
    """
    Update an income source owned by the specified user.
    """

    income_source = get_income_source(
        db=db,
        user_id=user_id,
        income_source_id=income_source_id,
    )

    if income_source is None:
        return None

    try:
        allowed_fields = {
            "name",
            "source_type",
            "description",
            "is_active",
        }

        for field, value in update_data.items():
            if field not in allowed_fields:
                raise ValueError(f"Field '{field}' cannot be updated.")

            setattr(income_source, field, value)

        db.commit()
        db.refresh(income_source)

        return income_source

    except Exception:
        db.rollback()
        raise



def delete_income_source(
    db: Session,
    user_id: int,
    income_source_id: int,
) -> bool:
    """
    Delete an income source belonging to the specified user.

    An income source cannot be deleted if income records
    are associated with it.

    Returns True if deleted, or False if not found.
    """

    # Step 1: Retrieve the income source belonging to this user.
    income_source = get_income_source(
        db=db,
        user_id=user_id,
        income_source_id=income_source_id,
    )

    # Step 2: Stop if the source does not exist or is not owned by this user.
    if income_source is None:
        return False

    # Step 3: Check whether any income records reference this source.
    existing_record = db.scalar(
        select(IncomeRecord.id)
        .where(
            IncomeRecord.income_source_id == income_source_id
        )
        .limit(1) #min 1 record
    )

    # Step 4: Prevent deletion if dependent income records exist.
    if existing_record is not None:
        raise ValueError(
            "Cannot delete this income source because income records exist."
        )

    try:
        # Step 5: Mark the income source for deletion.
        db.delete(income_source)

        # Step 6: Commit the deletion to PostgreSQL.
        db.commit()

        return True

    except Exception:
        # Undo the transaction if deletion fails.
        db.rollback()
        raise
