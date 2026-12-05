
from pydantic import BaseModel, EmailStr, Field, ConfigDict, field_validator, model_validator  # Import Pydantic validation tools
from datetime import datetime  # Import datetime for created_at
from app.core.email_validation import validate_not_disposable_email


class UserCreate(BaseModel):  # Schema for user registration
    first_name: str = Field(  # Validate first name
        ...,  # Make this field mandatory
        min_length=3,  # Require at least 3 characters
        max_length=100,  # Match the database maximum length
        pattern=r"^[A-Za-z]+$",  # Allow only English alphabets
        description="Mandatory. Minimum 3 alphabetic characters."  # Explain validation
    )

    last_name: str = Field(  # Validate last name
        ...,  # Make this field mandatory
        min_length=3,  # Require at least 3 characters
        max_length=100,  # Match the database maximum length
        pattern=r"^[A-Za-z]+$",  # Allow only English alphabets
        description="Mandatory. Minimum 3 alphabetic characters."  # Explain validation
    )

    email: EmailStr = Field(  # Validate email address
        ...,  # Make this field mandatory
        description="Mandatory. Must be a valid email address."  # Explain validation
    )

    password: str = Field(  # Define password field
        ...,  # Make password mandatory
        min_length=8,  # Require at least 8 characters
        description="Minimum 8 characters with uppercase, lowercase, number and special character."  # Explain password rules
    )

    confirm_password: str = Field(  # Define password confirmation field
        ...,  # Make confirmation mandatory
        min_length=8,  # Require at least 8 characters
        description="Re-enter your password."  # Explain the field
    )
    
    @field_validator("email")
    @classmethod
    def validate_email_not_disposable(cls, value: EmailStr) -> EmailStr:
        # Check whether the email domain belongs to a disposable email provider.
        validate_not_disposable_email(str(value))

        # Return the email if it is not disposable.
        return value

    @field_validator("password")  # Run custom validation on password
    @classmethod  # Define this as a class-level validator
    def validate_password(cls, value: str) -> str:  # Receive and validate password
        if not any(char.isupper() for char in value):  # Check for uppercase letter
            raise ValueError("Password must contain at least one uppercase letter")  # Reject invalid password

        if not any(char.islower() for char in value):  # Check for lowercase letter
            raise ValueError("Password must contain at least one lowercase letter")  # Reject invalid password

        if not any(char.isdigit() for char in value):  # Check for a number
            raise ValueError("Password must contain at least one number")  # Reject invalid password

        if not any(char in "@$!%*?&" for char in value):  # Check for an allowed special character
            raise ValueError("Password must contain at least one special character (@$!%*?&)")  # Reject invalid password

        if not all(char.isalnum() or char in "@$!%*?&" for char in value):  # Reject unsupported characters
            raise ValueError("Password contains unsupported special characters")  # Explain validation failure

        return value  # Return the validated password

    @model_validator(mode="after")  # Validate fields together after individual validation
    def validate_passwords_match(self):  # Compare password and confirmation
        if self.password != self.confirm_password:  # Check whether both passwords match
            raise ValueError("Password and confirm password do not match")  # Reject mismatched passwords

        return self  # Return the validated registration data


class UserResponse(BaseModel):  # Schema for user details returned by API
    id: int  # User's unique ID
    first_name: str  # User's first name
    last_name: str  # User's last name
    email: EmailStr  # User's email address
    is_active: bool  # Account active status
    is_verified: bool  # Email verification status
    created_at: datetime  # Account creation timestamp

    model_config = ConfigDict(from_attributes=True)  # Allow conversion from SQLAlchemy models


class UserLogin(BaseModel):  # Schema for user login
    email: EmailStr = Field(  # Validate login email
        ...,  # Make this field mandatory
        description="Mandatory. Must be a valid email address."  # Explain validation
    )

    password: str = Field(  # Validate login password
        ...,  # Make password mandatory
        min_length=1,  # Prevent an empty password
        description="Mandatory. Enter your account password."  # Explain validation
    )

    @field_validator("password")  # Validate the submitted login password
    @classmethod  # Define this as a class-level validator
    def validate_login_password(cls, value: str) -> str:  # Receive the submitted password
        if not value.strip():  # Reject passwords containing only whitespace
            raise ValueError("Password cannot contain only whitespace")  # Explain validation failure

        return value  # Preserve the original password without modifying it


