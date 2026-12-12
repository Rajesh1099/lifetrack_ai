from app.models.user import User  # Import User model
from app.models.refresh_token import RefreshToken  # Import refresh-token model
from app.models.revoked_access_token import RevokedAccessToken  # Import revoked access-token model
from app.models.token_family import TokenFamily  # Registers the login-session model.
from app.models.email_outbox import EmailOutbox  # Register the email outbox model
from app.models.password_reset_token import PasswordResetToken
from app.models.password_history import PasswordHistory
from app.models.email_change_token import EmailChangeToken  # Register email-change OTP model
# Register the GoogleAccount model so SQLAlchemy and Alembic can discover its table.
from app.models.google_account import GoogleAccount
from app.models.email_verification_otp import EmailVerificationOTP
from app.models.account_deletion_audit import AccountDeletionAudit
from app.models.account_deletion_otp import AccountDeletionOTP  # Register the account-deletion OTP model.
from app.models.role_change_audit import RoleChangeAudit  # Register role-change audit model.
from app.models.financial_profile import FinancialProfile
from app.models.income_source import IncomeSource
from app.models.income_record import IncomeRecord
from app.models.business_expense import BusinessExpense