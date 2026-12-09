from pwdlib import PasswordHash  # Imports the password hashing utility.
from app.core.config import settings  # Imports application settings

password_hash = PasswordHash.recommended()  # Creates a recommended Argon2 password hasher.


def hash_password(password: str) -> str:  # Accepts a password string and returns its hash.
    return password_hash.hash(password)  # Converts the original password into a secure hash.


def verify_password(
    plain_password: str,  # Password entered by the user.
    hashed_password: str | None,  # Stored hash, or None for Google-only accounts.
) -> bool:  # Return whether the password matches.
    return (
        hashed_password is not None  # Check that a password hash exists.
        and password_hash.verify(plain_password, hashed_password)  # Verify the password.
    )


