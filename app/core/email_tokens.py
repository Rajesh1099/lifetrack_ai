
from datetime import datetime, timedelta, timezone  # Import date and time utilities
from uuid import uuid4  # Generate a unique ID for every verification token

from jose import jwt  # Import JWT encoding and decoding functions
from jose.exceptions import ExpiredSignatureError, JWTError  # Import JWT error classes

from app.core.config import settings  # Import JWT configuration


def generate_email_token(email: str) -> tuple[str, str]:  # Generate a verification token and its unique ID
    expire = datetime.now(timezone.utc) + timedelta(minutes=5)  # Set token expiry to 5 minutes

    token_jti = str(uuid4())  # Generate a unique identifier for this token

    payload = {  # Create the information stored inside the token
        "sub": email,  # Store the user's email as the token subject
        "exp": expire,  # Set the token expiration time
        "type": "email_verification",  # Identify this as an email verification token
        "jti": token_jti,  # Store the unique token identifier
    }

    token = jwt.encode(  # Sign the token using the configured secret key
        payload,
        settings.EMAIL_SECRET_KEY,
        algorithm=settings.ALGORITHM,
    )

    return token, token_jti  # Return both the signed token and its unique identifier


def verify_email_token(token: str) -> tuple[str, str]:  # Validate a token and return its email and unique ID
    try:  # Start token validation
        payload = jwt.decode(  # Decode and validate the token signature and expiry
            token,
            settings.EMAIL_SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )

        email = payload.get("sub")  # Extract the email from the token
        token_type = payload.get("type")  # Extract the token type
        token_jti = payload.get("jti")  # Extract the unique token identifier

        if (  # Check whether all required token information is present
            not email
            or token_type != "email_verification"
            or not token_jti
        ):
            raise ValueError("Invalid email verification token")  # Reject tokens with missing or incorrect information

        return email, token_jti  # Return the email and token identifier

    except ExpiredSignatureError:  # Handle an expired token
        raise ValueError("Email verification link has expired")  # Return an expiry error

    except JWTError:  # Handle other JWT validation errors
        raise ValueError("Invalid email verification token")  # Return an invalid-token error
