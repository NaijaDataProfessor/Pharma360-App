import hashlib
import hmac
import os
import secrets
import smtplib
import string
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import streamlit as st
from sqlalchemy import text

from config.database import engine
from modules.persistent_sessions import revoke_customer_session, start_customer_session


# ---------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------

PASSWORD_MIN_LENGTH = 8
PASSWORD_ITERATIONS = 600_000
OTP_LENGTH = 6
OTP_VALID_MINUTES = 10
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15

def get_config_value(key, default=None):
    value = os.getenv(key)

    if value:
        return value

    try:
        return st.secrets.get(key, default)
    except Exception:
        return default


SMTP_HOST = get_config_value("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(get_config_value("SMTP_PORT", "465"))
SMTP_USERNAME = get_config_value("SMTP_USERNAME")
SMTP_PASSWORD = get_config_value("SMTP_PASSWORD")
SMTP_FROM_EMAIL = get_config_value(
    "SMTP_FROM_EMAIL",
    SMTP_USERNAME or ""
)
SMTP_USE_TLS = get_config_value(
    "SMTP_USE_TLS",
    "true"
).lower() == "true"


# ---------------------------------------------------------------------
# Password and verification-code utilities
# ---------------------------------------------------------------------

def hash_password(password: str) -> str:
    """Return a PBKDF2-SHA256 password hash with a unique random salt."""
    if not isinstance(password, str) or len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(
            f"Password must contain at least {PASSWORD_MIN_LENGTH} characters."
        )

    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS
    )
    return (
        f"pbkdf2_sha256${PASSWORD_ITERATIONS}$"
        f"{salt.hex()}${derived.hex()}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against the stored PBKDF2-SHA256 hash."""
    try:
        algorithm, iterations, salt_hex, expected_hex = stored_hash.split("$")
        if algorithm != "pbkdf2_sha256":
            return False

        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations)
        )
        return hmac.compare_digest(actual.hex(), expected_hex)
    except (ValueError, TypeError, AttributeError):
        return False


def _hash_otp(code: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", code.encode("utf-8"), salt, 200_000
    )
    return f"{salt.hex()}${digest.hex()}"


def _verify_otp(code: str, stored: str) -> bool:
    try:
        salt_hex, expected_hex = stored.split("$")
        actual = hashlib.pbkdf2_hmac(
            "sha256", code.encode("utf-8"), bytes.fromhex(salt_hex), 200_000
        )
        return hmac.compare_digest(actual.hex(), expected_hex)
    except (ValueError, TypeError, AttributeError):
        return False



def _send_verification_email(recipient: str, code: str) -> None:
    """Send OTP using Gmail SMTP over SSL."""

    if not all([
        SMTP_USERNAME,
        SMTP_PASSWORD,
        SMTP_FROM_EMAIL
    ]):
        raise RuntimeError("SMTP configuration is incomplete.")

    message = EmailMessage()
    message["Subject"] = "Verify your Pharma360 customer account"
    message["From"] = SMTP_FROM_EMAIL
    message["To"] = recipient

    message.set_content(
        f"Your Pharma360 verification code is: {code}\n\n"
        "This code expires in 10 minutes."
    )

    with smtplib.SMTP_SSL(
        "smtp.gmail.com",
        465,
        timeout=30
    ) as server:
        server.login(SMTP_USERNAME, SMTP_PASSWORD)
        server.send_message(message)



# ---------------------------------------------------------------------
# Database access
# ---------------------------------------------------------------------

def _normalise_email(email: str) -> str:
    return (email or "").strip().lower()


def _customer_email_matches(customer_id: str, email: str) -> bool:
    """
    Require the email to already exist in the customer's contact record.
    This prevents registration using only a guessed customer ID.
    """
    query = text("""
        SELECT 1
        FROM public.customers c
        JOIN public.customer_contacts cc
          ON cc.customer_id = c.customer_id
        WHERE c.customer_id = :customer_id
          AND LOWER(TRIM(cc.email_address)) = :email
        LIMIT 1;
    """)
    with engine.connect() as connection:
        return connection.execute(
            query,
            {"customer_id": customer_id.strip(), "email": email}
        ).first() is not None


