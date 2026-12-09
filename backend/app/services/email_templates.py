
from html import escape  # Safely display user-provided text inside HTML
from textwrap import dedent  # Remove unnecessary indentation from HTML
from app.models.user import User  # Access user details
from app.core.config import settings  # Access backend URL and API prefix
from datetime import datetime, timezone


def build_verification_email(user: User, otp: str) -> tuple[str, str, str]:
    # Escape the user's first name before inserting it into HTML.
    safe_first_name = escape(user.first_name)

    # Get the current year automatically using UTC.
    current_year = datetime.now(timezone.utc).year

    # Define the email subject.
    subject = "Verify your LifeTrack AI account"

    # Build the plain-text email for clients that do not support HTML.
    body = (
        f"Hello {user.first_name},\n\n"
        "Welcome to LifeTrack AI!\n\n"
        "Use the following OTP to verify your email address:\n\n"
        f"YOUR VERIFICATION CODE: {otp}\n\n"
        "This OTP expires in 5 minutes.\n\n"
        "If you did not create this account, you can safely ignore this email.\n\n"
        f"© {current_year} LifeTrack AI. All rights reserved."
    )

    # Build the HTML email using the LifeTrack AI design.
    html_body = dedent(f"""
    <!DOCTYPE html>
    <html>
    <body style="margin:0; padding:0; background-color:#f1f5f9; font-family:Arial,sans-serif;">
        <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#f1f5f9; padding:30px 10px;">
            <tr>
                <td align="center">
                    <table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px; background-color:#ffffff; border-radius:12px; overflow:hidden;">
                        <tr>
                            <td align="center" style="background-color:#142d4e; padding:30px 20px;">
                                <h1 style="color:#ffffff; margin:0; font-size:28px;">LifeTrack AI</h1>
                                <p style="color:#c7d8ed; margin:8px 0 0; font-size:12px; letter-spacing:2px;">YOUR PERSONAL LIFE ASSISTANT</p>
                            </td>
                        </tr>
                        <tr>
                            <td style="padding:35px 30px; color:#334155;">
                                <h2 style="color:#172b4d; text-align:center; font-size:24px;">Verify your email</h2>
                                <p style="font-size:15px;">Hello {safe_first_name},</p>
                                <p style="font-size:15px; line-height:1.7;">Welcome to LifeTrack AI! Use the verification code below to activate your account.</p>

                                <!-- Highlight the OTP so the user can easily select and copy it. -->
                                <div style="margin:30px auto; padding:18px; background-color:#eff6ff; border-radius:8px; text-align:center;">
                                    <p style="font-size:12px; color:#64748b; margin:0 0 8px;">YOUR VERIFICATION CODE</p>
                                    <p style="font-size:32px; font-weight:bold; letter-spacing:8px; color:#1d4ed8; margin:0;">{otp}</p>
                                </div>

                                <p style="font-size:13px; color:#64748b; text-align:center;">This verification code expires in <strong>5 minutes</strong>.</p>
                                <hr style="border:none; border-top:1px solid #e2e8f0; margin:30px 0;">
                                <p style="font-size:12px; color:#64748b; line-height:1.6;">If you did not create this account, you can safely ignore this email. Never share this code with anyone.</p>
                            </td>
                        </tr>
                        <tr>
                            <td align="center" style="background-color:#f8fafc; padding:20px;">
                                <p style="font-size:11px; color:#94a3b8; margin:0;">© {current_year} LifeTrack AI. All rights reserved.</p>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """)

    # Return the subject, plain-text body, and HTML body.
    return subject, body, html_body


