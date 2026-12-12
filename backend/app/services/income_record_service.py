'''
This service will manage actual income transactions.
Functions we need
Function	Responsibility
create_income_record	Record income received
get_income_record	Retrieve one transaction
get_income_records	List transactions
update_income_record	Update a transaction
'''



from sqlalchemy.orm import Session

from app.models.income_record import IncomeRecord
from app.models.income_source import IncomeSource


def create_income_record(
    db: Session,
    user_id: int,
    record_data: dict,
) -> IncomeRecord:
    """
    Create an income record for the authenticated user.

    First verify that the income source belongs to the user
    and is active.
    """

    income_source = (
        db.query(IncomeSource)
        .filter(
            IncomeSource.id == record_data["income_source_id"],
            IncomeSource.user_id == user_id,
        )
        .first()
    )

    if income_source is None:
        raise ValueError("Income source not found.")

    if not income_source.is_active:
        raise ValueError("Cannot record income against an inactive source.")
    
    # Ensure the income type matches the source category.
    validate_income_type(
       source_type=income_source.source_type,
       income_type=record_data["income_type"],
    )

    income_record = IncomeRecord(**record_data)

    try:
        db.add(income_record)
        db.commit()
        db.refresh(income_record)

        return income_record

    except Exception:
        db.rollback()
        raise


def get_income_record(
    db: Session,
    user_id: int,
    income_record_id: int,
) -> IncomeRecord | None:
    """
    Retrieve one income record belonging to the specified user.
    """

    return (
        db.query(IncomeRecord)
        .join(
            IncomeSource,
            IncomeRecord.income_source_id == IncomeSource.id,
        )
        .filter(
            IncomeRecord.id == income_record_id,
            IncomeSource.user_id == user_id,
        )
        .first()
    )


def get_income_records(
    db: Session,
    user_id: int,
    income_source_id: int | None = None,
) -> list[IncomeRecord]:
    """
    Retrieve income records belonging to the specified user.

    Optionally filter records by a particular income source.
    """

    query = (
        db.query(IncomeRecord)
        .join(
            IncomeSource,
            IncomeRecord.income_source_id == IncomeSource.id,
        )
        .filter(IncomeSource.user_id == user_id)
    )

    if income_source_id is not None:
        query = query.filter(
            IncomeRecord.income_source_id == income_source_id
        )

    return query.order_by(
        IncomeRecord.received_date.desc()
    ).all()



def update_income_record(
    db: Session,
    user_id: int,
    income_record_id: int,
    update_data: dict,
) -> IncomeRecord | None:
    """
    Update an income record owned by the specified user.

    Verify ownership and validate the final income source
    and income type before applying changes.
    """

    income_record = get_income_record(
        db=db,
        user_id=user_id,
        income_record_id=income_record_id,
    )

    if income_record is None:
        return None

    try:
        allowed_fields = {
            "income_source_id",
            "amount",
            "income_type",
            "received_date",
            "description",
        }

        # Start with the income source currently associated with the record.
        effective_income_source = (
            db.query(IncomeSource)
            .filter(
                IncomeSource.id == income_record.income_source_id,
                IncomeSource.user_id == user_id,
            )
            .first()
        )

        # If the user changes the source, validate the new source.
        if "income_source_id" in update_data:
            effective_income_source = (
                db.query(IncomeSource)
                .filter(
                    IncomeSource.id == update_data["income_source_id"],
                    IncomeSource.user_id == user_id,
                )
                .first()
            )

            if effective_income_source is None:
                raise ValueError("Income source not found.")

            if not effective_income_source.is_active:
                raise ValueError(
                    "Cannot assign an income record to an inactive source."
                )

        # Use the updated income type if provided.
        # Otherwise, retain the existing income type.
        effective_income_type = update_data.get(
            "income_type",
            income_record.income_type,
        )

        if effective_income_source is None:
            raise ValueError("Income source not found.")

        # Validate the final income source and income type combination.
        validate_income_type(
            source_type=effective_income_source.source_type,
            income_type=effective_income_type,
        )

        # Apply the validated changes to the income record.
        for field, value in update_data.items():
            if field not in allowed_fields:
                raise ValueError(f"Field '{field}' cannot be updated.")

            setattr(income_record, field, value)

        db.commit()
        db.refresh(income_record)

        return income_record

    except Exception:
        db.rollback()
        raise



'''
Purpose: Keep the business rules in one reusable function instead of duplicating 
them in create and update operations.
'''
def validate_income_type(
    source_type: str,
    income_type: str,
) -> None:
    """
    Validate whether an income type is allowed for an income source.
    """

    allowed_income_types = {
        "SALARY": {"PERSONAL_INCOME"},
        "BUSINESS": {"BUSINESS_REVENUE"},
        "FREELANCE": {"PERSONAL_INCOME", "BUSINESS_REVENUE"},
        "RENTAL": {"PERSONAL_INCOME"},
        "INVESTMENT": {"PERSONAL_INCOME"},
        "OTHER": {"PERSONAL_INCOME", "BUSINESS_REVENUE"},
    }

    if income_type not in allowed_income_types.get(source_type, set()):
        raise ValueError(
            f"Income type '{income_type}' is not allowed "
            f"for source type '{source_type}'."
        )



def delete_income_record(
    db: Session,
    user_id: int,
    income_record_id: int,
) -> bool:
    """
    Delete an income record belonging to the specified user.

    Returns True if deleted, or False if the record does not exist.
    """

    # Step 1: Retrieve the income record belonging to this user.
    income_record = get_income_record(
        db=db,
        user_id=user_id,
        income_record_id=income_record_id,
    )

    # Step 2: Stop if the record does not exist or is not owned by this user.
    if income_record is None:
        return False

    try:
        # Step 3: Mark the income record for deletion.
        db.delete(income_record)

        # Step 4: Commit the deletion to PostgreSQL.
        db.commit()

        # Step 5: Confirm successful deletion.
        return True

    except Exception:
        # Undo the transaction if deletion fails.
        db.rollback()
        raise