class Token(BaseModel):  # Schema for authentication tokens
    access_token: str  # JWT access token
    refresh_token: str  # JWT refresh token
    token_type: str  # Token type, normally bearer


class ResendVerificationRequest(BaseModel):  # Schema for requesting another verification email
    email: EmailStr = Field(  # Validate the email address
        ...,  # Make the email mandatory
        description="Email address used during registration."  # Explain the expected input
    )
    
    @field_validator("email")
    @classmethod
    def validate_email_not_disposable(cls, value: EmailStr) -> EmailStr:
        # Check whether the email domain belongs to a disposable email provider.
        validate_not_disposable_email(str(value))
    
        # Return the email if it is not disposable.
        return value


class VerifyEmailRequest(BaseModel):  # Schema for submitting an email verification OTP
    email: EmailStr = Field(  # Validate the registered email address
        ...,  # Make the email mandatory
        description="Email address used during registration."
    )

    otp: str = Field(  # Accept the six-digit verification OTP
        ...,  # Make the OTP mandatory
        min_length=6,  # Require six characters
        max_length=6,  # Reject more than six characters
        pattern=r"^[0-9]{6}$",  # Accept exactly six standard digits, including leading zeros
        examples=["123456"],
        description="Six-digit email verification OTP received by email."
    )
    
    @field_validator("email")
    @classmethod
    def validate_email_not_disposable(cls, value: EmailStr) -> EmailStr:
        # Check whether the email domain belongs to a disposable email provider.
        validate_not_disposable_email(str(value))
        
        # Return the email if it is not disposable.
        return value
    


class ForgotPasswordRequest(BaseModel):  # Schema for requesting a password reset
    email: EmailStr = Field(  # Validate the submitted email address
        ...,  # Make the email mandatory
        description="Email address associated with the account."
    )
    
    @field_validator("email")
    @classmethod
    def validate_email_not_disposable(cls, value: EmailStr) -> EmailStr:
        # Check whether the email domain belongs to a disposable email provider.
        validate_not_disposable_email(str(value))
        
        # Return the email if it is not disposable.
        return value
    


class ResetPasswordRequest(BaseModel):  # Schema for submitting a new password using an OTP

    email: EmailStr = Field(  # Validate the account email address
        ...,  # Make the email mandatory
        description="Email address of the account requesting a password reset."
    )

    otp: str = Field(  # Accept the six-digit OTP received by email
        ...,  # Make the OTP mandatory
        min_length=6,  # Require six characters
        max_length=6,  # Reject values longer than six characters
        pattern=r"^[0-9]{6}$",  # Accept exactly six standard digits, including leading zeros
        examples=["123456"],
        description="Six-digit password-reset OTP received by email."
    )

    new_password: str = Field(  # Accept the replacement password
        ...,  # Make the password mandatory
        min_length=8,  # Require at least 8 characters
        description="New password with uppercase, lowercase, number and special character."
    )

    confirm_password: str = Field(  # Accept the password confirmation
        ...,  # Make confirmation mandatory
        min_length=8,  # Require at least 8 characters
        description="Re-enter the new password."
    )
    
    @field_validator("email")
    @classmethod
    def validate_email_not_disposable(cls, value: EmailStr) -> EmailStr:
        # Check whether the email domain belongs to a disposable email provider.
        validate_not_disposable_email(str(value))
            
        # Return the email if it is not disposable.
        return value

    @field_validator("new_password")  # Validate the new password
    @classmethod  # Define a class-level validator
    def validate_new_password(cls, value: str) -> str:  # Receive the submitted password
        if not any(char.isupper() for char in value):  # Require an uppercase letter
            raise ValueError("Password must contain at least one uppercase letter")

        if not any(char.islower() for char in value):  # Require a lowercase letter
            raise ValueError("Password must contain at least one lowercase letter")

        if not any(char.isdigit() for char in value):  # Require a number
            raise ValueError("Password must contain at least one number")

        if not any(char in "@$!%*?&" for char in value):  # Require an allowed special character
            raise ValueError("Password must contain at least one special character (@$!%*?&)")

        if not all(char.isalnum() or char in "@$!%*?&" for char in value):  # Reject unsupported characters
            raise ValueError("Password contains unsupported characters")

        return value  # Return the validated password

    @model_validator(mode="after")  # Compare both password fields
    def validate_passwords_match(self):  # Check whether passwords match
        if self.new_password != self.confirm_password:  # Compare both passwords
            raise ValueError("New password and confirm password do not match")

        return self  # Return the validated reset request



