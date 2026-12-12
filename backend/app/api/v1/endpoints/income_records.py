from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import require_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.income_record import (
    IncomeRecordCreate,
    IncomeRecordUpdate,
    IncomeRecordResponse,
)
from app.services.income_record_service import (
    create_income_record,
    get_income_record,
    get_income_records,
    update_income_record,
    delete_income_record,
)

router = APIRouter(tags=["Finance"])


@router.post(
    "/income-records",
    response_model=IncomeRecordResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_record(
    record_data: IncomeRecordCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    try:
        return create_income_record(
            db=db,
            user_id=current_user.id,
            record_data=record_data,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/income-records",
    response_model=list[IncomeRecordResponse],
    status_code=status.HTTP_200_OK,
)
def list_records(
    income_source_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    return get_income_records(
        db=db,
        user_id=current_user.id,
        income_source_id=income_source_id,
    )


@router.get(
    "/income-records/{income_record_id}",
    response_model=IncomeRecordResponse,
    status_code=status.HTTP_200_OK,
)
def get_record(
    income_record_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    record = get_income_record(
        db=db,
        user_id=current_user.id,
        income_record_id=income_record_id,
    )

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Income record not found.",
        )

    return record


@router.patch(
    "/income-records/{income_record_id}",
    response_model=IncomeRecordResponse,
    status_code=status.HTTP_200_OK,
)
def update_record(
    income_record_id: int,
    record_data: IncomeRecordUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    try:
        record = update_income_record(
            db=db,
            user_id=current_user.id,
            income_record_id=income_record_id,
            update_data=record_data.model_dump(exclude_unset=True),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Income record not found.",
        )

    return record


@router.delete(
    "/income-records/{income_record_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_record(
    income_record_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    deleted = delete_income_record(
        db=db,
        user_id=current_user.id,
        income_record_id=income_record_id,
    )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Income record not found.",
        )

    return None