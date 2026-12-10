'''
action_source
This identifies which authorized process performed the role change.

For example:
Scenario	action_source
First admin created through bootstrap command	BOOTSTRAP
Existing admin promotes another user through admin API	ADMIN_API
Authorized automated provisioning process	AUTOMATION

This is useful when investigating how an account received elevated privileges.


ex:

Role change audit
Field	Example value
Target user ID	7
Target email	admin@example.com
Previous role	USER
New role	ADMIN
Changed by user ID	5
Changed by email	rajeshprojects10@gmail.com
Action source	ADMIN_API
Reason	Platform administration
Changed at	Database timestamp
'''


from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class RoleChangeAudit(Base):
    __tablename__ = "role_change_audits"
    
    # Restrict audit values to the roles and authorized sources supported by the application.
    __table_args__ = (
        CheckConstraint(
            "previous_role IN ('USER', 'ADMIN')",
            name="ck_role_audit_previous_role",
        ),
        CheckConstraint(
            "new_role IN ('USER', 'ADMIN')",
            name="ck_role_audit_new_role",
        ),
        CheckConstraint(
            "action_source IN ('BOOTSTRAP', 'ADMIN_API', 'AUTOMATION')",
            name="ck_role_audit_action_source",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    # Store the target account as historical data, without a foreign key.
    target_user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    target_email: Mapped[str] = mapped_column(String(255), nullable=False)

    # Record the role before and after the change.
    previous_role: Mapped[str] = mapped_column(String(20), nullable=False)
    new_role: Mapped[str] = mapped_column(String(20), nullable=False)

    # Identify the operator who performed the change.
    # Nullable user ID supports initial provisioning before an admin exists.
    changed_by_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    changed_by_email: Mapped[str] = mapped_column(String(255), nullable=False)

    # Distinguish bootstrap provisioning from normal admin role management.
    action_source: Mapped[str] = mapped_column(String(20), nullable=False)

    # Explain why the role was changed.
    reason: Mapped[str] = mapped_column(String(500), nullable=False)

    # Record when the change occurred.
    changed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )