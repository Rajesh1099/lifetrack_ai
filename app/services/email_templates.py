
from html import escape  # Safely display user-provided text inside HTML
from textwrap import dedent  # Remove unnecessary indentation from HTML
from app.models.user import User  # Access user details
from app.core.config import settings  # Access backend URL and API prefix
from datetime import datetime, timezone


def build_verification_email(user: User, verification_token: str) -> tuple[str, str, str]:  # Build all three email components
    verification_link = (  # Construct the complete verification URL
        f"{settings.BACKEND_BASE_URL}"  # Add the backend base URL
        f"{settings.API_V1_PREFIX}/auth/verify-email?token={verification_token}"  # Add endpoint and token
    )

    safe_first_name = escape(user.first_name)  # Escape HTML-sensitive characters in the user's name
    safe_verification_link = escape(verification_link, quote=True)  # Safely escape the verification URL for HTML

    subject = "Verify your LifeTrack AI account"  # Set the email subject

    body = (  # Build the plain-text email
        f"Hello {user.first_name},\n\n"  # Greet the user
        "Welcome to LifeTrack AI!\n"  # Welcome the user
        "Please verify your email using this link:\n\n"  # Explain the required action
        f"{verification_link}\n\n"  # Include the verification link
        "This link expires in 5 minutes.\n"  # Explain token expiry
        "If you did not create this account, ignore this email."  # Add a security notice
    )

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
                                <p style="font-size:15px; line-height:1.7;">Welcome to LifeTrack AI! Please verify your email address to activate your account.</p>
                                <table align="center" cellpadding="0" cellspacing="0" style="margin:30px auto;">
                                    <tr>
                                        <td align="center" style="background-color:#2563eb; border-radius:8px;">
                                            <a href="{safe_verification_link}" style="display:inline-block; padding:15px 28px; color:#ffffff; text-decoration:none; font-weight:bold; font-size:15px;">Verify Email Address</a>
                                        </td>
                                    </tr>
                                </table>
                                <p style="font-size:13px; color:#64748b; text-align:center;">This verification link expires in <strong>5 minutes</strong>.</p>
                                <hr style="border:none; border-top:1px solid #e2e8f0; margin:30px 0;">
                                <p style="font-size:12px; color:#64748b; line-height:1.6;">If you did not create this account, you can safely ignore this email.</p>
                            </td>
                        </tr>
                        <tr>
                            <td align="center" style="background-color:#f8fafc; padding:20px;">
                                <p style="font-size:11px; color:#94a3b8; margin:0;">© LifeTrack AI. All rights reserved.</p>
                            </td>
                        </tr>
                    </table>
                </td>
            </tr>
        </table>
    </body>
    </html>
    """)  # Finish building the original HTML email design

    return subject, body, html_body  # Return subject, plain-text body and HTML body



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