#This fn is used for password-reset URL
def build_password_reset_email(user: User, otp: str) -> tuple[str, str, str]:
    # Escape the user's name before inserting it into HTML.
    safe_first_name = escape(user.first_name)

    # Get the current year automatically using UTC.
    current_year = datetime.now(timezone.utc).year

    # Define the email subject.
    subject = "Your LifeTrack AI password reset code"

    # Build the plain-text email for clients that do not support HTML.
    body = (
        f"Hello {user.first_name},\n\n"
        "We received a request to reset your LifeTrack AI password.\n\n"
        f"YOUR PASSWORD RESET CODE: {otp}\n\n"
        "Enter this six-digit code on the password reset screen.\n"
        "This code expires in 5 minutes and can only be used once.\n\n"
        "You can select and copy the code manually from this email.\n\n"
        "If you did not request a password reset, ignore this email.\n\n"
        f"© {current_year} LifeTrack AI. All rights reserved."
    )

    # Build the HTML email with responsive styling.
    html_body = dedent(f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>LifeTrack AI - Password Reset</title>
    </head>

    <body style="
        margin:0;
        padding:0;
        background-color:#f1f5f9;
        font-family:Arial, Helvetica, sans-serif;
        color:#334155;
    ">

        <!-- Main email background -->
        <table width="100%" cellpadding="0" cellspacing="0"
            style="background-color:#f1f5f9; padding:35px 12px;">

            <tr>
                <td align="center">

                    <!-- Main email container -->
                    <table width="100%" cellpadding="0" cellspacing="0"
                        style="
                            max-width:560px;
                            background-color:#ffffff;
                            border-radius:16px;
                            overflow:hidden;
                            box-shadow:0 8px 30px rgba(15,23,42,0.08);
                        ">

                        <!-- Brand header -->
                        <tr>
                            <td align="center"
                                style="
                                    background-color:#142d4e;
                                    padding:35px 20px;
                                ">

                                <h1 style="
                                    color:#ffffff;
                                    margin:0;
                                    font-size:30px;
                                    font-weight:700;
                                    letter-spacing:0.5px;
                                ">
                                    LifeTrack AI
                                </h1>

                                <p style="
                                    color:#c7d8ed;
                                    margin:10px 0 0;
                                    font-size:11px;
                                    letter-spacing:2.5px;
                                ">
                                    YOUR PERSONAL LIFE ASSISTANT
                                </p>

                            </td>
                        </tr>

                        <!-- Main email content -->
                        <tr>
                            <td style="padding:38px 30px 30px;">

                                <!-- Email heading -->
                                <h2 style="
                                    color:#142d4e;
                                    text-align:center;
                                    font-size:25px;
                                    margin:0 0 15px;
                                ">
                                    Reset Your Password
                                </h2>

                                <!-- Greeting -->
                                <p style="
                                    font-size:15px;
                                    line-height:1.7;
                                    margin:0 0 18px;
                                ">
                                    Hello {safe_first_name},
                                </p>

                                <!-- Explanation -->
                                <p style="
                                    font-size:15px;
                                    line-height:1.8;
                                    color:#475569;
                                    margin:0 0 25px;
                                ">
                                    We received a request to reset your
                                    LifeTrack AI password. Use the secure
                                    verification code below to continue.
                                </p>

                                <!-- OTP section -->
                                <table width="100%" cellpadding="0" cellspacing="0"
                                    style="
                                        background-color:#f8fafc;
                                        border:1px solid #e2e8f0;
                                        border-radius:12px;
                                    ">

                                    <tr>
                                        <td align="center" style="padding:25px 15px;">

                                            <p style="
                                                color:#64748b;
                                                font-size:12px;
                                                font-weight:700;
                                                letter-spacing:1.5px;
                                                margin:0 0 15px;
                                            ">
                                                YOUR VERIFICATION CODE
                                            </p>

                                            <!-- Selectable OTP text -->
                                            <div style="
                                                display:inline-block;
                                                background-color:#eff6ff;
                                                border:1px solid #bfdbfe;
                                                border-radius:10px;
                                                padding:16px 22px;
                                            ">

                                                <span style="
                                                    color:#1d4ed8;
                                                    font-size:34px;
                                                    font-weight:700;
                                                    letter-spacing:9px;
                                                    font-family:Arial, Helvetica, sans-serif;
                                                ">
                                                    {otp}
                                                </span>

                                            </div>

                                            <p style="
                                                color:#64748b;
                                                font-size:12px;
                                                margin:15px 0 0;
                                                line-height:1.6;
                                            ">
                                                Select and copy this code to
                                                enter it on the password reset screen.
                                            </p>

                                        </td>
                                    </tr>

                                </table>

                                <!-- Expiry information -->
                                <table width="100%" cellpadding="0" cellspacing="0"
                                    style="margin-top:22px;">

                                    <tr>
                                        <td style="
                                            background-color:#fff7ed;
                                            border-left:4px solid #f59e0b;
                                            border-radius:5px;
                                            padding:14px 16px;
                                        ">

                                            <p style="
                                                color:#9a3412;
                                                font-size:13px;
                                                line-height:1.6;
                                                margin:0;
                                            ">
                                                <strong>Security notice:</strong>
                                                This code expires in
                                                <strong>5 minutes</strong>
                                                and can only be used once.
                                            </p>

                                        </td>
                                    </tr>

                                </table>

                                <!-- Security warning -->
                                <p style="
                                    color:#64748b;
                                    font-size:13px;
                                    line-height:1.8;
                                    margin:25px 0 0;
                                ">
                                    If you did not request a password reset,
                                    you can safely ignore this email.
                                    Never share this verification code with anyone.
                                </p>

                            </td>
                        </tr>

                        <!-- Footer -->
                        <tr>
                            <td align="center"
                                style="
                                    background-color:#f8fafc;
                                    border-top:1px solid #e2e8f0;
                                    padding:22px 15px;
                                ">

                                <p style="
                                    color:#475569;
                                    font-size:13px;
                                    font-weight:600;
                                    margin:0 0 8px;
                                ">
                                    LifeTrack AI
                                </p>

                                <p style="
                                    color:#94a3b8;
                                    font-size:11px;
                                    line-height:1.6;
                                    margin:0;
                                ">
                                    © {current_year} LifeTrack AI.
                                    All rights reserved.
                                </p>

                            </td>
                        </tr>

                    </table>

                </td>
            </tr>

        </table>

    </body>
    </html>
    """)

    # Return the subject, plain-text body and HTML body.
    return subject, body, html_body



def build_email_change_email(
    user: User,
    new_email: str,
    otp: str,
) -> tuple[str, str, str]:
    # Escape user-provided values before inserting them into HTML.
    safe_first_name = escape(user.first_name)
    safe_old_email = escape(user.email)
    safe_new_email = escape(new_email)

    # Get the current year automatically using UTC.
    current_year = datetime.now(timezone.utc).year

    # Define the email subject.
    subject = "Verify your new LifeTrack AI email address"

    # Build the plain-text email.
    body = (
        f"Hello {user.first_name},\n\n"
        "We received a request to change your LifeTrack AI account email address.\n\n"
        f"CURRENT EMAIL ADDRESS: {user.email}\n"
        f"REQUESTED NEW EMAIL ADDRESS: {new_email}\n\n"
        f"YOUR EMAIL CHANGE CODE: {otp}\n\n"
        "Enter this six-digit code to confirm your new email address.\n"
        "This code expires in 5 minutes and can only be used once.\n\n"
        "Your current email address will remain unchanged until verification succeeds.\n\n"
        "If you did not request this change, secure your account and contact support.\n\n"
        f"© {current_year} LifeTrack AI. All rights reserved."
    )

    # Build the HTML email using the existing LifeTrack AI design.
    html_body = dedent(f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>LifeTrack AI - Email Change Verification</title>
    </head>
    <body style="margin:0; padding:0; background-color:#f1f5f9; font-family:Arial,sans-serif; color:#334155;">
        <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#f1f5f9; padding:35px 12px;">
            <tr>
                <td align="center">
                    <table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px; background-color:#ffffff; border-radius:16px; overflow:hidden;">

                        <!-- Brand header -->
                        <tr>
                            <td align="center" style="background-color:#142d4e; padding:35px 20px;">
                                <h1 style="color:#ffffff; margin:0; font-size:30px;">LifeTrack AI</h1>
                                <p style="color:#c7d8ed; margin:10px 0 0; font-size:11px; letter-spacing:2.5px;">
                                    YOUR PERSONAL LIFE ASSISTANT
                                </p>
                            </td>
                        </tr>

                        <!-- Main email content -->
                        <tr>
                            <td style="padding:38px 30px 30px;">

                                <h2 style="color:#142d4e; text-align:center; font-size:25px;">
                                    Verify Your New Email
                                </h2>

                                <p style="font-size:15px; line-height:1.7;">
                                    Hello {safe_first_name},
                                </p>

                                <p style="font-size:15px; line-height:1.8; color:#475569;">
                                    We received a request to change the email address
                                    associated with your LifeTrack AI account.
                                </p>

                                <!-- Current email address -->
                                <div style="margin:25px 0 12px; padding:15px; background-color:#f8fafc; border-radius:8px; text-align:center;">
                                    <p style="font-size:12px; color:#64748b; margin:0 0 8px;">
                                        CURRENT EMAIL ADDRESS
                                    </p>
                                    <p style="font-size:15px; font-weight:bold; color:#64748b; margin:0;">
                                        {safe_old_email}
                                    </p>
                                </div>

                                <!-- Requested new email address -->
                                <div style="margin:12px 0 25px; padding:15px; background-color:#f8fafc; border-radius:8px; text-align:center;">
                                    <p style="font-size:12px; color:#64748b; margin:0 0 8px;">
                                        REQUESTED NEW EMAIL ADDRESS
                                    </p>
                                    <p style="font-size:15px; font-weight:bold; color:#142d4e; margin:0;">
                                        {safe_new_email}
                                    </p>
                                </div>

                                <!-- OTP section -->
                                <div style="margin:25px 0; padding:22px; background-color:#eff6ff; border-radius:10px; text-align:center;">
                                    <p style="font-size:12px; color:#64748b; margin:0 0 12px; letter-spacing:1px;">
                                        YOUR EMAIL CHANGE CODE
                                    </p>
                                    <p style="font-size:34px; font-weight:bold; letter-spacing:9px; color:#1d4ed8; margin:0;">
                                        {otp}
                                    </p>
                                </div>

                                <p style="color:#64748b; font-size:13px; text-align:center;">
                                    This code expires in <strong>5 minutes</strong>
                                    and can only be used once.
                                </p>

                                <hr style="border:none; border-top:1px solid #e2e8f0; margin:30px 0;">

                                <p style="color:#64748b; font-size:13px; line-height:1.8;">
                                    Your current email address will remain unchanged
                                    until you successfully verify this code.
                                    If you did not request this change, secure your
                                    account and contact support. Never share this
                                    code with anyone.
                                </p>
                            </td>
                        </tr>

                        <!-- Footer -->
                        <tr>
                            <td align="center" style="background-color:#f8fafc; border-top:1px solid #e2e8f0; padding:22px 15px;">
                                <p style="color:#475569; font-size:13px; font-weight:600;">
                                    LifeTrack AI
                                </p>
                                <p style="color:#94a3b8; font-size:11px;">
                                    © {current_year} LifeTrack AI. All rights reserved.
                                </p>
                            </td>
                        </tr>

                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """)

    # Return the subject, plain-text body, and HTML body.
    return subject, body, html_body



