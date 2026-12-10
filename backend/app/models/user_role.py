from enum import Enum


class UserRole(str, Enum):
    # Default role assigned to every newly registered account.
    USER = "USER"

    # Role assigned only through a controlled admin-promotion process.
    ADMIN = "ADMIN"