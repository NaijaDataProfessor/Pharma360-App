import streamlit as st
from sqlalchemy import text

from config.database import engine


def get_customer_dashboard_data(customer_id: str):
    """Return profile, completed-purchase summary and recent orders."""

    profile_query = text("""
        SELECT
            c.customer_id,
            c.customer_name,
            cc.email_address,
            cc.phone_number,
            cc.whatsapp_number
        FROM public.customers c
        LEFT JOIN public.customer_contacts cc
            ON cc.customer_id = c.customer_id
        WHERE c.customer_id = :customer_id
        LIMIT 1;
    """)

    summary_query = text("""
        SELECT
            COUNT(DISTINCT so.order_id) AS total_orders,
            COALESCE(SUM(so.net_sales_ngn), 0) AS lifetime_spend,
            COALESCE(AVG(so.net_sales_ngn), 0) AS average_order_value,
            MAX(so.order_date) AS last_purchase_date
        FROM public.sales_orders so
        WHERE so.customer_id = :customer_id
          AND LOWER(COALESCE(so.order_status, '')) = 'completed';
    """)

    recent_orders_query = text("""
        SELECT
            so.order_id,
            so.order_date,
            so.sales_channel,
            so.order_status,
            so.total_items_quantity,
            so.net_sales_ngn
        FROM public.sales_orders so
        WHERE so.customer_id = :customer_id
        ORDER BY so.order_date DESC, so.order_id DESC
        LIMIT 5;
    """)

    params = {"customer_id": customer_id}
    with engine.connect() as connection:
        profile = connection.execute(profile_query, params).mappings().one_or_none()
        summary = connection.execute(summary_query, params).mappings().one()
        recent_orders = connection.execute(recent_orders_query, params).mappings().all()

    return (
        dict(profile) if profile else {},
        dict(summary) if summary else {},
        [dict(row) for row in recent_orders],
    )


def _format_naira(value):
    return f"₦{float(value or 0):,.2f}"


def _format_date(value):
    if not value:
        return "—"
    return value.strftime("%d %b %Y") if hasattr(value, "strftime") else str(value)


def render_customer_dashboard(customer_account: dict):
    """Render the authenticated customer's Pharma360 dashboard."""
    customer_id = customer_account["customer_id"]

    st.title(":material/space_dashboard: Your Pharma360 Dashboard")
    st.caption("Your pharmacy account at a glance.")

    try:
        with st.spinner("Loading your customer dashboard..."):
            profile, summary, recent_orders = get_customer_dashboard_data(customer_id)

        if not profile:
            st.error("We could not find your customer profile. Please contact the pharmacy.")
            return

        customer_name = profile.get("customer_name") or "Customer"
        st.subheader(f":material/waving_hand: Welcome back, {customer_name}")
        st.caption(f"Customer ID: {customer_id}")
        st.divider()
        st.subheader(":material/insights: Your purchase summary")

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Completed orders", f"{int(summary.get('total_orders') or 0):,}")
        col2.metric("Lifetime spend", _format_naira(summary.get("lifetime_spend")))
        col3.metric("Average order value", _format_naira(summary.get("average_order_value")))
        col4.metric("Last purchase", _format_date(summary.get("last_purchase_date")))

        st.divider()
        st.subheader(":material/receipt_long: Recent orders")

        if recent_orders:
            display_rows = [{
                "Order ID": order.get("order_id"),
                "Order date": _format_date(order.get("order_date")),
                "Channel": order.get("sales_channel") or "—",
                "Status": order.get("order_status") or "—",
                "Items": int(order.get("total_items_quantity") or 0),
                "Order value": _format_naira(order.get("net_sales_ngn")),
            } for order in recent_orders]

            st.dataframe(display_rows, use_container_width=True, hide_index=True)
        else:
            st.info("You do not have any order history yet. Your purchases will appear here.")

        st.divider()
        st.subheader(":material/account_circle: Your account details")
        detail_col1, detail_col2 = st.columns(2)
        detail_col1.write(
            f"**Email:** {profile.get('email_address') or customer_account.get('email_address') or 'Not recorded'}"
        )
        detail_col2.write(f"**Phone:** {profile.get('phone_number') or 'Not recorded'}")

        if profile.get("whatsapp_number"):
            st.write(f"**WhatsApp:** {profile['whatsapp_number']}")

        st.caption(
            "Use the navigation above to browse products, manage your cart, "
            "place an order, or track existing orders."
        )

    except Exception as error:
        st.error("We could not load your dashboard data.")
        st.caption(f"Technical detail: {error}")