def build_account_deletion_email(user: User, otp: str) -> tuple[str, str, str]:
    # Escape the user's first name before inserting it into HTML.
    safe_first_name = escape(user.first_name)

    # Get the current year automatically using UTC.
    current_year = datetime.now(timezone.utc).year

    # Define the email subject.
    subject = "Confirm your LifeTrack AI account deletion"

    # Build the plain-text email for clients that do not support HTML.
    body = (
        f"Hello {user.first_name},\n\n"
        "We received a request to permanently delete your LifeTrack AI account.\n\n"
        f"YOUR ACCOUNT DELETION CODE: {otp}\n\n"
        "Enter this six-digit code to confirm your account deletion.\n"
        "This code expires in 5 minutes and can only be used once.\n\n"
        "Your account will be permanently deleted only after you enter this code "
        "and confirm your registered email address.\n\n"
        "If you did not request this deletion, ignore this email and keep your account secure.\n\n"
        f"© {current_year} LifeTrack AI. All rights reserved."
    )

    # Build the HTML email using the existing LifeTrack AI design.
    html_body = dedent(f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>LifeTrack AI - Account Deletion</title>
    </head>
    <body style="margin:0; padding:0; background-color:#f1f5f9; font-family:Arial,sans-serif; color:#334155;">
        <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#f1f5f9; padding:35px 12px;">
            <tr>
                <td align="center">
                    <table width="100%" cellpadding="0" cellspacing="0" style="max-width:560px; background-color:#ffffff; border-radius:16px; overflow:hidden;">

                        <!-- Brand header -->
                        <tr>
                            <td align="center" style="background-color:#142d4e; padding:35px 20px;">
                                <h1 style="color:#ffffff; margin:0; font-size:30px;">LifeTrack AI</h1>
                                <p style="color:#c7d8ed; margin:10px 0 0; font-size:11px; letter-spacing:2.5px;">
                                    YOUR PERSONAL LIFE ASSISTANT
                                </p>
                            </td>
                        </tr>

                        <!-- Main email content -->
                        <tr>
                            <td style="padding:38px 30px 30px;">
                                <h2 style="color:#991b1b; text-align:center; font-size:25px;">
                                    Confirm Account Deletion
                                </h2>

                                <p style="font-size:15px; line-height:1.7;">
                                    Hello {safe_first_name},
                                </p>

                                <p style="font-size:15px; line-height:1.8; color:#475569;">
                                    We received a request to permanently delete your
                                    LifeTrack AI account. Use the verification code below
                                    to confirm this request.
                                </p>

                                <!-- OTP section -->
                                <div style="margin:25px 0; padding:22px; background-color:#fff1f2; border:1px solid #fecdd3; border-radius:10px; text-align:center;">
                                    <p style="font-size:12px; color:#9f1239; margin:0 0 12px; letter-spacing:1px;">
                                        YOUR ACCOUNT DELETION CODE
                                    </p>
                                    <p style="font-size:34px; font-weight:bold; letter-spacing:9px; color:#be123c; margin:0;">
                                        {otp}
                                    </p>
                                </div>

                                <!-- Expiry information -->
                                <p style="color:#64748b; font-size:13px; text-align:center;">
                                    This code expires in <strong>5 minutes</strong>
                                    and can only be used once.
                                </p>

                                <!-- Permanent deletion warning -->
                                <div style="margin-top:25px; padding:16px; background-color:#fff7ed; border-left:4px solid #f59e0b; border-radius:5px;">
                                    <p style="color:#9a3412; font-size:13px; line-height:1.7; margin:0;">
                                        <strong>Important:</strong>
                                        Your account and its associated data will be
                                        permanently deleted after successful confirmation.
                                        This action cannot be undone.
                                    </p>
                                </div>

                                <p style="color:#64748b; font-size:13px; line-height:1.8; margin-top:25px;">
                                    If you did not request this deletion, ignore this email.
                                    Never share this verification code with anyone.
                                </p>
                            </td>
                        </tr>

                        <!-- Footer -->
                        <tr>
                            <td align="center" style="background-color:#f8fafc; border-top:1px solid #e2e8f0; padding:22px 15px;">
                                <p style="color:#475569; font-size:13px; font-weight:600;">
                                    LifeTrack AI
                                </p>
                                <p style="color:#94a3b8; font-size:11px;">
                                    © {current_year} LifeTrack AI. All rights reserved.
                                </p>
                            </td>
                        </tr>

                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """)

    # Return the subject, plain-text body, and HTML body.
    return subject, body, html_body