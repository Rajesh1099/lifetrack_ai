from app.core.security import hash_password, verify_password  # Import the functions we want to test.


def test_hash_password_returns_different_value():  # Check that hashing does not return the original password.
    password = "TestPassword@123"  # Create a sample password.

    hashed_password = hash_password(password)  # Generate its secure hash.

    assert hashed_password != password  # Confirm the hash is not the plain-text password.


def test_verify_password_with_correct_password():  # Check that the correct password is accepted.
    password = "TestPassword@123"  # Create a sample password.

    hashed_password = hash_password(password)  # Generate its secure hash.

    assert verify_password(password, hashed_password) is True  # Confirm the correct password matches.


def test_verify_password_with_incorrect_password():  # Check that an incorrect password is rejected.
    password = "TestPassword@123"  # Create the original password.

    hashed_password = hash_password(password)  # Generate its secure hash.

    assert verify_password("WrongPassword@123", hashed_password) is False  # Confirm the wrong password does not match.