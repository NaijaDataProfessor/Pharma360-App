import re
import streamlit as st
from sqlalchemy import text
from config.database import engine


CHANNELS = ["WhatsApp", "SMS", "Email"]
CONSENT_LABEL_TO_DB = {
    "Not given": None,
    "Opted in": "opted_in",
    "Opted out": "opted_out",
}


def generate_customer_id(connection):
    """
    Generate the next CUS###### identifier while holding a transaction-level
    advisory lock, preventing two simultaneous registrations from selecting
    the same next ID.
    """
    connection.execute(text("SELECT pg_advisory_xact_lock(36003600)"))
    result = connection.execute(
        text("""
            SELECT COALESCE(
                MAX(CAST(SUBSTRING(customer_id FROM 4) AS BIGINT)),
                0
            )
            FROM public.customers
            WHERE customer_id ~ '^CUS[0-9]+$'
        """)
    )
    next_number = int(result.scalar() or 0) + 1
    return f"CUS{next_number:05d}"


def register_customer(
    customer_name,
    customer_gender,
    customer_type,
    customer_area,
    customer_city_country,
    phone_number,
    whatsapp_number,
    email_address,
    preferred_channel,
    consent_choices,
    consent_source,
):
    """
    Insert a customer and, when supplied, their contact details and
    channel-specific consent records in one database transaction.
    """
    with engine.begin() as connection:
        customer_id = generate_customer_id(connection)

        connection.execute(
            text("""
                INSERT INTO public.customers (
                    customer_id,
                    customer_name,
                    customer_area,
                    customer_city_country,
                    registration_date,
                    customer_gender,
                    customer_type
                )
                VALUES (
                    :customer_id,
                    :customer_name,
                    :customer_area,
                    :customer_city_country,
                    CURRENT_DATE,
                    :customer_gender,
                    :customer_type
                )
            """),
            {
                "customer_id": customer_id,
                "customer_name": customer_name.strip(),
                "customer_area": customer_area.strip() or None,
                "customer_city_country": customer_city_country.strip() or None,
                "customer_gender": customer_gender or None,
                "customer_type": customer_type,
            },
        )

        if any([phone_number.strip(), whatsapp_number.strip(), email_address.strip(), preferred_channel]):
            connection.execute(
                text("""
                    INSERT INTO public.customer_contacts (
                        customer_id,
                        phone_number,
                        whatsapp_number,
                        email_address,
                        preferred_channel
                    )
                    VALUES (
                        :customer_id,
                        :phone_number,
                        :whatsapp_number,
                        :email_address,
                        :preferred_channel
                    )
                """),
                {
                    "customer_id": customer_id,
                    "phone_number": phone_number.strip() or None,
                    "whatsapp_number": whatsapp_number.strip() or None,
                    "email_address": email_address.strip() or None,
                    "preferred_channel": preferred_channel or None,
                },
            )

        for channel, label in consent_choices.items():
            db_status = CONSENT_LABEL_TO_DB[label]
            if db_status is None:
                continue

            connection.execute(
                text("""
                    INSERT INTO public.customer_marketing_consent (
                        customer_id,
                        channel,
                        consent_status,
                        consent_source,
                        consent_recorded_at,
                        consent_withdrawn_at
                    )
                    VALUES (
                        :customer_id,
                        :channel,
                        :consent_status,
                        :consent_source,
                        CASE WHEN :consent_status = 'opted_in'
                             THEN CURRENT_TIMESTAMP ELSE NULL END,
                        CASE WHEN :consent_status = 'opted_out'
                             THEN CURRENT_TIMESTAMP ELSE NULL END
                    )
                """),
                {
                    "customer_id": customer_id,
                    "channel": channel,
                    "consent_status": db_status,
                    "consent_source": consent_source.strip(),
                },
            )

    return customer_id


