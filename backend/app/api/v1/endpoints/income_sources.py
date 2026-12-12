from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import require_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.income_source import (
    IncomeSourceCreate,
    IncomeSourceUpdate,
    IncomeSourceResponse,
)
from app.services.income_source_service import (
    create_income_source,
    get_income_source,
    get_income_sources,
    update_income_source,
    delete_income_source,
)

router = APIRouter(tags=["Finance"])


@router.post(
    "/income-sources",
    response_model=IncomeSourceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_source(
    source_data: IncomeSourceCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    source = create_income_source(
        db=db,
        user_id=current_user.id,
        source_data=source_data,
    )
    return source


@router.get(
    "/income-sources",
    response_model=list[IncomeSourceResponse],
    status_code=status.HTTP_200_OK,
)
def list_sources(
    active_only: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    return get_income_sources(
        db=db,
        user_id=current_user.id,
        active_only=active_only,
    )


@router.get(
    "/income-sources/{income_source_id}",
    response_model=IncomeSourceResponse,
    status_code=status.HTTP_200_OK,
)
def get_source(
    income_source_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    source = get_income_source(
        db=db,
        user_id=current_user.id,
        income_source_id=income_source_id,
    )

    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Income source not found.",
        )

    return source


@router.patch(
    "/income-sources/{income_source_id}",
    response_model=IncomeSourceResponse,
    status_code=status.HTTP_200_OK,
)
def update_source(
    income_source_id: int,
    source_data: IncomeSourceUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    source = update_income_source(
        db=db,
        user_id=current_user.id,
        income_source_id=income_source_id,
        update_data=source_data.model_dump(exclude_unset=True),
    )

    if source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Income source not found.",
        )

    return source


@router.delete(
    "/income-sources/{income_source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_source(
    income_source_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    try:
        deleted = delete_income_source(
            db=db,
            user_id=current_user.id,
            income_source_id=income_source_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Income source not found.",
        )

    return None