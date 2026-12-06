import hashlib
import hmac
import secrets

import streamlit as st
from sqlalchemy import text

from config.database import engine
from modules.persistent_sessions import revoke_staff_session, start_staff_session


PASSWORD_ITERATIONS = 600_000
PASSWORD_MIN_LENGTH = 4


def hash_password(password: str) -> str:
    """Create a salted PBKDF2-SHA256 password hash for staff accounts."""
    if not isinstance(password, str) or len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(
            f"Password must contain at least {PASSWORD_MIN_LENGTH} characters."
        )

    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS,
    )
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password stored using the Pharma360 PBKDF2-SHA256 format."""
    try:
        algorithm, iterations, salt_hex, expected_hex = stored_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False

        actual = hashlib.pbkdf2_hmac(
            "sha256",
            (password or "").encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        )
        return hmac.compare_digest(actual.hex(), expected_hex)
    except (ValueError, TypeError, AttributeError):
        return False


def authenticate_user(username: str, password: str):
    """
    Authenticate an active internal staff account by username or email.
    Returns the user details expected by app.py, or None on failure.
    """
    login_value = (username or "").strip()

    if not login_value or not password:
        return None

    query = text("""
        SELECT
            user_id,
            full_name,
            username,
            email,
            password_hash,
            user_role,
            is_active
        FROM public.app_users
        WHERE LOWER(username) = LOWER(:login_value)
           OR LOWER(COALESCE(email, '')) = LOWER(:login_value)
        LIMIT 1;
    """)

    with engine.begin() as connection:
        user = connection.execute(
            query, {"login_value": login_value}
        ).mappings().one_or_none()

        if not user or not user["is_active"]:
            return None

        if not verify_password(password, user["password_hash"]):
            return None

        connection.execute(
            text("""
                UPDATE public.app_users
                SET last_login_at = CURRENT_TIMESTAMP
                WHERE user_id = :user_id;
            """),
            {"user_id": user["user_id"]},
        )

        return {
            "user_id": user["user_id"],
            "full_name": user["full_name"],
            "username": user["username"],
            "email": user["email"],
            "user_role": user["user_role"],
        }


def is_authenticated() -> bool:
    """Return True when a staff user is present in the Streamlit session."""
    return bool(
        st.session_state.get("authenticated")
        and st.session_state.get("current_user")
    )


def logout() -> None:
    """Clear the internal staff session."""
    try:
        revoke_staff_session()
    except Exception:
        pass
    st.session_state.pop("authenticated", None)
    st.session_state.pop("current_user", None)
    st.rerun()


def render_login() -> None:
    """Render the Pharma360 internal staff login screen."""
    login_col, photo_col = st.columns([1.15, 0.85], gap="large")
    with login_col:
        st.title(":material/lock: Pharma360 Staff Login")
        st.caption("Sign in with your staff username or registered email address.")

        with st.form("staff_login_form"):
            username = st.text_input("Username or email address")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign in", type="primary")

    with photo_col:
        st.image(
            "assets/pharmacist-at-work.jpg",
            use_container_width=True,
            caption="Pharmacy tools for everyday care",
        )

    if submitted:
        try:
            user = authenticate_user(username, password)
            if user:
                try:
                    start_staff_session(user)
                except Exception:
                    st.warning(
                        "Signed in for this browser session. Persistent sign-in "
                        "will activate after the session migration is installed."
                    )
                st.session_state["authenticated"] = True
                st.session_state["current_user"] = user
                st.success("Login successful.")
                st.rerun()
            else:
                st.error("Invalid username/email or password, or the account is inactive.")
        except Exception as error:
            st.error("Unable to sign in. Please check the database connection.")
            st.exception(error)
