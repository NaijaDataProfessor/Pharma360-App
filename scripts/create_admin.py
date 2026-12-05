
import getpass
import re
import sys

from pathlib import Path

# Locate the Pharma360 project directory
PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import text

from config.database import engine
from modules.authentication import hash_password


def main():

    print("\n===================================")
    print(" PHARMA360 ADMINISTRATOR SETUP")
    print("===================================\n")

    print("Create your first Administrator account.\n")

    full_name = input(
        "Administrator full name: "
    ).strip()

    username = input(
        "Administrator username: "
    ).strip().lower()

    email = input(
        "Administrator email (optional): "
    ).strip() or None

    if not full_name:

        print("Full name is required.")
        return

    if not re.fullmatch(
        r"[a-z0-9._-]{3,50}",
        username
    ):

        print(
            "Username must be 3-50 characters "
            "using letters, numbers, dots, underscores or hyphens."
        )

        return

    if email and not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        email
    ):

        print("Enter a valid email address.")
        return

    password = getpass.getpass(
        "Create password (minimum 12 characters): "
    )

    confirmation = getpass.getpass(
        "Confirm password: "
    )

    if len(password) < 12:

        print("Password must contain at least 12 characters.")
        return

    if password != confirmation:

        print("Passwords do not match.")
        return

    try:

        password_hash = hash_password(password)

        with engine.begin() as connection:

            existing_user = connection.execute(
                text("""
                    SELECT 1
                    FROM public.app_users
                    WHERE LOWER(username) = LOWER(:username)
                """),
                {"username": username}
            ).first()

            if existing_user:

                print("This username already exists.")
                return

            connection.execute(
                text("""
                    INSERT INTO public.app_users (
                        full_name,
                        username,
                        email,
                        password_hash,
                        user_role,
                        is_active
                    )
                    VALUES (
                        :full_name,
                        :username,
                        :email,
                        :password_hash,
                        'Administrator',
                        TRUE
                    )
                """),
                {
                    "full_name": full_name,
                    "username": username,
                    "email": email,
                    "password_hash": password_hash
                }
            )

        print("\nAdministrator account created successfully!")

        print(f"Username: {username}")

        print("Role: Administrator")

        print("\nYou can now use this account to access Pharma360.")

    except Exception as error:

        print("\nAdministrator setup failed.")
        print(f"Error: {error}")


if __name__ == "__main__":

    main()