def register_customer_account(customer_id: str, email: str, password: str):
    """Create a pending customer account and email a one-time verification code."""
    customer_id = (customer_id or "").strip()
    email = _normalise_email(email)

    if not customer_id or not email:
        raise ValueError("Enter your existing customer ID and email address.")
    if len(password or "") < PASSWORD_MIN_LENGTH:
        raise ValueError(
            f"Password must contain at least {PASSWORD_MIN_LENGTH} characters."
        )
    if not _customer_email_matches(customer_id, email):
        raise ValueError(
            "We could not match that customer ID and email to an existing "
            "customer contact record. Please contact the pharmacy to update "
            "your contact details before registering."
        )

    otp = "".join(secrets.choice(string.digits) for _ in range(OTP_LENGTH))
    password_hash = hash_password(password)
    otp_hash = _hash_otp(otp)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=OTP_VALID_MINUTES)

    with engine.begin() as connection:
        existing = connection.execute(text("""
            SELECT account_status, email_verified
            FROM public.customer_accounts
            WHERE customer_id = :customer_id
               OR LOWER(email_address) = :email
            FOR UPDATE;
        """), {"customer_id": customer_id, "email": email}).mappings().first()

        if existing:
            raise ValueError(
                "An account already exists for this customer ID or email. "
                "Please sign in or contact the pharmacy for account assistance."
            )

        connection.execute(text("""
            INSERT INTO public.customer_accounts (
                customer_id,
                email_address,
                password_hash,
                account_status,
                email_verified,
                verification_code_hash,
                verification_expires_at,
                failed_login_attempts,
                locked_until
            )
            VALUES (
                :customer_id,
                :email,
                :password_hash,
                'pending',
                FALSE,
                :verification_code_hash,
                :verification_expires_at,
                0,
                NULL
            );
        """), {
            "customer_id": customer_id,
            "email": email,
            "password_hash": password_hash,
            "verification_code_hash": otp_hash,
            "verification_expires_at": expires_at
        })

    try:
        _send_verification_email(email, otp)
    except Exception:
        # Do not leave an unusable pending account if the email cannot be sent.
        with engine.begin() as connection:
            connection.execute(text("""
                DELETE FROM public.customer_accounts
                WHERE customer_id = :customer_id
                  AND email_verified = FALSE;
            """), {"customer_id": customer_id})
        raise

    return True



