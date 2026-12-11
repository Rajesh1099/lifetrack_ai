
"""
Bootstrap the first administrator account.

Requirements:
1. Accept target email, operator email, and reason as CLI arguments.
2. Normalize both email addresses.
3. Find and lock target and operator account rows.
4. Re-fetch both accounts after acquiring locks.
5. Require both accounts to exist, be active, and be verified.
6. Do not create duplicate audit records for an existing ADMIN.
7. Update the target role and create the audit record in one transaction.
8. Roll back uncommitted changes if an operation fails.
"""

# Provides application-level error logging.
import logging

# Reads values supplied through the terminal.
import argparse

# Returns the script's success or failure status.
import sys

# Provides SQL functions such as LOWER() for email matching.
from sqlalchemy import func

# Reuses the application's existing database row-locking function.
from app.database.locks import lock_user_for_transaction

# Reuses the existing database session factory.
from app.database.session import SessionLocal

# Imports the model that stores role-change audit history.
from app.models.role_change_audit import RoleChangeAudit

# Imports the User model to find and update accounts.
from app.models.user import User

# Imports the allowed application roles.
from app.models.user_role import UserRole


# Creates a logger associated with this module.
logger = logging.getLogger(__name__)


def parse_arguments():
    """
    Read the target email, operator email, and reason
    supplied when the script is executed.
    """

    # Create a parser for command-line arguments.
    parser = argparse.ArgumentParser(
        description="Promote an existing verified user to ADMIN."
    )

    # Identify the account that should receive ADMIN access.
    parser.add_argument(
        "--target-email",
        required=True,
        help="Email address of the account to promote.",
    )

    # Identify the registered user performing the operation.
    parser.add_argument(
        "--operator-email",
        required=True,
        help="Email address of the operator performing the operation.",
    )

    # Explain why administrator access is being granted.
    parser.add_argument(
        "--reason",
        required=True,
        help="Reason for granting admin access.",
    )

    # Return the values entered in the terminal.
    return parser.parse_args()


