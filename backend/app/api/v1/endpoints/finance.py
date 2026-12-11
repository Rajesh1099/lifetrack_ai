'''
This file is the API layer for Finance features.

Your architecture now has three layers:
Layer	Responsibility
API — endpoints/finance.py	Receives HTTP requests, authenticates users, returns HTTP responses
Service — financial_profile_service.py	Handles business logic and database operations
Model — financial_profile.py	Defines the PostgreSQL table structure

The API layer should not contain database queries or duplicate business logic. 
It should validate the request, identify the authenticated user, call the appropriate service function, and return the result.
'''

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
)

from app.services.income_source_service import (
    create_income_source,
    get_income_source,
    get_income_sources,
    update_income_source,
)

from app.services.income_record_service import (
    create_income_record,
    get_income_record,
    get_income_records,
    update_income_record,
)

from app.schemas.income_source import (
    IncomeSourceCreate,
    IncomeSourceUpdate,
    IncomeSourceResponse,
)

from app.schemas.income_record import (
    IncomeRecordCreate,
    IncomeRecordUpdate,
    IncomeRecordResponse,
)

# Group all financial profile endpoints under /finance.
router= APIRouter(prefix="/finance", tags=["Finance"],)


@router.post("/profile",response_model=FinancialProfileResponse,
status_code=status.HTTP_201_CREATED,)
def create_profile(
    profile_data: FinancialProfileCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """
    Create a financial profile for the authenticated user.
    """
    try:
        # Use the authenticated user's ID, not an ID from the request.
        
        profile = create_financial_profile(
            db=db,
            user_id=current_user.id,
            preferred_currency=profile_data.preferred_currency,
            financial_year_start_month=profile_data.financial_year_start_month,
        )

        return profile
    
    except ValueError as exc:
        # A user can have only one financial profile.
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
    """
    Retrieve the financial profile of the authenticated user.
    """

    profile = get_financial_profile(
        db=db,
        user_id=current_user.id,
    )

    # Return 404 if the user has not created a profile.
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
    """
    Update selected fields in the authenticated user's financial profile.
    """

    # Include only fields explicitly supplied in the PATCH request.
    update_data = profile_data.model_dump(exclude_unset=True)

    profile = update_financial_profile(
        db=db,
        user_id=current_user.id,
        update_data=update_data,
    )

    # Return 404 if the user does not have a profile yet.
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Financial profile not found.",
        )

    return profile
    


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
    """
    Create an income source for the authenticated user.
    """

    try:
        # Convert validated Pydantic data into a dictionary.
        source_dict = source_data.model_dump()

        # Create the income source for the authenticated user.
        income_source = create_income_source(
            db=db,
            user_id=current_user.id,
            source_data=source_dict,
        )

        return income_source

    except Exception:
        # Let unexpected database errors be handled appropriately.
        raise


#Purpose: Retrieve all income sources belonging to the authenticated user.

@router.get(
    "/income-sources",
    response_model=list[IncomeSourceResponse],
    status_code=status.HTTP_200_OK,
)
def list_sources(
    active_only: bool = False, #- active_only=False: Return all sources, both active and inactive.
                               #- active_only=True: Return only active sources.
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """
    Retrieve income sources belonging to the authenticated user.

    Optionally return only active income sources.
    """

    income_sources = get_income_sources(
        db=db,
        user_id=current_user.id,
        active_only=active_only,
    )

    return income_sources


@router.get(
    "/income-sources/{income_source_id}",
    response_model=IncomeSourceResponse,
    status_code=status.HTTP_200_OK,
)
def retrieve_source(
    income_source_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """
    Retrieve one income source belonging to the authenticated user.
    """
    
    income_source=get_income_source(db=db,
        user_id=current_user.id,
        income_source_id=income_source_id,
    )
    
    if income_source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Income source not found.",
        )

    return income_source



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
    """
    Update an income source belonging to the authenticated user.
    """

    #This converts the Pydantic request model into a Python dictionary 
    # containing only fields the client actually provided.
    update_data = source_data.model_dump(exclude_unset=True)

    income_source = update_income_source(
        db=db,
        user_id=current_user.id,
        income_source_id=income_source_id,
        update_data=update_data,
    )

    if income_source is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Income source not found.",
        )

    return income_source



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
    """
    Create an income record for one of the user's income sources.
    """

    record_dict = record_data.model_dump()

    try:
        income_record = create_income_record(
            db=db,
            user_id=current_user.id,
            record_data=record_dict,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return income_record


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
    """
    Retrieve income records belonging to the authenticated user.

    Optionally filter records by income source.
    """

    income_records = get_income_records(
        db=db,
        user_id=current_user.id,
        income_source_id=income_source_id,
    )

    return income_records


@router.get(
    "/income-records/{income_record_id}",
    response_model=IncomeRecordResponse,
    status_code=status.HTTP_200_OK,
)
def retrieve_record(
    income_record_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_user),
):
    """
    Retrieve one income record belonging to the authenticated user.
    """

    income_record = get_income_record(
        db=db,
        user_id=current_user.id,
        income_record_id=income_record_id,
    )

    if income_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Income record not found.",
        )

    return income_record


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
    """
    Update an income record belonging to the authenticated user.
    """

    update_data = record_data.model_dump(exclude_unset=True)

    try:
        income_record = update_income_record(
            db=db,
            user_id=current_user.id,
            income_record_id=income_record_id,
            update_data=update_data,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if income_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Income record not found.",
        )

    return income_record

    