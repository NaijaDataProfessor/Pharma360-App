import pandas as pd
import streamlit as st
from sqlalchemy import text

from config.database import engine


CHANNELS = ["WhatsApp", "SMS", "Email"]
CONSENT_OPTIONS = {
    "Not given": "not_given",
    "Opted in": "opted_in",
    "Opted out": "opted_out",
}


def search_customers(search_term):
    query = text("""
        SELECT customer_id, customer_name, customer_area,
               customer_city_country
        FROM public.customers
        WHERE customer_id ILIKE :term
           OR customer_name ILIKE :term
        ORDER BY customer_name, customer_id
        LIMIT 100;
    """)
    return pd.read_sql_query(
        query, engine, params={"term": f"%{search_term.strip()}%"}
    )


def get_customer_contact(customer_id):
    query = text("""
        SELECT phone_number, email_address, whatsapp_number,
               preferred_channel
        FROM public.customer_contacts
        WHERE customer_id = :customer_id;
    """)
    with engine.connect() as connection:
        row = connection.execute(
            query, {"customer_id": customer_id}
        ).mappings().first()
    return dict(row) if row else {}


def get_customer_consents(customer_id):
    query = text("""
        SELECT channel, consent_status, consent_source,
               consent_recorded_at, consent_withdrawn_at
        FROM public.customer_marketing_consent
        WHERE customer_id = :customer_id
        ORDER BY channel;
    """)
    with engine.connect() as connection:
        rows = connection.execute(
            query, {"customer_id": customer_id}
        ).mappings().all()
    return pd.DataFrame([dict(row) for row in rows])


def save_customer_contact_and_consent(
    customer_id,
    phone_number,
    email_address,
    whatsapp_number,
    preferred_channel,
    consent_updates,
    consent_source,
):
    contact_query = text("""
        INSERT INTO public.customer_contacts (
            customer_id, phone_number, email_address,
            whatsapp_number, preferred_channel, updated_at
        )
        VALUES (
            :customer_id, :phone_number, :email_address,
            :whatsapp_number, :preferred_channel, CURRENT_TIMESTAMP
        )
        ON CONFLICT (customer_id)
        DO UPDATE SET
            phone_number = EXCLUDED.phone_number,
            email_address = EXCLUDED.email_address,
            whatsapp_number = EXCLUDED.whatsapp_number,
            preferred_channel = EXCLUDED.preferred_channel,
            updated_at = CURRENT_TIMESTAMP;
    """)

    consent_query = text("""
        INSERT INTO public.customer_marketing_consent (
            customer_id, channel, consent_status, consent_source,
            consent_recorded_at, consent_withdrawn_at, updated_at
        )
        VALUES (
            :customer_id, :channel, :status, :source,
            CASE WHEN :status = 'opted_in'
                 THEN CURRENT_TIMESTAMP ELSE NULL END,
            CASE WHEN :status = 'opted_out'
                 THEN CURRENT_TIMESTAMP ELSE NULL END,
            CURRENT_TIMESTAMP
        )
        ON CONFLICT (customer_id, channel)
        DO UPDATE SET
            consent_status = EXCLUDED.consent_status,
            consent_source = EXCLUDED.consent_source,
            consent_recorded_at = CASE
                WHEN EXCLUDED.consent_status = 'opted_in'
                    THEN CURRENT_TIMESTAMP
                ELSE public.customer_marketing_consent.consent_recorded_at
            END,
            consent_withdrawn_at = CASE
                WHEN EXCLUDED.consent_status = 'opted_out'
                    THEN CURRENT_TIMESTAMP
                WHEN EXCLUDED.consent_status = 'opted_in'
                    THEN NULL
                ELSE public.customer_marketing_consent.consent_withdrawn_at
            END,
            updated_at = CURRENT_TIMESTAMP;
    """)

    with engine.begin() as connection:
        connection.execute(contact_query, {
            "customer_id": customer_id,
            "phone_number": phone_number or None,
            "email_address": email_address or None,
            "whatsapp_number": whatsapp_number or None,
            "preferred_channel": preferred_channel or None,
        })

        for channel, status in consent_updates.items():
            # Only create/update a consent row when staff explicitly
            # selects opted-in or opted-out. "Not given" makes no change.
            if status == "not_given":
                continue

            connection.execute(consent_query, {
                "customer_id": customer_id,
                "channel": channel,
                "status": status,
                "source": consent_source.strip() or None,
            })


