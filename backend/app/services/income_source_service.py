'''
Functions we need
Function	Responsibility
create_income_source	Create a source
get_income_source	Get one source belonging to the user
get_income_sources	List the user's sources
update_income_source	Update a source
'''


from sqlalchemy.orm import Session

from app.models.income_source import IncomeSource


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

