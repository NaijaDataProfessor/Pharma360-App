import pandas as pd
import streamlit as st
import plotly.express as px
from sqlalchemy import text
from config.database import engine


# ---------------------------------------------------------------------
# Data access
# ---------------------------------------------------------------------

def _read_sql(query, params=None):
    return pd.read_sql(text(query), engine, params=params or {})


def search_customer_list(search_term=""):
    query = """
        SELECT customer_id, customer_name, customer_area,
               customer_city_country, registration_date,
               customer_gender, customer_type
        FROM public.customers
        WHERE (
            CAST(:search_term AS text) = ''
            OR customer_id ILIKE :pattern
            OR customer_name ILIKE :pattern
        )
        ORDER BY customer_name
        LIMIT 500
    """
    return _read_sql(
        query,
        {"search_term": search_term.strip(), "pattern": f"%{search_term.strip()}%"}
    )


def get_customer_rfm(customer_id):
    # The RFM view is the same source already used by Customer Intelligence.
    query = """
        SELECT *
        FROM public.vw_customer_segments
        WHERE customer_id = :customer_id
        LIMIT 1
    """
    result = _read_sql(query, {"customer_id": customer_id})
    return result.iloc[0].to_dict() if not result.empty else {}


def get_customer_purchase_summary(customer_id):
    query = """
        SELECT
            COUNT(DISTINCT so.order_id) AS total_orders,
            COALESCE(SUM(so.net_sales_ngn), 0) AS lifetime_revenue_ngn,
            COALESCE(AVG(so.net_sales_ngn), 0) AS average_order_value_ngn,
            MAX(so.order_date) AS last_purchase_date,
            MIN(so.order_date) AS first_purchase_date,
            COUNT(DISTINCT so.sales_channel) AS channels_used
        FROM public.sales_orders so
        WHERE so.customer_id = :customer_id
          AND LOWER(COALESCE(so.order_status, '')) = 'completed'
    """
    df = _read_sql(query, {"customer_id": customer_id})
    return df.iloc[0].to_dict() if not df.empty else {}


def get_customer_channel_mix(customer_id):
    query = """
        SELECT
            so.sales_channel,
            COUNT(DISTINCT so.order_id) AS order_count,
            COALESCE(SUM(so.net_sales_ngn), 0) AS revenue_ngn
        FROM public.sales_orders so
        WHERE so.customer_id = :customer_id
          AND LOWER(COALESCE(so.order_status, '')) = 'completed'
        GROUP BY so.sales_channel
        ORDER BY revenue_ngn DESC
    """
    return _read_sql(query, {"customer_id": customer_id})


def get_customer_order_history(customer_id):
    query = """
        SELECT
            so.order_id,
            so.order_date,
            so.sales_channel,
            so.order_status,
            so.total_items_quantity,
            so.gross_sales_ngn,
            so.discount_ngn,
            so.net_sales_ngn,
            so.payment_method
        FROM public.sales_orders so
        WHERE so.customer_id = :customer_id
          AND LOWER(COALESCE(so.order_status, '')) = 'completed'
        ORDER BY so.order_date DESC, so.order_id DESC
        LIMIT 100
    """
    return _read_sql(query, {"customer_id": customer_id})


def get_customer_top_products(customer_id):
    query = """
        SELECT
            COALESCE(soi.product_name, p.product_name, 'Unknown product') AS product_name,
            COALESCE(p.product_category, 'Uncategorised') AS product_category,
            SUM(soi.quantity) AS units_purchased,
            SUM(soi.line_net_sales_ngn) AS revenue_ngn
        FROM public.sales_orders so
        JOIN public.sales_order_items soi ON soi.order_id = so.order_id
        LEFT JOIN public.products p ON p.product_id = soi.product_id
        WHERE so.customer_id = :customer_id
          AND LOWER(COALESCE(so.order_status, '')) = 'completed'
        GROUP BY 1, 2
        ORDER BY units_purchased DESC, revenue_ngn DESC
        LIMIT 10
    """
    return _read_sql(query, {"customer_id": customer_id})