def render_contact_management():
    st.title(":material/contacts: Contact & Consent Management")
    st.caption(
        "Maintain genuine customer contact details and record "
        "marketing permissions separately for each communication channel."
    )

    st.info(
        "A phone number or email address does not itself mean marketing "
        "consent. Only explicitly recorded opt-ins make a customer eligible."
    )

    search_term = st.text_input(
        "Find an existing customer",
        placeholder="Search by customer name or customer ID"
    )

    if not search_term.strip():
        st.caption("Enter a customer name or ID to begin.")
        return

    try:
        customers = search_customers(search_term)
    except Exception as error:
        st.error(f"Unable to search customers: {error}")
        return

    if customers.empty:
        st.warning("No matching customers found.")
        return

    customer_options = {
        f'{row["customer_name"]} ({row["customer_id"]})':
            row["customer_id"]
        for _, row in customers.iterrows()
    }

    selected_label = st.selectbox(
        "Select customer",
        options=list(customer_options.keys())
    )
    customer_id = customer_options[selected_label]
    customer_row = customers[
        customers["customer_id"] == customer_id
    ].iloc[0]

    st.write(
        f'**Customer ID:** {customer_id}  \n'
        f'**Area:** {customer_row["customer_area"] or "Not recorded"}  \n'
        f'**Location:** {customer_row["customer_city_country"] or "Not recorded"}'
    )

    try:
        existing_contact = get_customer_contact(customer_id)
        existing_consents = get_customer_consents(customer_id)
    except Exception as error:
        st.error(f"Unable to retrieve customer contact details: {error}")
        return

    existing_status = {
        row["channel"]: row["consent_status"]
        for _, row in existing_consents.iterrows()
    }

    st.divider()
    st.subheader(":material/contact_page: 1. Customer Contact Details")

    with st.form(f"contact_form_{customer_id}"):
        phone_number = st.text_input(
            "Phone number (for SMS)",
            value=existing_contact.get("phone_number") or "",
            placeholder="+234..."
        )
        whatsapp_number = st.text_input(
            "WhatsApp number",
            value=existing_contact.get("whatsapp_number") or "",
            placeholder="+234..."
        )
        email_address = st.text_input(
            "Email address",
            value=existing_contact.get("email_address") or "",
            placeholder="customer@example.com"
        )
        preferred_channel = st.selectbox(
            "Preferred communication channel",
            options=["Not specified"] + CHANNELS,
            index=(
                ["Not specified"] + CHANNELS
            ).index(
                existing_contact.get("preferred_channel")
                if existing_contact.get("preferred_channel") in CHANNELS
                else "Not specified"
            )
        )

        st.divider()
        st.subheader(":material/verified_user: 2. Marketing Consent")

        st.caption(
            "Record only the customer's actual choice. Choose 'Not given' "
            "if permission has not been obtained. 'Opted out' records a "
            "withdrawal and prevents campaign eligibility."
        )

        consent_choices = {}
        consent_columns = st.columns(3)

        for index, channel in enumerate(CHANNELS):
            current_status = existing_status.get(channel, "not_given")
            reverse_options = {
                value: label for label, value in CONSENT_OPTIONS.items()
            }
            current_label = reverse_options.get(current_status, "Not given")

            with consent_columns[index]:
                st.markdown(f"**{channel}**")
                chosen_label = st.selectbox(
                    f"{channel} consent",
                    options=list(CONSENT_OPTIONS.keys()),
                    index=list(CONSENT_OPTIONS.keys()).index(current_label),
                    key=f"consent_{customer_id}_{channel}"
                )
                consent_choices[channel] = CONSENT_OPTIONS[chosen_label]

        consent_source = st.text_input(
            "Consent source / evidence reference",
            placeholder=(
                "e.g. signed form, in-store verbal consent logged by staff, "
                "website opt-in record"
            )
        )

        st.caption(
            "For an opt-in, record when and how the customer gave permission. "
            "Keep the underlying evidence according to your pharmacy's "
            "privacy and record-retention procedures."
        )

        submitted = st.form_submit_button(
            "Save Contact & Consent Details",
            type="primary",
            use_container_width=True
        )

    if submitted:
        has_contact = any([
            phone_number.strip(),
            whatsapp_number.strip(),
            email_address.strip()
        ])

        has_consent_change = any(
            status in ("opted_in", "opted_out")
            for status in consent_choices.values()
        )

        if not has_contact and not existing_contact:
            st.error("Enter at least one contact detail before saving.")
        elif has_consent_change and not consent_source.strip():
            st.error(
                "Enter the consent source or evidence reference when "
                "recording an opt-in or opt-out."
            )
        else:
            try:
                save_customer_contact_and_consent(
                    customer_id=customer_id,
                    phone_number=phone_number.strip(),
                    email_address=email_address.strip(),
                    whatsapp_number=whatsapp_number.strip(),
                    preferred_channel=(
                        None if preferred_channel == "Not specified"
                        else preferred_channel
                    ),
                    consent_updates=consent_choices,
                    consent_source=consent_source,
                )
                st.success(
                    f"Contact and consent details saved for {customer_id}."
                )
                st.rerun()
            except Exception as error:
                st.error(f"Unable to save customer details: {error}")
                st.exception(error)

    st.divider()
    st.subheader(":material/fact_check: 3. Current Contact & Consent Record")

    contact_summary = get_customer_contact(customer_id)
    consent_summary = get_customer_consents(customer_id)

    if contact_summary:
        st.dataframe(
            pd.DataFrame([contact_summary]),
            use_container_width=True,
            hide_index=True
        )
    else:
        st.info("No contact details have been recorded for this customer.")

    if consent_summary.empty:
        st.info("No marketing consent has been recorded for this customer.")
    else:
        st.dataframe(
            consent_summary,
            use_container_width=True,
            hide_index=True
        )

    st.caption(
        "Pharma360 | Contact & Consent Management | "
        "Customer information is stored in PostgreSQL."
    )
