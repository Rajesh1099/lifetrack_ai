
from html import escape  # Safely display user-provided text inside HTML
from textwrap import dedent  # Remove unnecessary indentation from HTML
from app.models.user import User  # Access user details
from app.core.config import settings  # Access backend URL and API prefix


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
