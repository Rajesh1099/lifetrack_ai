#auth.py will handle HTTP requests and responses.

from fastapi import (
    APIRouter,  # Create API route groups.
    Depends,  # Inject dependencies such as database sessions.
    HTTPException,  # Return HTTP errors.
    status,  # Use readable HTTP status codes.
)

from app.database.locks import lock_user_for_transaction  # Lock the user before creating a login session.
from fastapi.responses import RedirectResponse  # Redirect the browser to Google's authorization page.
from sqlalchemy import select
from sqlalchemy.orm import Session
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
    GoogleLoginExchangeRequest,
)
from app.services.auth_service import (
    register_user,  # Handles new user registration.
    login_user,  # Handles email/password login.
    create_user_session,  # Creates access and refresh tokens for a user.
    refresh_tokens,  # Rotates access and refresh tokens.
    logout_user,  # Logs out the current session.
    logout_all_devices,  # Logs out all sessions belonging to a user.
    verify_user_email,  # Verifies a user's email.
    resend_verification_email,  # Resends the verification email.
    forgot_password,  # Handles password-reset requests.
    reset_password,  # Changes the password using a valid reset OTP.
)
from fastapi import Cookie
from app.services.google_oauth_service import (
    start_google_oauth,
    _consume_oauth_transaction,
    _authenticate_google_identity,
    get_or_create_google_user,
    store_google_login_handoff,
    consume_google_login_handoff,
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

# Endpoint purpose:
# Receive Google's callback, validate our OAuth transaction,
# exchange the authorization code, and verify Google's identity.


# Endpoint purpose:
# Receive Google's callback, validate the OAuth transaction,
# verify Google's identity, and find or create the LifeTrack AI user.

@router.get("/google/callback")
async def google_callback(
    code: str | None = None,  # Authorization code returned by Google.
    state: str | None = None,  # State value returned by Google.
    error: str | None = None,  # Error returned if Google login fails.
    browser_binding: str | None = Cookie(
        default=None,  # Cookie is optional at the HTTP level.
        alias="google_oauth_browser",  # Name of our browser-binding cookie.
    ),
    db: Session = Depends(get_db),  # Provides the database session.
):
    """
    Handle Google's redirect after the user completes authentication.
    """

    # Create a helper to remove the temporary browser-binding cookie.
    def clear_browser_cookie(response: RedirectResponse) -> None:
        response.delete_cookie(
            key="google_oauth_browser",
            path=f"{settings.API_V1_PREFIX}/auth/google",
            httponly=True,
            secure=settings.GOOGLE_REDIRECT_URI.startswith("https://"),
            samesite="lax",
        )

    # Handle an error returned by Google.
    if error:

        # Attempt to consume the transaction so it cannot be reused.
        # A missing or invalid cookie must not prevent cleanup of the response.
        if state and browser_binding:
            try:
                await _consume_oauth_transaction(
                    state=state,
                    browser_binding=browser_binding,
                )
            except (ValueError, RuntimeError):
                # Ignore cleanup errors because Google login has already failed.
                pass

        # Redirect the browser to the frontend with a generic error.
        response = RedirectResponse(
            url=(
                f"{settings.FRONTEND_BASE_URL.rstrip('/')}"
                f"{settings.GOOGLE_OAUTH_CALLBACK_PATH}"
                f"#error=google_authentication_failed"
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )

        # Remove the browser-binding cookie.
        clear_browser_cookie(response)

        # Prevent the error redirect from being cached.
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response

    # Check whether Google returned both required parameters.
    if not code or not state:
        response = RedirectResponse(
            url=(
                f"{settings.FRONTEND_BASE_URL.rstrip('/')}"
                f"{settings.GOOGLE_OAUTH_CALLBACK_PATH}"
                f"#error=invalid_google_callback"
            ),
            status_code=status.HTTP_303_SEE_OTHER,
        )

        # Remove the browser-binding cookie.
        clear_browser_cookie(response)

        # Prevent the error redirect from being cached.
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response

    try:
        # Retrieve and validate the temporary OAuth transaction.
        oauth_transaction = await _consume_oauth_transaction(
            state=state,
            browser_binding=browser_binding,
        )

    except ValueError as exc:
        # Reject invalid, expired, or mismatched OAuth transactions.
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    try:
        # Exchange Google's authorization code and verify its ID token.
        google_claims = await _authenticate_google_identity(
            code=code,
            oauth_transaction=oauth_transaction,
        )

    except ValueError as exc:
        # Reject the login if Google's identity verification fails.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    try:
        # Find an existing LifeTrack user or create a new one.
        user = get_or_create_google_user(
            db=db,
            google_claims=google_claims,
        )

        # Commit the user and Google account changes.
        db.commit()

    except ValueError as exc:
        # Undo pending database changes if account linking is rejected.
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except Exception:
        # Undo pending database changes if an unexpected error occurs.
        db.rollback()
        raise

    try:
        # Store only the LifeTrack user ID in Redis.
        # Access and refresh tokens are not stored in Redis.
        handoff_code = await store_google_login_handoff(
            user_id=user.id,
        )

    except Exception as exc:
        # Do not expose internal Redis errors to the browser.
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google login could not be completed. Please try again.",
        ) from exc

    # Build the frontend callback URL.
    # The one-time handoff code is placed in the URL fragment.
    frontend_callback_url = (
        f"{settings.FRONTEND_BASE_URL.rstrip('/')}"
        f"{settings.GOOGLE_OAUTH_CALLBACK_PATH}"
        f"#code={handoff_code}"
    )

    # Redirect the browser to the frontend.
    response = RedirectResponse(
        url=frontend_callback_url,
        status_code=status.HTTP_303_SEE_OTHER,
    )

    # Remove the browser-binding cookie after successful authentication.
    clear_browser_cookie(response)

    # Prevent the redirect response from being cached.
    response.headers["Cache-Control"] = "no-store"

    # Prevent the handoff code from being sent in referrer headers.
    response.headers["Referrer-Policy"] = "no-referrer"

    return response


'''
Purpose of this endpoint: The frontend sends the temporary Google handoff code to the backend. 
The backend consumes that code, identifies the LifeTrack user, 
creates a normal LifeTrack session, and returns access and refresh tokens.
'''

#Consume Google handoff → Lock User → Fetch latest User → Create session → Commit

@router.post("/google/exchange", response_model=Token)
async def google_login_exchange(
    request: GoogleLoginExchangeRequest,  # Validate the frontend's handoff code.
    db: Session = Depends(get_db),  # Get the database connection.
):
    # Consume the temporary code from Redis.
    # GETDEL ensures that the same code cannot be used twice.
    try:
        user_id = await consume_google_login_handoff(request.code)
    except ValueError as exc:
        # Reject invalid, expired, or already-used codes.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    try:
        # Step 1: Lock the user before creating session records.
        lock_user_for_transaction(db, user_id)

        # Step 2: Fetch the latest user record after acquiring the lock.
        user = db.execute(
            select(User)
            .where(User.id == user_id)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()

        # Reject the login if the associated user no longer exists.
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Google login session is invalid.",
            )

        # Prevent disabled accounts from logging in.
        if not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your account is inactive.",
            )

        # Google login must only succeed for verified accounts.
        if not user.is_verified:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your email address is not verified.",
            )

        # Step 3: Create LifeTrack access and refresh tokens.
        # The User lock is already held by this transaction.
        tokens = create_user_session(
            db=db,
            user_id=user.id,
        )

        # Step 4: Save the new session records in PostgreSQL.
        db.commit()

        # Return LifeTrack tokens to the frontend.
        return tokens

    except Exception:
        # Undo incomplete database changes and release transaction locks.
        db.rollback()

        # Let FastAPI handle the original error.
        raise