def bootstrap_admin(target_email, operator_email, reason):
    """
    Promote an existing USER account to ADMIN.

    Both target and operator must exist, be active,
    and have verified email addresses.

    The operator does not need the ADMIN role.
    """

    # Remove surrounding spaces and normalize both email addresses.
    target_email = target_email.strip().lower()
    operator_email = operator_email.strip().lower()

    # Remove unnecessary spaces from the reason.
    reason = reason.strip()

    # Reject empty input before accessing the database.
    if not target_email or not operator_email or not reason:
        print("Error: Email addresses and reason cannot be empty.")
        return 1

    # The audit table allows a maximum of 500 characters for the reason.
    if len(reason) > 500:
        print("Error: Reason cannot exceed 500 characters.")
        return 1

    # Initialize the session reference before entering the try block.
    # This allows the finally block to check whether a session was created.
    db = None

    try:
        # Create a database session using the existing session factory.
        db = SessionLocal()

        # Find the target account using a case-insensitive email comparison.
        target_user_id = (
            db.query(User.id)
            .filter(func.lower(User.email) == target_email)
            .scalar()
        )

        # Stop if the target account does not exist.
        if target_user_id is None:
            db.rollback()
            print("Error: Target account was not found.")
            return 1

        # Find the operator account using a case-insensitive email comparison.
        operator_user_id = (
            db.query(User.id)
            .filter(func.lower(User.email) == operator_email)
            .scalar()
        )

        # Stop if the operator is not a registered application user.
        if operator_user_id is None:
            db.rollback()
            print("Error: Operator account was not found.")
            return 1

        # Collect both user IDs and remove duplicates.
        # This handles the case where target and operator are the same user.
        user_ids = sorted({target_user_id, operator_user_id})

        # Lock both user rows in ascending ID order.
        # Consistent ordering helps reduce deadlock risk.
        for user_id in user_ids:
            lock_user_for_transaction(db, user_id)

        # Re-fetch the target account after acquiring its row lock.
        target_user = (
            db.query(User)
            .filter(User.id == target_user_id)
            .populate_existing()
            .first()
        )

        # Re-fetch the operator account after acquiring its row lock.
        operator_user = (
            db.query(User)
            .filter(User.id == operator_user_id)
            .populate_existing()
            .first()
        )

        # Confirm that both accounts still exist.
        if target_user is None or operator_user is None:
            db.rollback()
            print("Error: Target or operator account no longer exists.")
            return 1

        # Ensure the target email has not changed while waiting for the lock.
        if target_user.email.strip().lower() != target_email:
            db.rollback()
            print("Error: Target email changed. Rerun using the current email.")
            return 1

        # Ensure the operator email has not changed while waiting for the lock.
        if operator_user.email.strip().lower() != operator_email:
            db.rollback()
            print("Error: Operator email changed. Rerun using the current email.")
            return 1

        # The operator must have an active account.
        if not operator_user.is_active:
            db.rollback()
            print("Error: Operator account is inactive.")
            return 1

        # The operator must have a verified email address.
        if not operator_user.is_verified:
            db.rollback()
            print("Error: Operator account email is not verified.")
            return 1

        # The target account must also be active.
        if not target_user.is_active:
            db.rollback()
            print("Error: Target account is inactive.")
            return 1

        # The target account must also have a verified email address.
        if not target_user.is_verified:
            db.rollback()
            print("Error: Target account email is not verified.")
            return 1

        # If the target is already ADMIN, avoid duplicate audit records.
        if target_user.role == UserRole.ADMIN.value:
            db.rollback()
            print("No change: Target account is already an ADMIN.")
            return 0

        # Reject unexpected role values instead of silently changing them.
        if target_user.role != UserRole.USER.value:
            db.rollback()
            print("Error: Target account has an unsupported role.")
            return 1

        # Save the target's previous role for the audit record.
        previous_role = target_user.role

        # Define the new role.
        new_role = UserRole.ADMIN.value

        # Capture output values before committing.
        # SQLAlchemy may expire ORM objects after commit.
        target_email_output = target_user.email
        operator_email_output = operator_user.email

        # Promote the target account to ADMIN.
        target_user.role = new_role

        # Create an audit record describing the role change.
        audit_record = RoleChangeAudit(
            target_user_id=target_user.id,
            target_email=target_user.email,
            previous_role=previous_role,
            new_role=new_role,

            # Store the actual operator's database user ID.
            changed_by_user_id=operator_user.id,

            # Store the operator's email from the database record.
            changed_by_email=operator_user.email,

            # Identify this operation as the initial bootstrap.
            action_source="BOOTSTRAP",

            # Store the explanation for granting administrator access.
            reason=reason,
        )

        # Add the audit record to the current transaction.
        db.add(audit_record)

        # Save the role update and audit record together.
        db.commit()

        # Display confirmation using local variables.
        # These do not trigger additional database queries.
        print("Admin provisioning completed successfully.")
        print(f"Target account: {target_email_output}")
        print(f"Operator account: {operator_email_output}")
        print(f"Previous role: {previous_role}")
        print(f"New role: {new_role}")

        # Return zero to indicate success.
        return 0

    except Exception:
        # Record the original exception and its full traceback.
        logger.exception("Admin provisioning failed.")

        # Attempt to roll back any uncommitted database changes.
        if db is not None:
            try:
                db.rollback()

            except Exception:
                # Record a separate error if rollback itself fails.
                logger.exception("Database rollback failed.")

        # Do not claim that nothing was committed.
        # A connection failure during commit can leave the outcome uncertain.
        print(
            "Error: Admin provisioning failed. "
            "Check application logs and verify the database state before retrying."
        )

        # Return a failure status.
        return 1

    finally:
        # Always close the database session if it was created.
        if db is not None:
            try:
                db.close()

            except Exception:
                # Record a session cleanup failure.
                logger.exception("Failed to close the database session.")


def main():
    # Read the command-line arguments.
    args = parse_arguments()

    # Pass the supplied values to the provisioning function.
    return bootstrap_admin(
        target_email=args.target_email,
        operator_email=args.operator_email,
        reason=args.reason,
    )


# Execute main() only when this module is run directly.
if __name__ == "__main__":
    # Return the result to the operating system.
    sys.exit(main())
