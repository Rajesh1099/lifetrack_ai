#auth.py will handle HTTP requests and responses.

from fastapi import (
    APIRouter,  # Create API route groups.
    Depends,  # Inject dependencies such as database sessions.
    HTTPException,  # Return HTTP errors.
    status,  # Use readable HTTP status codes.
)

from fastapi.responses import RedirectResponse  # Redirect the browser to Google's authorization page.
from sqlalchemy.orm import Session # Import the database session type
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials  # Extract access token from Authorization header
from app.core.config import settings

from app.database.session import get_db # Import the function that provides a database session
from app.schemas.user import (
    UserCreate,
    UserResponse,
    UserLogin,
    Token,
    VerifyEmailRequest,  # Import the email verification request schema.
    ResendVerificationRequest,
    ForgotPasswordRequest,
    ResetPasswordRequest,
)
from app.services.auth_service import (
    register_user,
    login_user,
    refresh_tokens,
    logout_user,
    logout_all_devices,
    verify_user_email,
    resend_verification_email,
    forgot_password,
    reset_password,
)
from fastapi import Cookie
from app.services.google_oauth_service import (
    start_google_oauth,
    _consume_oauth_transaction,
)
from app.schemas.refresh_token import RefreshTokenRequest  # Import refresh-token request schema
from app.api.dependencies import get_current_user  # Identifies the authenticated user from the access token.
from app.models.user import User  # Imports the user model for the authenticated-user dependency.
from app.services.password_history_service import PasswordReuseError
from app.core.email_validation import check_disposable_email_api

router=APIRouter(prefix="/auth",tags=["Authentication"]) # Create a router for authentication endpoints

bearer_scheme = HTTPBearer()  # Extract Bearer access token from incoming requests

@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED
)
def register(
    data: UserCreate,
    db: Session = Depends(get_db)
):
    # Check whether SkipSend identifies this email as disposable.
    if check_disposable_email_api(str(data.email)):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Disposable or temporary email addresses are not allowed."
        )

    try:
        # Register the user only after the email passes validation.
        user = register_user(db, data)

        # Return the newly registered user.
        return user

    except ValueError as exc:
        # Return HTTP 409 when the email is already registered.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc)
        )

@router.post("/verify-email")  # Define POST /auth/verify-email.
def verify_email(
    data: VerifyEmailRequest,  # Receive and validate email and OTP from the request body.
    db: Session = Depends(get_db),  # Inject the database session.
):
    try:  # Handle verification errors.
        message = verify_user_email(
            db,
            data.email,
            data.otp,
        )  # Ask the service to verify the email using the submitted OTP.

        return {"message": message}  # Return the verification result.

    except ValueError as exc:  # Catch invalid, expired, or exhausted OTP errors.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc



@router.post("/login",response_model=Token)  # Define POST /auth/login and its token response format
def login(data: UserLogin, db: Session = Depends(get_db)):  # Receive login credentials and database session
    try:  # Handle authentication errors
        tokens=login_user(db,data.email,data.password) # Verify credentials and generate tokens
        return tokens  # Return access token and refresh token
    except ValueError as exc:  # Catch invalid credentials or account status errors
        raise HTTPException(  # Convert the service error into an HTTP error
            status_code=status.HTTP_401_UNAUTHORIZED,  # Return HTTP 401 Unauthorized
            detail=str(exc),  # Send the error message to the client
            headers={"WWW-Authenticate": "Bearer"},  # Indicate Bearer token authentication
        )


@router.post("/refresh",response_model=Token)  # Define POST /auth/refresh and its response format
def refresh(data: RefreshTokenRequest, db: Session = Depends(get_db)):  # Receive refresh token and database session
    try:
        tokens=refresh_tokens(db,data.refresh_token) # Validate old token and generate new tokens
        return tokens  # Return the new access and refresh tokens
    except ValueError as exc:  # Catch invalid, revoked, or expired token errors
        raise HTTPException(  # Convert the service error into an HTTP response
            status_code=status.HTTP_401_UNAUTHORIZED,  # Return HTTP 401 Unauthorized
            detail=str(exc),  # Return the reason for rejection
        )


@router.post("/logout")  # Define the logout endpoint
def logout(
    data: RefreshTokenRequest,  # Receive refresh token from JSON body
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),  # Extract access token from Authorization header
    db: Session = Depends(get_db),  # Inject database session
):
    try:  # Handle token validation errors
        result = logout_user(
            db,
            data.refresh_token,
            credentials.credentials,  # Pass raw access token to logout service
        )
        return result  # Return logout success message

    except ValueError as exc:  # Catch invalid or expired token errors
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,  # Return HTTP 401
            detail=str(exc),  # Return error reason
        ) from exc
        