class UserProfileUpdate(BaseModel):  # Schema for updating the user's profile

    first_name: str | None = Field(  # First name is optional for partial updates
        default=None,  # Allow the user to skip this field
        min_length=3,  # Require at least 3 characters when provided
        max_length=100,  # Allow a maximum of 100 characters
        pattern=r"^[A-Za-z]+$",  # Allow only English alphabets
        description="Optional. Minimum 3 alphabetic characters."
    )

    last_name: str | None = Field(  # Last name is optional for partial updates
        default=None,  # Allow the user to skip this field
        min_length=3,  # Require at least 3 characters when provided
        max_length=100,  # Allow a maximum of 100 characters
        pattern=r"^[A-Za-z]+$",  # Allow only English alphabets
        description="Optional. Minimum 3 alphabetic characters."
    )

    @model_validator(mode="after")  # Validate the complete request after field validation
    def validate_at_least_one_name(self):  # Ensure at least one name is provided

        if self.first_name is None and self.last_name is None:  # Check whether both fields are missing
            raise ValueError("At least one of first_name or last_name must be provided.")

        return self  # Return the validated profile data



class ChangePasswordRequest(BaseModel):  # Schema for changing the account password

    current_password: str = Field(  # Accept the user's existing password
        ...,  # Make the current password mandatory
        min_length=8,  # Reject an empty password
        description="Enter your current password."
    )

    new_password: str = Field(  # Accept the replacement password
        ...,  # Make the new password mandatory
        min_length=8,  # Require at least 8 characters
        description="Minimum 8 characters with uppercase, lowercase, number and special character."
    )

    confirm_password: str = Field(  # Accept password confirmation
        ...,  # Make confirmation mandatory
        min_length=8,  # Require at least 8 characters
        description="Re-enter your new password."
    )

    @field_validator("new_password")  # Validate the new password
    @classmethod
    def validate_new_password(cls, value: str) -> str:

        if not any(char.isupper() for char in value):  # Require uppercase
            raise ValueError("Password must contain at least one uppercase letter")

        if not any(char.islower() for char in value):  # Require lowercase
            raise ValueError("Password must contain at least one lowercase letter")

        if not any(char.isdigit() for char in value):  # Require a number
            raise ValueError("Password must contain at least one number")

        if not any(char in "@$!%*?&" for char in value):  # Require an allowed special character
            raise ValueError("Password must contain at least one special character (@$!%*?&)")

        if not all(char.isalnum() or char in "@$!%*?&" for char in value):  # Reject unsupported characters
            raise ValueError("Password contains unsupported special characters")

        return value  # Return the validated password

    @model_validator(mode="after")  # Validate the two password fields together
    def validate_passwords_match(self):

        if self.new_password != self.confirm_password:  # Compare both passwords
            raise ValueError("New password and confirm password do not match")

        return self  # Return the validated request


class EmailChangeRequest(BaseModel):
    # Accept the new email address.
    new_email: EmailStr = Field(
        ...,
        description="New email address you want to register."
    )

    @field_validator("new_email")
    @classmethod
    def validate_new_email_not_disposable(cls, value: EmailStr) -> EmailStr:
        # Reject disposable email providers.
        validate_not_disposable_email(str(value))

        # Return the validated email address.
        return value


class EmailChangeVerifyRequest(BaseModel):
    # Accept the six-digit OTP sent to the new email address.
    otp: str = Field(
        ...,
        min_length=6,
        max_length=6,
        pattern=r"^[0-9]{6}$",
        examples=["123456"],
        description="Six-digit email-change OTP received by email."
    )
    