def get_customer_contact_and_consent(customer_id):
    contact_query = """
        SELECT phone_number, whatsapp_number, email_address, preferred_channel
        FROM public.customer_contacts
        WHERE customer_id = :customer_id
        LIMIT 1
    """
    consent_query = """
        SELECT channel, consent_status, consent_source,
               consent_recorded_at, consent_withdrawn_at
        FROM public.customer_marketing_consent
        WHERE customer_id = :customer_id
        ORDER BY channel
    """
    contact = _read_sql(contact_query, {"customer_id": customer_id})
    consents = _read_sql(consent_query, {"customer_id": customer_id})
    return (contact.iloc[0].to_dict() if not contact.empty else {}), consents


def get_customer_campaign_activity(customer_id):
    query = """
        SELECT
            c.campaign_name,
            c.channel,
            c.campaign_objective,
            cr.recipient_status,
            cr.sent_at,
            cr.delivered_at,
            cr.responded_at,
            cr.converted_at,
            cr.conversion_revenue_ngn
        FROM public.campaign_recipients cr
        LEFT JOIN public.campaigns c ON c.campaign_id = cr.campaign_id
        WHERE cr.customer_id = :customer_id
        ORDER BY cr.created_at DESC
        LIMIT 100
    """
    return _read_sql(query, {"customer_id": customer_id})


def get_customer_campaign_event_summary(customer_id):
    query = """
        SELECT
            ce.event_type,
            COUNT(*) AS event_count,
            MAX(ce.event_timestamp) AS latest_event
        FROM public.campaign_events ce
        JOIN public.campaign_recipients cr
          ON cr.recipient_id = ce.recipient_id
        WHERE cr.customer_id = :customer_id
        GROUP BY ce.event_type
        ORDER BY event_count DESC
    """
    return _read_sql(query, {"customer_id": customer_id})


# ---------------------------------------------------------------------
# Presentation helpers
# ---------------------------------------------------------------------

def _first_value(record, candidates, default="—"):
    for key in candidates:
        value = record.get(key)
        if value is not None and not pd.isna(value):
            return value
    return default


def _format_currency(value):
    try:
        return f"₦{float(value):,.2f}"
    except (TypeError, ValueError):
        return "₦0.00"


def _format_date(value):
    if value is None or pd.isna(value):
        return "No completed purchase"
    return pd.to_datetime(value).strftime("%d %b %Y")


def _display_rfm_value(rfm, candidates, default="—"):
    value = _first_value(rfm, candidates, default)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


# ---------------------------------------------------------------------
# Customer 360 page
# ---------------------------------------------------------------------

