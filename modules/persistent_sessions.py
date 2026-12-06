"""Persistent, server-side sessions for Pharma360 portal logins."""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

import streamlit as st
from sqlalchemy import text

from config.database import engine

try:
    import extra_streamlit_components as stx
except ImportError:  # Allows a clear deployment error until requirements install.
    stx = None


STAFF_SESSION_SECONDS = 12 * 60 * 60
CUSTOMER_SESSION_SECONDS = 7 * 24 * 60 * 60
STAFF_COOKIE = "pharma360_staff_session"
CUSTOMER_COOKIE = "pharma360_customer_session"
COOKIE_MANAGER_STATE_KEY = "_pharma360_cookie_manager"


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _is_https() -> bool:
    try:
        return str(st.context.url).lower().startswith("https://")
    except Exception:
        return False


def _cookies():
    if stx is None:
        raise RuntimeError(
            "Persistent sessions require extra-streamlit-components. "
            "Install the project requirements and restart the app."
        )
    if COOKIE_MANAGER_STATE_KEY not in st.session_state:
        st.session_state[COOKIE_MANAGER_STATE_KEY] = stx.CookieManager(
            key="pharma360_persistent_session_cookies"
        )
    return st.session_state[COOKIE_MANAGER_STATE_KEY]


def _create_session(session_kind: str, subject_id: int, max_age: int) -> str:
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=max_age)

    with engine.begin() as connection:
        connection.execute(
            text("DELETE FROM public.portal_sessions WHERE expires_at <= CURRENT_TIMESTAMP")
        )
        connection.execute(text("""
            INSERT INTO public.portal_sessions (
                token_hash, session_kind, subject_id, expires_at
            )
            VALUES (:token_hash, :session_kind, :subject_id, :expires_at)
        """), {
            "token_hash": _hash_token(token),
            "session_kind": session_kind,
            "subject_id": int(subject_id),
            "expires_at": expires_at,
        })

    return token


def _save_cookie(cookie_name: str, token: str, max_age: int) -> None:
    cookies = _cookies()
    cookies.set(
        cookie_name,
        token,
        key=f"set_{cookie_name}_{token[-12:]}",
        max_age=max_age,
        secure=_is_https(),
        same_site="strict",
    )


def _delete_cookie(cookie_name: str) -> None:
    if stx is None:
        return

    cookies = _cookies()
    if cookies.get(cookie_name):
        cookies.delete(cookie_name, key=f"delete_{cookie_name}")


def start_staff_session(user: dict) -> None:
    token = _create_session("staff", user["user_id"], STAFF_SESSION_SECONDS)
    _save_cookie(STAFF_COOKIE, token, STAFF_SESSION_SECONDS)


def start_customer_session(account: dict) -> None:
    token = _create_session(
        "customer", account["account_id"], CUSTOMER_SESSION_SECONDS
    )
    _save_cookie(CUSTOMER_COOKIE, token, CUSTOMER_SESSION_SECONDS)


def _get_cookie_token(cookie_name: str):
    if stx is None:
        return None
    return _cookies().get(cookie_name)


def restore_staff_session():
    """Restore an active staff account after a browser refresh."""
    if st.session_state.get("authenticated") and st.session_state.get("current_user"):
        return st.session_state["current_user"]

    token = _get_cookie_token(STAFF_COOKIE)
    if not token:
        return None

    try:
        with engine.begin() as connection:
            user = connection.execute(text("""
                SELECT u.user_id, u.full_name, u.username, u.email, u.user_role
                FROM public.portal_sessions s
                INNER JOIN public.app_users u ON u.user_id = s.subject_id
                WHERE s.token_hash = :token_hash
                  AND s.session_kind = 'staff'
                  AND s.expires_at > CURRENT_TIMESTAMP
                  AND COALESCE(u.is_active, FALSE) = TRUE
                LIMIT 1
            """), {"token_hash": _hash_token(token)}).mappings().one_or_none()
    except Exception:
        return None

    if not user:
        _delete_cookie(STAFF_COOKIE)
        return None

    restored_user = dict(user)
    st.session_state["authenticated"] = True
    st.session_state["current_user"] = restored_user
    return restored_user


def restore_customer_session():
    """Restore an active customer account after a browser refresh."""
    if st.session_state.get("customer_account"):
        return st.session_state["customer_account"]

    token = _get_cookie_token(CUSTOMER_COOKIE)
    if not token:
        return None

    try:
        with engine.begin() as connection:
            account = connection.execute(text("""
                SELECT ca.account_id, ca.customer_id, ca.email_address
                FROM public.portal_sessions s
                INNER JOIN public.customer_accounts ca ON ca.account_id = s.subject_id
                INNER JOIN public.customers c ON c.customer_id = ca.customer_id
                WHERE s.token_hash = :token_hash
                  AND s.session_kind = 'customer'
                  AND s.expires_at > CURRENT_TIMESTAMP
                  AND ca.account_status = 'active'
                  AND ca.email_verified = TRUE
                LIMIT 1
            """), {"token_hash": _hash_token(token)}).mappings().one_or_none()
    except Exception:
        return None

    if not account:
        _delete_cookie(CUSTOMER_COOKIE)
        return None

    restored_account = dict(account)
    st.session_state["customer_account"] = restored_account
    return restored_account


def restore_portal_sessions() -> None:
    """Restore portal authentication and return the user to the relevant portal."""
    staff_user = restore_staff_session()
    customer_account = restore_customer_session()

    if staff_user and not customer_account:
        st.session_state.setdefault("portal_mode", "staff")
    elif customer_account and not staff_user:
        st.session_state.setdefault("portal_mode", "customer")


def _revoke_session(cookie_name: str, session_kind: str) -> None:
    token = _get_cookie_token(cookie_name)
    if token:
        with engine.begin() as connection:
            connection.execute(text("""
                DELETE FROM public.portal_sessions
                WHERE token_hash = :token_hash AND session_kind = :session_kind
            """), {
                "token_hash": _hash_token(token),
                "session_kind": session_kind,
            })
    _delete_cookie(cookie_name)


def revoke_staff_session() -> None:
    _revoke_session(STAFF_COOKIE, "staff")


def revoke_customer_session() -> None:
    _revoke_session(CUSTOMER_COOKIE, "customer")