def register_new_customer_account(
    customer_name: str,
    email: str,
    phone_number: str,
    password: str,
    customer_area: str = "",
):
    """Create a new customer profile, contact and pending account, then send OTP."""
    customer_name = (customer_name or "").strip()
    email = _normalise_email(email)
    phone_number = (phone_number or "").strip()
    customer_area = (customer_area or "").strip()

    if not customer_name:
        raise ValueError("Enter your full name.")
    if not email or "@" not in email:
        raise ValueError("Enter a valid email address.")
    if not phone_number:
        raise ValueError("Enter your phone number.")
    if len(password or "") < PASSWORD_MIN_LENGTH:
        raise ValueError(
            f"Password must contain at least {PASSWORD_MIN_LENGTH} characters."
        )

    otp = "".join(secrets.choice(string.digits) for _ in range(OTP_LENGTH))
    password_hash = hash_password(password)
    otp_hash = _hash_otp(otp)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=OTP_VALID_MINUTES)

    customer_id = None
    with engine.begin() as connection:
        # Serialize new registrations so simultaneous requests cannot allocate
        # the same sequential CUS identifier.
        connection.execute(text("SELECT pg_advisory_xact_lock(36003601)"))

        duplicate = connection.execute(text("""
            SELECT 1
            FROM public.customer_accounts
            WHERE LOWER(email_address) = :email
            UNION
            SELECT 1
            FROM public.customer_contacts
            WHERE LOWER(TRIM(COALESCE(email_address, ''))) = :email
            LIMIT 1
        """), {"email": email}).first()

        if duplicate:
            raise ValueError(
                "This email is already associated with a customer account or "
                "contact. Please use Customer Login or contact the pharmacy."
            )

        phone_duplicate = connection.execute(text("""
            SELECT 1
            FROM public.customer_contacts
            WHERE REGEXP_REPLACE(COALESCE(phone_number, ''), '[^0-9]', '', 'g')
                = REGEXP_REPLACE(:phone, '[^0-9]', '', 'g')
              AND COALESCE(phone_number, '') <> ''
            LIMIT 1
        """), {"phone": phone_number}).first()

        if phone_duplicate:
            raise ValueError(
                "This phone number is already associated with a customer. "
                "Please contact the pharmacy if you believe this is an error."
            )

        last_number = connection.execute(text("""
            SELECT COALESCE(MAX(SUBSTRING(customer_id FROM 4)::BIGINT), 0)
            FROM public.customers
            WHERE customer_id ~ '^CUS[0-9]{5}$'
        """)).scalar_one()

        next_number = int(last_number) + 1
        if next_number > 99999:
            raise ValueError("Customer ID capacity has been reached.")

        customer_id = f"CUS{next_number:05d}"

        connection.execute(text("""
            INSERT INTO public.customers (
                customer_id, customer_name, customer_area,
                registration_date, customer_type
            )
            VALUES (
                :customer_id, :customer_name, :customer_area,
                CURRENT_DATE, 'Individual'
            )
        """), {
            "customer_id": customer_id,
            "customer_name": customer_name,
            "customer_area": customer_area or None,
        })

        connection.execute(text("""
            INSERT INTO public.customer_contacts (
                customer_id, phone_number, email_address
            )
            VALUES (:customer_id, :phone_number, :email)
        """), {
            "customer_id": customer_id,
            "phone_number": phone_number,
            "email": email,
        })

        connection.execute(text("""
            INSERT INTO public.customer_accounts (
                customer_id, email_address, password_hash,
                account_status, email_verified,
                verification_code_hash, verification_expires_at,
                failed_login_attempts, locked_until
            )
            VALUES (
                :customer_id, :email, :password_hash,
                'pending', FALSE,
                :otp_hash, :expires_at,
                0, NULL
            )
        """), {
            "customer_id": customer_id,
            "email": email,
            "password_hash": password_hash,
            "otp_hash": otp_hash,
            "expires_at": expires_at,
        })

    try:
        _send_verification_email(email, otp)
    except Exception:
        # Remove only the just-created, still-unverified registration.
        with engine.begin() as connection:
            connection.execute(text("""
                DELETE FROM public.customer_accounts
                WHERE customer_id = :customer_id AND email_verified = FALSE
            """), {"customer_id": customer_id})
            connection.execute(text("""
                DELETE FROM public.customer_contacts
                WHERE customer_id = :customer_id
            """), {"customer_id": customer_id})
            connection.execute(text("""
                DELETE FROM public.customers
                WHERE customer_id = :customer_id
            """), {"customer_id": customer_id})
        raise

    return customer_id

def verify_customer_email(email: str, code: str):
    email = _normalise_email(email)
    code = (code or "").strip()

    with engine.begin() as connection:
        account = connection.execute(text("""
            SELECT account_id, verification_code_hash,
                   verification_expires_at, account_status
            FROM public.customer_accounts
            WHERE LOWER(email_address) = :email
            FOR UPDATE;
        """), {"email": email}).mappings().one_or_none()

        if not account:
            raise ValueError("Account or verification request not found.")

        expiry = account["verification_expires_at"]
        if not account["verification_code_hash"] or not expiry:
            raise ValueError("No active verification code. Please register again.")

        now = datetime.now(timezone.utc)
        if expiry.replace(tzinfo=timezone.utc) < now:
            raise ValueError("Verification code has expired. Please register again.")

        if not _verify_otp(code, account["verification_code_hash"]):
            raise ValueError("Incorrect verification code.")

        connection.execute(text("""
            UPDATE public.customer_accounts
            SET email_verified = TRUE,
                account_status = 'active',
                verification_code_hash = NULL,
                verification_expires_at = NULL
            WHERE account_id = :account_id;
        """), {"account_id": account["account_id"]})

    return True


