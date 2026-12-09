
# Users.py : Purpose: This file contains authenticated user-related API endpoints.
# It handles profile viewing, profile updates, password changes, and email changes.

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

# Import authentication dependency to identify the logged-in user.
from app.api.dependencies import get_current_user

# Import database session dependency.
from app.database.session import get_db

# Import the User database model.
from app.models.user import User

# Import account service functions.
from app.services.account_service import (
    change_user_password,
    request_email_change,
    verify_email_change_otp,
    permanently_delete_user,  # Verify OTP/email and permanently delete the account.
    request_account_deletion_otp,  # Queue an account-deletion OTP email.
)

from app.core.email_validation import check_disposable_email_api

# Import request and response schemas.
from app.schemas.user import (
    UserResponse,
    UserProfileUpdate,
    ChangePasswordRequest,
    EmailChangeRequest,
    EmailChangeVerifyRequest,
    AccountDeletionRequest,
)

# Create the users router.
router = APIRouter(prefix="/users", tags=["Users"])


# Get the authenticated user's profile.
@router.get("/me", response_model=UserResponse)
def get_my_profile(
    current_user: User = Depends(get_current_user),
):
    # Return the authenticated user's details.
    return current_user


# Update the authenticated user's profile.
@router.patch("/me/profile", response_model=UserResponse)
def update_my_profile(
    data: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Get only the fields explicitly provided by the user.
    updated_fields = data.model_dump(exclude_unset=True)

    # Apply the supplied changes to the user object.
    for field, value in updated_fields.items():
        setattr(current_user, field, value)

    # Save the changes in PostgreSQL.
    db.commit()

    # Refresh the object with the latest database values.
    db.refresh(current_user)

    # Return the updated profile.
    return current_user


# Change the authenticated user's password.
@router.patch("/me/change-password", status_code=status.HTTP_200_OK)
def change_password(
    data: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        # Change the password and revoke all active sessions.
        change_user_password(
            db=db,
            user_id=current_user.id,
            current_password=data.current_password,
            new_password=data.new_password,
        )

        # Return success after the transaction commits.
        return {
            "message": "Password changed successfully. Please log in again."
        }

    except ValueError as exc:
        # Return HTTP 400 for validation or password errors.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        # Return HTTP 500 for unexpected errors.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to change password.",
        ) from exc


# Request an OTP to change the authenticated user's email address.
@router.post("/me/change-email", status_code=status.HTTP_200_OK)
def change_email(
    data: EmailChangeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Check whether SkipSend identifies this email as disposable.
    if check_disposable_email_api(str(data.new_email)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Disposable or temporary email addresses are not allowed."
        )
    try:
        # Queue an email-change OTP for the requested new email address.
        result = request_email_change(
            db=db,
            user_id=current_user.id,
            new_email=str(data.new_email),
        )

        # Return the service success response.
        return result

    except ValueError as exc:
        # Return HTTP 400 for invalid email or resend-limit errors.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        # Return HTTP 500 for unexpected errors.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to process the email-change request.",
        ) from exc


# Verify the OTP and complete the email change.
@router.post("/me/verify-email-change", status_code=status.HTTP_200_OK)
def verify_email_change(
    data: EmailChangeVerifyRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        # Verify the OTP, update the email, and revoke all active sessions.
        result = verify_email_change_otp(
            db=db,
            user_id=current_user.id,
            otp=data.otp,
        )

        # Return success after the transaction commits.
        return result

    except ValueError as exc:
        # Return HTTP 400 for invalid, expired, or exhausted OTP attempts.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        # Return HTTP 500 for unexpected errors.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to verify the email-change OTP.",
        ) from exc
 

@router.post(
    "/me/delete-account/request-otp",
    status_code=status.HTTP_202_ACCEPTED,
)
def request_my_account_deletion_otp(
    db: Session = Depends(get_db),  # Receive the database session.
    current_user: User = Depends(get_current_user),  # Identify the authenticated user.
):
    try:
        # Queue an account-deletion OTP email for the logged-in user.
        result = request_account_deletion_otp(
            db,
            current_user.id,
        )

        # Return the service response.
        return result

    except ValueError as error:
        # Return a client error when the request cannot be processed.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        )


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_account(
    request: AccountDeletionRequest,  # Receive OTP and registered email.
    db: Session = Depends(get_db),  # Get the database session.
    current_user: User = Depends(get_current_user),  # Identify the logged-in user.
):
    try:
        # Verify the OTP and email, then permanently delete the account.
        permanently_delete_user(
            db=db,
            user_id=current_user.id,
            otp=request.otp,
            email=str(request.email),
        )

    except ValueError as error:
        # Return HTTP 400 when OTP or email verification fails.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        )
        
