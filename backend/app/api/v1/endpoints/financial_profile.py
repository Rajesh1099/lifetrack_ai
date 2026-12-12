from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import require_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.financial_profile import (
    FinancialProfileCreate,
    FinancialProfileUpdate,
    FinancialProfileResponse,
)
from app.services.financial_profile_service import (
    create_financial_profile,
    get_financial_profile,
    update_financial_profile,
    delete_financial_profile,
)

router = APIRouter(tags=["Finance"])


@router.post(
    "/profile",
    response_model=FinancialProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_profile(
    profile_data: FinancialProfileCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    try:
        profile = create_financial_profile(
            db=db,
            user_id=current_user.id,
            preferred_currency=profile_data.preferred_currency,
            financial_year_start_month=profile_data.financial_year_start_month,
        )
        return profile

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc


@router.get(
    "/profile",
    response_model=FinancialProfileResponse,
    status_code=status.HTTP_200_OK,
)
def get_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    profile = get_financial_profile(
        db=db,
        user_id=current_user.id,
    )

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Financial profile not found.",
        )

    return profile


@router.patch(
    "/profile",
    response_model=FinancialProfileResponse,
    status_code=status.HTTP_200_OK,
)
def update_profile(
    profile_data: FinancialProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    update_data = profile_data.model_dump(exclude_unset=True)

    profile = update_financial_profile(
        db=db,
        user_id=current_user.id,
        update_data=update_data,
    )

    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Financial profile not found.",
        )

    return profile


@router.delete(
    "/profile",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    deleted = delete_financial_profile(
        db=db,
        user_id=current_user.id,
    )

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Financial profile not found.",
        )

    return None