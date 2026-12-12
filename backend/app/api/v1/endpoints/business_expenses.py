from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import require_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.business_expense import (
    BusinessExpenseCreate,
    BusinessExpenseUpdate,
    BusinessExpenseResponse,
)
from app.services.business_expense_service import (
    create_business_expense,
    get_business_expense,
    get_business_expenses,
    update_business_expense,
    delete_business_expense,
)

router = APIRouter(tags=["Finance"])


@router.post(
    "/business-expenses",
    response_model=BusinessExpenseResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_expense(
    expense_data: BusinessExpenseCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    try:
        return create_business_expense(
            db=db,
            user_id=current_user.id,
            expense_data=expense_data,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/business-expenses",
    response_model=list[BusinessExpenseResponse],
    status_code=status.HTTP_200_OK,
)
def list_expenses(
    income_source_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    return get_business_expenses(
        db=db,
        user_id=current_user.id,
        income_source_id=income_source_id,
    )


@router.get(
    "/business-expenses/{expense_id}",
    response_model=BusinessExpenseResponse,
    status_code=status.HTTP_200_OK,
)
def get_expense(
    expense_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    expense = get_business_expense(
        db=db,
        user_id=current_user.id,
        expense_id=expense_id,
    )

    if expense is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Business expense not found.",
        )

    return expense


@router.patch(
    "/business-expenses/{expense_id}",
    response_model=BusinessExpenseResponse,
    status_code=status.HTTP_200_OK,
)
def update_expense(
    expense_id: int,
    expense_data: BusinessExpenseUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    try:
        expense = update_business_expense(
            db=db,
            user_id=current_user.id,
            expense_id=expense_id,
            update_data=expense_data.model_dump(exclude_unset=True),
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if expense is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Business expense not found.",
        )

    return expense


@router.delete(
    "/business-expenses/{expense_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_expense(
    expense_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    deleted = delete_business_expense(
        db=db,
        user_id=current_user.id,
        expense_id=expense_id,
    )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Business expense not found.",
        )

    return None