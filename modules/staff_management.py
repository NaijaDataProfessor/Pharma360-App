import re

import pandas as pd
import streamlit as st
from sqlalchemy import text

from config.database import engine
from modules.authentication import hash_password, is_authenticated


ADMIN_ROLE = "Administrator"
STAFF_ROLES = ["Pharmacy Manager", "Staff"]
RESET_PASSWORD_MIN_LENGTH = 6


def _current_user_is_admin():
    if not is_authenticated():
        return False

    current_user = st.session_state.get("current_user", {})
    return current_user.get("user_role") == ADMIN_ROLE


def create_staff_account(
    full_name: str,
    username: str,
    email: str | None,
    password: str,
    user_role: str,
):
    """Create a Pharmacy Manager or Staff account."""
    if not _current_user_is_admin():
        raise PermissionError("Only an Administrator can create staff accounts.")

    full_name = full_name.strip()
    username = username.strip().lower()
    email = email.strip().lower() if email else None

    if not full_name:
        raise ValueError("Full name is required.")

    if not re.fullmatch(r"[a-z0-9._-]{3,50}", username):
        raise ValueError(
            "Username must be 3-50 characters and use letters, numbers, dots, underscores or hyphens."
        )

    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Enter a valid email address or leave the email blank.")

    if len(password) < 6:
        raise ValueError("Temporary password must contain at least 6 characters.")

    if user_role not in STAFF_ROLES:
        raise ValueError("Only Pharmacy Manager and Staff roles can be created here.")

    password_hash = hash_password(password)

    with engine.begin() as connection:
        existing_username = connection.execute(
            text("""
                SELECT 1
                FROM public.app_users
                WHERE LOWER(username) = LOWER(:username)
                LIMIT 1
            """),
            {"username": username},
        ).first()

        if existing_username:
            raise ValueError("That username is already in use.")

        if email:
            existing_email = connection.execute(
                text("""
                    SELECT 1
                    FROM public.app_users
                    WHERE LOWER(email) = LOWER(:email)
                    LIMIT 1
                """),
                {"email": email},
            ).first()

            if existing_email:
                raise ValueError("That email address is already in use.")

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
                    :user_role,
                    TRUE
                )
            """),
            {
                "full_name": full_name,
                "username": username,
                "email": email,
                "password_hash": password_hash,
                "user_role": user_role,
            },
        )


def get_staff_accounts():
    if not _current_user_is_admin():
        raise PermissionError("Only an Administrator can view staff accounts.")

    query = text("""
        SELECT
            user_id,
            full_name,
            username,
            email,
            user_role,
            is_active,
            created_at,
            last_login_at
        FROM public.app_users
        ORDER BY
            CASE user_role
                WHEN 'Administrator' THEN 1
                WHEN 'Pharmacy Manager' THEN 2
                ELSE 3
            END,
            full_name
    """)

    with engine.connect() as connection:
        return pd.read_sql(query, connection)


def set_staff_account_status(user_id: int, is_active: bool):
    """Activate/deactivate a non-admin account. Cannot modify an Administrator."""
    if not _current_user_is_admin():
        raise PermissionError("Only an Administrator can manage staff accounts.")

    current_user_id = st.session_state["current_user"]["user_id"]
    if int(user_id) == int(current_user_id):
        raise ValueError("You cannot deactivate your own account.")

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE public.app_users
                SET is_active = :is_active
                WHERE user_id = :user_id
                  AND user_role IN ('Pharmacy Manager', 'Staff')
            """),
            {"is_active": bool(is_active), "user_id": int(user_id)},
        )

        if result.rowcount == 0:
            raise ValueError("Account not found or it is an Administrator account.")


def reset_staff_password(user_id: int, new_password: str):
    """Allow an Administrator to reset the password of a selected staff account."""
    if not _current_user_is_admin():
        raise PermissionError("Only an Administrator can reset staff passwords.")

    if not new_password or len(new_password) < RESET_PASSWORD_MIN_LENGTH:
        raise ValueError(
            f"New password must contain at least {RESET_PASSWORD_MIN_LENGTH} characters."
        )

    password_hash = hash_password(new_password)

    with engine.begin() as connection:
        result = connection.execute(
            text("""
                UPDATE public.app_users
                SET password_hash = :password_hash
                WHERE user_id = :user_id
            """),
            {
                "password_hash": password_hash,
                "user_id": int(user_id),
            },
        )

        if result.rowcount == 0:
            raise ValueError("The selected staff account was not found.")