def render_customer_360():
    st.title(":material/person_search: Customer 360")
    st.caption(
        "A unified view of customer identity, purchasing behaviour, "
        "RFM intelligence, contact permissions and campaign engagement."
    )

    search = st.text_input(
        "Search customer",
        placeholder="Enter customer ID or customer name"
    )
    customers = search_customer_list(search)

    if customers.empty:
        st.info("No customers matched your search.")
        return

    options = {
        f"{row.customer_name}  |  {row.customer_id}": row.customer_id
        for row in customers.itertuples(index=False)
    }
    selected_label = st.selectbox("Select a customer", list(options.keys()))
    customer_id = options[selected_label]

    selected = customers.loc[customers["customer_id"] == customer_id].iloc[0]
    rfm = get_customer_rfm(customer_id)
    summary = get_customer_purchase_summary(customer_id)
    channel_mix = get_customer_channel_mix(customer_id)
    orders = get_customer_order_history(customer_id)
    products = get_customer_top_products(customer_id)
    contact, consents = get_customer_contact_and_consent(customer_id)
    campaigns = get_customer_campaign_activity(customer_id)
    events = get_customer_campaign_event_summary(customer_id)

    st.divider()
    left, right = st.columns([2, 1])
    with left:
        st.subheader(str(selected["customer_name"]))
        st.write(f"**Customer ID:** {customer_id}")
        st.write(
            f"**Location:** {selected.get('customer_area') or '—'}, "
            f"{selected.get('customer_city_country') or '—'}"
        )
        st.write(f"**Registration date:** {_format_date(selected.get('registration_date'))}")
        st.write(
            f"**Customer type:** {selected.get('customer_type') or '—'}  "
            f" | **Gender:** {selected.get('customer_gender') or '—'}"
        )
    with right:
        segment = _first_value(
            rfm, ["customer_segment", "segment", "segment_name"], "Not classified"
        )
        st.metric("Customer segment", str(segment))

    st.subheader(":material/insights: Customer performance")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Lifetime revenue", _format_currency(summary.get("lifetime_revenue_ngn", 0)))
    c2.metric("Completed orders", f"{int(summary.get('total_orders') or 0):,}")
    c3.metric("Average order value", _format_currency(summary.get("average_order_value_ngn", 0)))
    c4.metric("Last purchase", _format_date(summary.get("last_purchase_date")))

    overview_tab, rfm_tab, purchase_tab, products_tab, contact_tab, campaign_tab = st.tabs([
        "Overview",
        "RFM Intelligence",
        "Purchase History",
        "Product Preferences",
        "Contact & Consent",
        "Campaign Engagement"
    ])

    with overview_tab:
        st.markdown("#### Purchasing channel mix")
        if channel_mix.empty:
            st.info("No completed purchase records are available for this customer.")
        else:
            chart = px.bar(
                channel_mix,
                x="sales_channel",
                y="revenue_ngn",
                text_auto=".2s",
                labels={"sales_channel": "Sales channel", "revenue_ngn": "Revenue (NGN)"}
            )
            st.plotly_chart(chart, use_container_width=True)
            st.dataframe(channel_mix, use_container_width=True, hide_index=True)

        st.markdown("#### Customer timeline")
        st.write(f"**First completed purchase:** {_format_date(summary.get('first_purchase_date'))}")
        st.write(f"**Most recent completed purchase:** {_format_date(summary.get('last_purchase_date'))}")
        st.write(f"**Channels used:** {int(summary.get('channels_used') or 0)}")

    with rfm_tab:
        st.markdown("#### RFM metrics")
        r1, r2, r3 = st.columns(3)
        r1.metric("Recency (days)", _display_rfm_value(rfm, ["recency_days", "recency"]))
        r2.metric("Purchase frequency", _display_rfm_value(rfm, ["frequency", "frequency_score_value"]))
        r3.metric("Monetary value", _format_currency(
            _first_value(rfm, ["monetary", "monetary_value", "monetary_value_ngn"], 0)
        ))

        st.markdown("#### RFM scores")
        s1, s2, s3 = st.columns(3)
        s1.metric("R score", _display_rfm_value(rfm, ["r_score", "recency_score"]))
        s2.metric("F score", _display_rfm_value(rfm, ["f_score", "frequency_score"]))
        s3.metric("M score", _display_rfm_value(rfm, ["m_score", "monetary_score"]))
        st.caption("RFM values are read from the existing customer segmentation view.")

    with purchase_tab:
        st.markdown("#### Recent completed orders")
        if orders.empty:
            st.info("No completed orders found for this customer.")
        else:
            st.dataframe(orders, use_container_width=True, hide_index=True)

    with products_tab:
        st.markdown("#### Most purchased products")
        if products.empty:
            st.info("No product-level purchase records found.")
        else:
            st.dataframe(products, use_container_width=True, hide_index=True)
            category_summary = (
                products.groupby("product_category", as_index=False)["revenue_ngn"]
                .sum()
                .sort_values("revenue_ngn", ascending=False)
            )
            chart = px.bar(
                category_summary,
                x="product_category",
                y="revenue_ngn",
                labels={"product_category": "Product category", "revenue_ngn": "Revenue (NGN)"}
            )
            st.plotly_chart(chart, use_container_width=True)

    with contact_tab:
        st.markdown("#### Contact information")
        if contact:
            st.write(f"**Phone:** {contact.get('phone_number') or '—'}")
            st.write(f"**WhatsApp:** {contact.get('whatsapp_number') or '—'}")
            st.write(f"**Email:** {contact.get('email_address') or '—'}")
            st.write(f"**Preferred channel:** {contact.get('preferred_channel') or '—'}")
        else:
            st.info("No contact details have been recorded.")

        st.markdown("#### Marketing permissions")
        if consents.empty:
            st.info("No channel-specific marketing consent has been recorded.")
        else:
            st.dataframe(consents, use_container_width=True, hide_index=True)
        st.caption(
            "A contact detail does not itself constitute marketing consent. "
            "Only channel-specific opted-in records should be treated as eligible."
        )

    with campaign_tab:
        st.markdown("#### Campaign history")
        if campaigns.empty:
            st.info("No campaign recipient records found for this customer.")
        else:
            st.dataframe(campaigns, use_container_width=True, hide_index=True)

        st.markdown("#### Engagement event summary")
        if events.empty:
            st.info("No campaign engagement events have been recorded.")
        else:
            st.dataframe(events, use_container_width=True, hide_index=True)