def authenticate_customer(email: str, password: str):
    email = _normalise_email(email)
    failure_message = None
    authenticated_customer = None

    with engine.begin() as connection:
        account = connection.execute(text("""
            SELECT account_id, customer_id, email_address, password_hash,
                   account_status, email_verified, failed_login_attempts,
                   locked_until
            FROM public.customer_accounts
            WHERE LOWER(email_address) = :email
            FOR UPDATE;
        """), {"email": email}).mappings().one_or_none()

        # Use a generic response for unknown accounts and incorrect passwords.
        if not account:
            failure_message = "Invalid email address or password."
        else:
            now = datetime.now(timezone.utc)
            locked_until = account["locked_until"]

            if locked_until and locked_until.replace(tzinfo=timezone.utc) > now:
                failure_message = (
                    "Too many unsuccessful attempts. Please try again later."
                )
            elif (
                account["account_status"] != "active"
                or not account["email_verified"]
            ):
                failure_message = (
                    "Your account is not active. Complete email verification first."
                )
            elif not verify_password(password or "", account["password_hash"]):
                attempts = int(account["failed_login_attempts"] or 0) + 1
                new_lock = (
                    now + timedelta(minutes=LOCKOUT_MINUTES)
                    if attempts >= MAX_LOGIN_ATTEMPTS else None
                )
                connection.execute(text("""
                    UPDATE public.customer_accounts
                    SET failed_login_attempts = :attempts,
                        locked_until = :locked_until
                    WHERE account_id = :account_id;
                """), {
                    "attempts": attempts,
                    "locked_until": new_lock,
                    "account_id": account["account_id"]
                })
                failure_message = "Invalid email address or password."
            else:
                connection.execute(text("""
                    UPDATE public.customer_accounts
                    SET failed_login_attempts = 0,
                        locked_until = NULL,
                        last_login_at = CURRENT_TIMESTAMP
                    WHERE account_id = :account_id;
                """), {"account_id": account["account_id"]})

                customer = connection.execute(text("""
                    SELECT customer_id
                    FROM public.customers
                    WHERE customer_id = :customer_id;
                """), {"customer_id": account["customer_id"]}).mappings().one_or_none()

                if not customer:
                    failure_message = (
                        "The customer profile linked to this account was not found."
                    )
                else:
                    authenticated_customer = {
                        "account_id": int(account["account_id"]),
                        "customer_id": account["customer_id"],
                        "email_address": account["email_address"]
                    }

    # Raise only after the transaction commits so failed-attempt counters persist.
    if failure_message:
        raise ValueError(failure_message)

    return authenticated_customer


def customer_is_authenticated() -> bool:
    return bool(st.session_state.get("customer_account"))


def customer_logout() -> None:
    try:
        revoke_customer_session()
    except Exception:
        pass
    st.session_state.pop("customer_account", None)
    st.session_state.pop("customer_portal_page", None)


# ---------------------------------------------------------------------
# Streamlit customer authentication interface
# ---------------------------------------------------------------------