def render_customer_registration():
    st.title(":material/person_add: Customer Registration")
    st.caption(
        "Register a new pharmacy customer and optionally capture contact details "
        "and channel-specific marketing permissions."
    )

    st.info(
        "A customer can be registered without providing a phone number or email. "
        "Marketing consent is separate from registration and must be explicitly recorded."
    )

    with st.form("customer_registration_form", clear_on_submit=False):
        st.subheader(":material/account_circle: 1. Customer information")

        customer_name = st.text_input(
            "Customer name *",
            placeholder="Enter the customer's full name"
        )

        col1, col2 = st.columns(2)
        with col1:
            customer_type = st.selectbox(
                "Customer type *",
                ["Individual", "Corporate"]
            )
            customer_gender = st.selectbox(
                "Gender",
                ["Prefer not to say", "Female", "Male", "Other"]
            )
        with col2:
            customer_area = st.text_input(
                "Area",
                placeholder="e.g. Ikeja, Surulere"
            )
            customer_city_country = st.text_input(
                "City / Country",
                value="Lagos, Nigeria"
            )

        st.divider()
        st.subheader(":material/contacts: 2. Contact information")
        col3, col4 = st.columns(2)
        with col3:
            phone_number = st.text_input(
                "Phone number",
                placeholder="e.g. +234..."
            )
            whatsapp_number = st.text_input(
                "WhatsApp number",
                placeholder="Include country code where possible"
            )
        with col4:
            email_address = st.text_input(
                "Email address",
                placeholder="name@example.com"
            )
            preferred_channel = st.selectbox(
                "Preferred communication channel",
                ["Not specified", "WhatsApp", "SMS", "Email"]
            )

        st.caption(
            "Only enter contact details provided by the customer. "
            "A phone number or email address does not imply marketing consent."
        )

        st.divider()
        st.subheader(":material/verified_user: 3. Marketing permissions")
        st.write(
            "Record a permission only when the customer has explicitly communicated "
            "their choice. Leave each channel as Not given otherwise."
        )

        consent_choices = {}
        consent_columns = st.columns(3)
        for index, channel in enumerate(CHANNELS):
            with consent_columns[index]:
                consent_choices[channel] = st.selectbox(
                    f"{channel} consent",
                    ["Not given", "Opted in", "Opted out"],
                    key=f"registration_consent_{channel.lower()}"
                )

        consent_source = st.text_input(
            "Consent source / evidence reference",
            placeholder="e.g. Signed form, recorded verbal consent, WhatsApp opt-in"
        )

        submitted = st.form_submit_button(
            "Register customer",
            type="primary",
            use_container_width=True
        )

    if submitted:
        if not customer_name.strip():
            st.error("Customer name is required.")
            return

        if preferred_channel != "Not specified":
            if preferred_channel == "WhatsApp" and not whatsapp_number.strip() and not phone_number.strip():
                st.error("Enter a phone or WhatsApp number for the selected preferred channel.")
                return
            if preferred_channel == "SMS" and not phone_number.strip():
                st.error("Enter a phone number for the selected SMS preference.")
                return
            if preferred_channel == "Email" and not email_address.strip():
                st.error("Enter an email address for the selected Email preference.")
                return

        if any(value != "Not given" for value in consent_choices.values()) and not consent_source.strip():
            st.error("Enter the source or evidence reference for the consent decision.")
            return

        if email_address.strip() and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email_address.strip()):
            st.error("Enter a valid email address or leave the field blank.")
            return

        try:
            customer_id = register_customer(
                customer_name=customer_name,
                customer_gender=None if customer_gender == "Prefer not to say" else customer_gender,
                customer_type=customer_type,
                customer_area=customer_area,
                customer_city_country=customer_city_country,
                phone_number=phone_number,
                whatsapp_number=whatsapp_number,
                email_address=email_address,
                preferred_channel=None if preferred_channel == "Not specified" else preferred_channel,
                consent_choices=consent_choices,
                consent_source=consent_source,
            )
            st.success(f"Customer registered successfully. Customer ID: {customer_id}")
            st.info(
                "The new customer is now available in Customer Intelligence and Customer 360. "
                "RFM values will reflect completed purchases as they are recorded."
            )
        except Exception as error:
            st.error(f"Customer registration failed: {error}")
            st.caption(
                "No customer/contact/consent changes were committed. "
                "Check the database constraints and try again."
            )
