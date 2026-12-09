
from pathlib import Path  # Import Path to build the .env file path

from pydantic_settings import BaseSettings, SettingsConfigDict  # Import settings management classes

class Settings(BaseSettings):  # Define all application configuration settings
    APP_NAME: str  # Application name
    APP_ENV: str  # Application environment
    DEBUG: bool  # Enable or disable debug mode
    API_V1_PREFIX: str  # API version prefix
    
    BACKEND_BASE_URL: str  # Base URL used to construct backend links

    DB_HOST: str  # Database host
    DB_PORT: int  # Database port
    DB_NAME: str  # Database name
    DB_USER: str  # Database username
    DB_PASSWORD: str  # Database password

    SECRET_KEY: str  # Secret key used for JWT signing
    ALGORITHM: str  # JWT signing algorithm
    
    SMTP_HOST: str  # SMTP server address
    SMTP_PORT: int  # SMTP server port
    SMTP_USERNAME: str  # Gmail email address used to send emails
    SMTP_PASSWORD: str  # Gmail app password
    SMTP_FROM_EMAIL: str  # Sender email address
    SMTP_FROM_NAME: str  # Sender display name
    
    REDIS_URL: str # Redis server connection URL
    
    #Identifies your Google OAuth application.
    GOOGLE_CLIENT_ID: str  # Google OAuth application Client ID.
    
    #Allows the backend to authenticate itself when exchanging the authorization code.
    GOOGLE_CLIENT_SECRET: str  # Google OAuth application Client Secret.
    
    #The URL Google redirects to after authentication.
    GOOGLE_REDIRECT_URI: str  # Backend callback URL registered with Google.
    
    GOOGLE_AUTHORIZATION_URL : str
    
    GOOGLE_TOKEN_URL: str
    
    
    FRONTEND_BASE_URL: str  # Frontend URL used for browser redirects.

    GOOGLE_OAUTH_HANDOFF_TTL_SECONDS: int  # Lifetime of a one-time Google login handoff code.

    GOOGLE_OAUTH_CALLBACK_PATH: str   # Frontend route that receives the one-time handoff code.


    model_config = SettingsConfigDict(  # Configure how settings are loaded
        env_file=Path(__file__).resolve().parents[2] / ".env",  # Load variables from backend/.env
        env_file_encoding="utf-8",  # Read the environment file as UTF-8
        extra="ignore"  # Ignore environment variables not declared above
    )

settings = Settings()  # Create the settings object