def render_customer_portal_auth():
    st.subheader(":material/login: Sign in or create your account")
    st.caption("Create an account or sign in to access your pharmacy services.")

    if customer_is_authenticated():
        customer = st.session_state["customer_account"]
        st.success(f"Signed in as customer {customer['customer_id']}.")
        if st.button("Customer log out"):
            customer_logout()
            st.rerun()
        return

    new_tab, existing_tab, verify_tab, login_tab = st.tabs(
        ["New account", "Existing ID", "Verify email", "Sign in"]
    )

    with new_tab:
        st.subheader(":material/person_add: Create a new customer account")
        st.info(
            "New customers can register directly. Your account becomes active "
            "automatically after email verification."
        )
        with st.form("new_customer_registration_form"):
            full_name = st.text_input("Full name *")
            new_email = st.text_input("Email address *", key="new_customer_email")
            phone = st.text_input("Phone number *")
            area = st.text_input("Area / neighbourhood (optional)")
            new_password = st.text_input(
                "Create password", type="password",
                help=f"Use at least {PASSWORD_MIN_LENGTH} characters."
            )
            confirm_new_password = st.text_input(
                "Confirm password", type="password"
            )
            new_submitted = st.form_submit_button(
                "Create account", type="primary"
            )

        if new_submitted:
            if not full_name.strip() or not new_email.strip() or not phone.strip():
                st.error("Enter your full name, email address, and phone number.")
            elif new_password != confirm_new_password:
                st.error("The passwords do not match.")
            else:
                try:
                    new_customer_id = register_new_customer_account(
                        full_name, new_email, phone, new_password, area
                    )
                    st.session_state["pending_verification_email"] = _normalise_email(
                        new_email
                    )
                    st.success(
                        f"Registration started. Your Customer ID is {new_customer_id}. "
                        "Check your email for the six-digit verification code, "
                        "then open Verify email."
                    )
                except Exception as error:
                    st.error(str(error))

    with existing_tab:
        st.subheader(":material/verified_user: Register an existing pharmacy customer")
        st.info(
            "Use this option if you already have a Pharma360 Customer ID "
            "and your email is recorded by the pharmacy."
        )
        with st.form("existing_customer_registration_form"):
            customer_id = st.text_input("Existing customer ID", placeholder="CUS00001")
            existing_email = st.text_input("Registered email address")
            existing_password = st.text_input(
                "Create password", type="password",
                help=f"Use at least {PASSWORD_MIN_LENGTH} characters."
            )
            confirm_existing_password = st.text_input(
                "Confirm password", type="password"
            )
            existing_submitted = st.form_submit_button(
                "Register existing customer", type="primary"
            )

        if existing_submitted:
            if existing_password != confirm_existing_password:
                st.error("The passwords do not match.")
            else:
                try:
                    register_customer_account(
                        customer_id, existing_email, existing_password
                    )
                    st.session_state["pending_verification_email"] = _normalise_email(
                        existing_email
                    )
                    st.success(
                        "Registration started. Check your email for the "
                        "verification code, then open Verify email."
                    )
                except Exception as error:
                    st.error(str(error))

    with verify_tab:
        st.subheader(":material/mark_email_read: Verify your email address")
        st.info(
            "Can't find your verification email? Please check your Spam, Junk, "
            "or Promotions folder before requesting support."
        )
        with st.form("customer_email_verification_form"):
            verify_email = st.text_input(
                "Registered email address",
                value=st.session_state.get("pending_verification_email", ""),
            )
            verification_code = st.text_input(
                "Six-digit verification code", max_chars=OTP_LENGTH
            )
            verify_submitted = st.form_submit_button(
                "Verify email", type="primary"
            )

        if verify_submitted:
            try:
                verify_customer_email(verify_email, verification_code)
                st.success(
                    "Email verified. Your customer account is now active. "
                    "You can sign in and start shopping."
                )
            except Exception as error:
                st.error(str(error))

    with login_tab:
        st.subheader(":material/login: Customer login")
        with st.form("customer_login_form"):
            login_email = st.text_input("Email address", key="customer_login_email")
            login_password = st.text_input(
                "Password", type="password", key="customer_login_password"
            )
            login_submitted = st.form_submit_button("Sign in", type="primary")

        if login_submitted:
            try:
                customer = authenticate_customer(login_email, login_password)
                try:
                    start_customer_session(customer)
                except Exception:
                    st.warning(
                        "Signed in for this browser session. Persistent sign-in "
                        "will activate after the session migration is installed."
                    )
                st.session_state["customer_account"] = customer
                st.success("Login successful.")
                st.rerun()
            except Exception as error:
                st.error(str(error))