def render_staff_management():
    st.title(":material/manage_accounts: Staff Management")
    st.caption(
        "Create and manage internal Pharma360 accounts. "
        "Only Administrators can access this module."
    )

    if not _current_user_is_admin():
        st.error("Access denied. Administrator privileges are required.")
        st.stop()

    create_tab, accounts_tab, reset_tab = st.tabs(
        ["Create Staff Account", "Staff Accounts", "Reset Staff Password"]
    )

    with create_tab:
        st.subheader(":material/person_add: Create a new staff account")
        st.info(
            "This form can create Pharmacy Manager and Staff accounts only. "
            "Administrator accounts must be provisioned through the controlled setup process."
        )

        with st.form("create_staff_account_form", clear_on_submit=True):
            full_name = st.text_input("Full name *")
            username = st.text_input("Username *").strip().lower()
            email = st.text_input("Email address (optional)")
            user_role = st.selectbox("Assign role *", STAFF_ROLES)
            password = st.text_input(
                "Temporary password *",
                type="password",
                help="Use at least 12 characters. Share it securely with the staff member.",
            )
            confirm_password = st.text_input(
                "Confirm temporary password *",
                type="password",
            )

            submitted = st.form_submit_button(
                "Create account",
                type="primary",
                use_container_width=True,
            )

        if submitted:
            if password != confirm_password:
                st.error("The passwords do not match.")
            else:
                try:
                    create_staff_account(
                        full_name=full_name,
                        username=username,
                        email=email or None,
                        password=password,
                        user_role=user_role,
                    )
                    st.success(
                        f"Account created for {full_name.strip()} with the role {user_role}."
                    )
                    st.info(
                        "The staff member can now sign in using the assigned username "
                        "and temporary password. Share credentials securely."
                    )
                except (ValueError, PermissionError) as error:
                    st.error(str(error))
                except Exception as error:
                    st.error("The account could not be created. Check the database connection.")
                    st.exception(error)

    with accounts_tab:
        st.subheader(":material/groups: Existing staff accounts")
        try:
            staff = get_staff_accounts()
            if staff.empty:
                st.info("No staff accounts have been created.")
            else:
                display = staff.copy()
                display["is_active"] = display["is_active"].map(
                    {True: "Active", False: "Inactive"}
                )
                st.dataframe(
                    display,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "user_id": "User ID",
                        "full_name": "Full name",
                        "username": "Username",
                        "email": "Email",
                        "user_role": "Role",
                        "is_active": "Status",
                        "created_at": "Created",
                        "last_login_at": "Last login",
                    },
                )

                manageable = staff[
                    staff["user_role"].isin(STAFF_ROLES)
                ].copy()

                if not manageable.empty:
                    st.markdown("#### Activate or deactivate an account")
                    choices = {
                        f"{row.full_name} ({row.username}) â€” {row.user_role}": int(row.user_id)
                        for row in manageable.itertuples(index=False)
                    }
                    selected_label = st.selectbox(
                        "Select staff account",
                        list(choices.keys()),
                        key="status_staff_account",
                    )
                    selected_id = choices[selected_label]
                    selected_row = manageable[
                        manageable["user_id"] == selected_id
                    ].iloc[0]

                    new_status = st.selectbox(
                        "Account status",
                        ["Active", "Inactive"],
                        index=0 if bool(selected_row["is_active"]) else 1,
                    )

                    if st.button("Update account status"):
                        try:
                            set_staff_account_status(
                                selected_id,
                                new_status == "Active",
                            )
                            st.success("Staff account status updated.")
                            st.rerun()
                        except (ValueError, PermissionError) as error:
                            st.error(str(error))
                        except Exception:
                            st.error("Unable to update this account status.")
        except Exception as error:
            st.error("Unable to retrieve staff accounts from PostgreSQL.")
            st.exception(error)

    with reset_tab:
        st.subheader(":material/lock_reset: Reset a staff password")
        st.warning(
            "The new password takes effect immediately. The selected user must use "
            "the new password at their next sign-in. Share it through a secure channel."
        )

        try:
            accounts = get_staff_accounts()
            if accounts.empty:
                st.info("There are no staff accounts to reset.")
            else:
                choices = {
                    f"{row.full_name} ({row.username}) â€” {row.user_role}": int(row.user_id)
                    for row in accounts.itertuples(index=False)
                }

                with st.form("admin_reset_staff_password_form", clear_on_submit=True):
                    selected_label = st.selectbox(
                        "Select account",
                        list(choices.keys()),
                    )
                    new_password = st.text_input(
                        "New password",
                        type="password",
                        help=f"Use at least {RESET_PASSWORD_MIN_LENGTH} characters.",
                    )
                    confirm_new_password = st.text_input(
                        "Confirm new password",
                        type="password",
                    )
                    confirm_reset = st.checkbox(
                        "I confirm that I am authorised to reset this account's password."
                    )
                    reset_submitted = st.form_submit_button(
                        "Reset password",
                        type="primary",
                    )

                if reset_submitted:
                    if new_password != confirm_new_password:
                        st.error("The new passwords do not match.")
                    elif not confirm_reset:
                        st.error("Please confirm that you are authorised to perform this reset.")
                    else:
                        try:
                            reset_staff_password(
                                choices[selected_label],
                                new_password,
                            )
                            st.success(
                                f"Password successfully reset for {selected_label}. "
                                "The new password is now active."
                            )
                        except (ValueError, PermissionError) as error:
                            st.error(str(error))
                        except Exception as error:
                            st.error("Unable to reset the password. No success was confirmed.")
                            st.exception(error)
        except Exception as error:
            st.error("Unable to load staff accounts for password reset.")
            st.exception(error)