@router.post("/logout-all")  # Defines POST /auth/logout-all.
def logout_all(
    current_user: User = Depends(get_current_user),  # Gets the authenticated user from the access token.
    db: Session = Depends(get_db),  # Injects the database session.
):
    try:  # Handles possible logout errors.
        result = logout_all_devices(db, current_user.id)  # Revokes every active session belonging to this user.
        return result  # Returns the logout confirmation.

    except Exception as exc:  # Handles unexpected database or service errors.
        raise HTTPException(  # Converts the service error into an HTTP response.
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,  # Returns HTTP 500 for unexpected failures.
            detail="Unable to log out from all devices",  # Returns a safe error message.
        ) from exc  # Preserves the original exception for debugging.
        


@router.post("/resend-verification")  # Define POST /auth/resend-verification
def resend_verification(
    data: ResendVerificationRequest,  # Receive and validate the email address
    db: Session = Depends(get_db),  # Inject the database session
):
    try:  # Handle resend validation errors
        message = resend_verification_email(db, data.email)  # Queue a new verification email
        return {"message": message}  # Return the service response

    except ValueError as exc:  # Catch cooldown, expiry, and resend-limit errors
        raise HTTPException(  # Convert the service error into an HTTP response
            status_code=status.HTTP_400_BAD_REQUEST,  # Return HTTP 400 for invalid resend requests
            detail=str(exc),  # Return the reason for rejection
        ) from exc    
        

@router.post("/forgot-password")
def forgot_password_endpoint(
    data: ForgotPasswordRequest,
    db: Session = Depends(get_db),
):
    # Call the service and receive its result message.
    message = forgot_password(db, data.email)

    # Return the message selected by the service.
    return {
        "message": message
    }



@router.post("/reset-password")
def reset_password_endpoint(
    data: ResetPasswordRequest,
    db: Session = Depends(get_db),
):
    # Call the service to verify the OTP and change the password.
    try:
        reset_password(
            db=db,
            email=data.email,
            otp=data.otp,
            new_password=data.new_password,
        )

    # Return the specific reason when the password is being reused.
    except PasswordReuseError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    # Return a generic error when the OTP is invalid, expired or exhausted.
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset OTP",
        )

    # Confirm that the password was changed successfully.
    return {
        "message": "Password has been reset successfully. Please log in again."
    }


@router.get("/google/login")
async def google_login():
    """
    Start Google OAuth login.

    Set the browser-binding cookie and redirect the browser to Google.
    """
    # STEP 1: Start the Google OAuth process.
    oauth_data = await start_google_oauth()
    
    # STEP 2: Create a redirect response to Google's authorization URL.
    response = RedirectResponse(
        url=oauth_data["authorization_url"],
        status_code=302,
    )
    
    # STEP 3: Store the browser-binding secret in an HttpOnly cookie.
    response.set_cookie(
        key="google_oauth_browser",
        value=oauth_data["browser_binding"],
        httponly=True,  # JavaScript cannot read this cookie.
        secure=settings.GOOGLE_REDIRECT_URI.startswith("https://"),
        samesite="lax",  # Allows the cookie on Google's top-level GET callback.
        max_age=300,  # Cookie expires after five minutes.
        path=f"{settings.API_V1_PREFIX}/auth/google",
    )

    # STEP 4: Send the redirect response to the browser.
    return response #then google login page will come

#Endpoint purpose: google_callback() receives Google's authorization response and validates the 
# OAuth transaction against Redis and the browser-binding cookie.
@router.get("/google/callback")
async def google_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    browser_binding: str | None = Cookie(
        default=None,
        alias="google_oauth_browser",
    ),
):
    """
    Handle Google's redirect after the user completes authentication.
    """

    # STEP 1: Check whether Google returned an authentication error.
    if error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google authentication was cancelled or failed.",
        )

    # STEP 2: Check whether Google returned both required parameters.
    if not code or not state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google authorization code or state is missing.",
        )

    try:
        # STEP 3: Retrieve the temporary transaction from Redis.
        # This also validates the browser-binding cookie.
        oauth_transaction = await _consume_oauth_transaction(
            state=state,
            browser_binding=browser_binding,
        )

    except ValueError as exc:
        # STEP 4: Reject invalid, expired, or mismatched transactions.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    # STEP 5: At this point, the OAuth transaction is validated.
    # The next step will exchange the authorization code with Google.
    return {
        "message": "Google OAuth transaction validated successfully.",
        "transaction_valid": True,
    }
     

#Function purpose: _exchange_google_authorization_code() 
# sends the authorization code to Google's token endpoint 
# and receives Google's token response.

