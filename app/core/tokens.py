from datetime import datetime, timedelta, timezone
from jose import jwt, JWTError  # Imports JWT encoding, decoding, and error handling.
from app.core.config import settings
import secrets  # Generates cryptographically secure random values.
import hashlib  # Imports the SHA-256 hashing utility.

SECRET_KEY = settings.SECRET_KEY  # Retrieves the secret key from the application settings for JWT encoding.
ALGORITHM = settings.ALGORITHM  # Specifies the algorithm used for JWT encoding.


'''
jti → identifies an individual access token.

refresh_token.token_hash → identifies an individual refresh token.

access_token_id_hash → connects the refresh-token record to its access token.

family_id → connects all token pairs belonging to one login session.
'''


#Creates an access JWT and returns its jti hash.
def create_access_token(user_id: int, family_id: str) -> tuple[str, str, datetime]:  # Returns the JWT, jti hash, and expiry.
    expire = datetime.now(timezone.utc) + timedelta(minutes=15)
    token_id = secrets.token_urlsafe(32)  # Generate a unique ID for this access token
    
    payload={
        "sub":str(user_id),
        "exp":expire,
        "type":"access",
        "jti": token_id,  # Store the unique JWT ID,
        "family_id": family_id, # Identifies the login session this token belongs to.
    }
    
    token=jwt.encode(payload,SECRET_KEY,algorithm=ALGORITHM)
    
    token_id_hash = hashlib.sha256(token_id.encode()).hexdigest()  # Hashes the unique access-token ID.
    return token, token_id_hash, expire  # Returns the JWT, hashed jti, and exact expiry.


#Validates JWT signature, expiry and required claims.
def decode_access_token(token: str) -> dict:  # Validate JWT and return all its claims
    try:  # Start JWT validation
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])  # Verify signature and expiry

        if payload.get("type") != "access":  # Check token type
            raise ValueError("Invalid token type")  # Reject incorrect token type

        if not payload.get("sub"):  # Check user ID exists
            raise ValueError("User ID not found")  # Reject missing user ID

        if not payload.get("jti"):  # Check unique token ID exists
            raise ValueError("JWT ID not found")  # Reject missing JWT ID
        
        if not payload.get("family_id"):  # Checks whether the session family ID exists.
            raise ValueError("Token family ID not found")  # Rejects tokens without a family ID.

        int(payload["sub"])  # Validate that user ID is an integer

        return payload  # Return all validated JWT claims

    except (JWTError, ValueError) as exc:  # Handle invalid or expired tokens
        raise ValueError("Invalid or expired access token") from exc  # Return clear error  
          

def decode_access_token_for_logout(token: str) -> dict:  # Validate an access JWT while allowing it to be expired.
    try:  # Start JWT validation.
        payload = jwt.decode(  # Decode the JWT and verify its signature.
            token,  # Pass the submitted access token.
            SECRET_KEY,  # Use the application's secret key.
            algorithms=[ALGORITHM],  # Allow only the configured signing algorithm.
            options={"verify_exp": False},  # Skip expiry validation only for logout.
        )

        if payload.get("type") != "access":  # Check the token type.
            raise ValueError("Invalid token type")  # Reject non-access tokens.

        if not payload.get("sub"):  # Check whether the user ID exists.
            raise ValueError("User ID not found")  # Reject tokens without a user ID.

        if not payload.get("jti"):  # Check whether the unique token ID exists.
            raise ValueError("JWT ID not found")  # Reject tokens without a unique ID.

        if not payload.get("family_id"):  # Check whether the session ID exists.
            raise ValueError("Token family ID not found")  # Reject tokens without a session ID.

        if not payload.get("exp"):  # Check whether the expiry claim exists.
            raise ValueError("Token expiry not found")  # Reject tokens without an expiry claim.

        int(payload["sub"])  # Validate that the user ID is an integer.

        return payload  # Return the validated JWT claims.

    except (JWTError, ValueError, TypeError) as exc:  # Handle invalid JWTs and claims.
        raise ValueError("Invalid access token") from exc  # Return a controlled validation error.

#Generates a secure random refresh token.
def create_refresh_token() -> str:
    refresh_token = secrets.token_urlsafe(64)  # Creates a cryptographically secure random string.
    return refresh_token  # Returns the generated refresh token.


#Hashes the refresh token before database storage.
def hash_refresh_token(token: str) -> str:  # Accepts the original refresh token.
    token_hash = hashlib.sha256(token.encode()).hexdigest()  # Converts the token into a SHA-256 hash.
    return token_hash  # Returns the hashed token for database storage.



        

            
            
            
