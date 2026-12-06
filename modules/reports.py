from datetime import date, timedelta
from io import BytesIO

import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import text

from config.database import engine


FULL_REPORT_ROLES = {"administrator", "pharmacy manager"}
OPERATIONAL_REPORT_ROLES = FULL_REPORT_ROLES | {"staff"}


def _role_key(user):
    return str(user.get("user_role", "")).strip().lower()


def _format_naira(value):
    return f"₦{float(value or 0):,.2f}"


def _load_dataframe(query, params):
    with engine.connect() as connection:
        return pd.read_sql(text(query), connection, params=params)


def _date_filter():
    today = date.today()
    default_start = today - timedelta(days=29)

    selected = st.date_input(
        "Reporting period",
        value=(default_start, today),
        help="The selected start and end dates are both included.",
    )

    if not isinstance(selected, tuple) or len(selected) != 2:
        st.info("Select both a start date and an end date to view reports.")
        return None

    start_date, end_date = selected

    if start_date > end_date:
        st.error("The start date cannot be later than the end date.")
        return None

    return {
        "start_date": start_date,
        "end_exclusive": end_date + timedelta(days=1),
    }


def _load_operational_reports(params):
    status_query = """
        SELECT
            COALESCE(order_status, 'Unspecified') AS order_status,
            COUNT(*) AS total_orders
        FROM public.sales_orders
        WHERE order_date >= :start_date
          AND order_date < :end_exclusive
        GROUP BY COALESCE(order_status, 'Unspecified')
        ORDER BY total_orders DESC
    """

    fulfilment_query = """
        SELECT
            COALESCE(fulfilment_method, 'Not specified') AS fulfilment_method,
            COUNT(*) AS total_orders
        FROM public.sales_orders
        WHERE order_date >= :start_date
          AND order_date < :end_exclusive
        GROUP BY COALESCE(fulfilment_method, 'Not specified')
        ORDER BY total_orders DESC
    """

    collection_query = """
        SELECT
            COALESCE(collection_location, 'Not specified') AS collection_branch,
            COUNT(*) AS total_orders
        FROM public.sales_orders
        WHERE order_date >= :start_date
          AND order_date < :end_exclusive
          AND fulfilment_method = 'Pharmacy Collection'
        GROUP BY COALESCE(collection_location, 'Not specified')
        ORDER BY total_orders DESC
    """

    return (
        _load_dataframe(status_query, params),
        _load_dataframe(fulfilment_query, params),
        _load_dataframe(collection_query, params),
    )


def _render_operational_reports(params):
    st.subheader(":material/assignment: Operational order reporting")
    st.caption(
        "This staff view contains order volumes and fulfilment activity. "
        "It does not display revenue, profit or customer intelligence."
    )

    status_data, fulfilment_data, collection_data = _load_operational_reports(params)

    total_orders = int(status_data["total_orders"].sum()) if not status_data.empty else 0
    pending_orders = (
        int(status_data.loc[
            status_data["order_status"].str.lower() == "pending", "total_orders"
        ].sum())
        if not status_data.empty else 0
    )
    completed_orders = (
        int(status_data.loc[
            status_data["order_status"].str.lower() == "completed", "total_orders"
        ].sum())
        if not status_data.empty else 0
    )
    cancelled_orders = (
        int(status_data.loc[
            status_data["order_status"].str.lower() == "cancelled", "total_orders"
        ].sum())
        if not status_data.empty else 0
    )

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total orders", f"{total_orders:,}")
    col2.metric("Pending", f"{pending_orders:,}")
    col3.metric("Completed", f"{completed_orders:,}")
    col4.metric("Cancelled", f"{cancelled_orders:,}")

    st.divider()
    left, right = st.columns(2)

    with left:
        st.markdown("**Orders by status**")
        if status_data.empty:
            st.info("No orders were found for this reporting period.")
        else:
            fig = px.bar(
                status_data,
                x="order_status",
                y="total_orders",
                labels={"order_status": "Order status", "total_orders": "Orders"},
            )
            st.plotly_chart(fig, use_container_width=True)

    with right:
        st.markdown("**Orders by fulfilment method**")
        if fulfilment_data.empty:
            st.info("No fulfilment records were found for this period.")
        else:
            fig = px.bar(
                fulfilment_data,
                x="fulfilment_method",
                y="total_orders",
                labels={
                    "fulfilment_method": "Fulfilment method",
                    "total_orders": "Orders",
                },
            )
            st.plotly_chart(fig, use_container_width=True)

    st.markdown("**Pharmacy collection activity by branch**")
    if collection_data.empty:
        st.info("No pharmacy collection orders were found for this period.")
    else:
        st.dataframe(collection_data, use_container_width=True, hide_index=True)

    st.markdown("**Order status detail**")
    if not status_data.empty:
        st.dataframe(status_data, use_container_width=True, hide_index=True)


def _load_full_reports(params):
    kpi_query = """
        SELECT
            COUNT(*) AS total_orders,
            COUNT(*) FILTER (WHERE LOWER(order_status) = 'completed')
                AS completed_orders,
            COUNT(*) FILTER (WHERE LOWER(order_status) = 'pending')
                AS pending_orders,
            COUNT(*) FILTER (WHERE LOWER(order_status) = 'cancelled')
                AS cancelled_orders,
            COALESCE(
                SUM(net_sales_ngn) FILTER (WHERE LOWER(order_status) = 'completed'),
                0
            ) AS completed_revenue,
            COUNT(DISTINCT customer_id) FILTER (
                WHERE LOWER(order_status) = 'completed'
            ) AS purchasing_customers,
            COALESCE(
                AVG(net_sales_ngn) FILTER (WHERE LOWER(order_status) = 'completed'),
                0
            ) AS average_order_value
        FROM public.sales_orders
        WHERE order_date >= :start_date
          AND order_date < :end_exclusive
    """

    monthly_query = """
        SELECT
            DATE_TRUNC('month', order_date)::date AS sales_month,
            COALESCE(SUM(net_sales_ngn), 0) AS monthly_revenue
        FROM public.sales_orders
        WHERE LOWER(order_status) = 'completed'
          AND order_date >= :start_date
          AND order_date < :end_exclusive
        GROUP BY DATE_TRUNC('month', order_date)
        ORDER BY sales_month
    """

    channel_query = """
        SELECT
            COALESCE(sales_channel, 'Not specified') AS sales_channel,
            COUNT(*) AS total_orders,
            COALESCE(SUM(net_sales_ngn), 0) AS total_revenue
        FROM public.sales_orders
        WHERE LOWER(order_status) = 'completed'
          AND order_date >= :start_date
          AND order_date < :end_exclusive
        GROUP BY COALESCE(sales_channel, 'Not specified')
        ORDER BY total_revenue DESC
    """

    product_query = """
        SELECT
            soi.product_id,
            COALESCE(soi.product_name, p.product_name) AS product_name,
            COALESCE(p.product_category, 'Uncategorised') AS product_category,
            SUM(soi.quantity) AS units_sold,
            SUM(soi.line_net_sales_ngn) AS product_revenue
        FROM public.sales_order_items soi
        INNER JOIN public.sales_orders so
            ON so.order_id = soi.order_id
        LEFT JOIN public.products p
            ON p.product_id = soi.product_id
        WHERE LOWER(so.order_status) = 'completed'
          AND so.order_date >= :start_date
          AND so.order_date < :end_exclusive
        GROUP BY
            soi.product_id,
            COALESCE(soi.product_name, p.product_name),
            COALESCE(p.product_category, 'Uncategorised')
        ORDER BY product_revenue DESC
        LIMIT 10
    """

    category_query = """
        SELECT
            COALESCE(p.product_category, 'Uncategorised') AS product_category,
            SUM(soi.quantity) AS units_sold,
            SUM(soi.line_net_sales_ngn) AS category_revenue
        FROM public.sales_order_items soi
        INNER JOIN public.sales_orders so
            ON so.order_id = soi.order_id
        LEFT JOIN public.products p
            ON p.product_id = soi.product_id
        WHERE LOWER(so.order_status) = 'completed'
          AND so.order_date >= :start_date
          AND so.order_date < :end_exclusive
        GROUP BY COALESCE(p.product_category, 'Uncategorised')
        ORDER BY category_revenue DESC
    """

    return {
        "kpis": _load_dataframe(kpi_query, params),
        "monthly": _load_dataframe(monthly_query, params),
        "channels": _load_dataframe(channel_query, params),
        "products": _load_dataframe(product_query, params),
        "categories": _load_dataframe(category_query, params),
    }


def _excel_download(reports):
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        reports["channels"].to_excel(writer, sheet_name="Sales Channels", index=False)
        reports["products"].to_excel(writer, sheet_name="Top Products", index=False)
        reports["categories"].to_excel(writer, sheet_name="Categories", index=False)
        reports["monthly"].to_excel(writer, sheet_name="Monthly Revenue", index=False)
    output.seek(0)
    return output.getvalue()


def _render_full_reports(params):
    st.subheader(":material/insights: Executive and business intelligence reports")
    st.caption(
        "Revenue metrics include completed orders only. Pending and cancelled "
        "customer orders are excluded from recognised revenue."
    )

    reports = _load_full_reports(params)
    kpis = reports["kpis"].iloc[0]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Completed revenue", _format_naira(kpis["completed_revenue"]))
    col2.metric("Completed orders", f"{int(kpis['completed_orders']):,}")
    col3.metric("Purchasing customers", f"{int(kpis['purchasing_customers']):,}")
    col4.metric("Average order value", _format_naira(kpis["average_order_value"]))

    col5, col6, col7 = st.columns(3)
    col5.metric("All orders", f"{int(kpis['total_orders']):,}")
    col6.metric("Pending orders", f"{int(kpis['pending_orders']):,}")
    col7.metric("Cancelled orders", f"{int(kpis['cancelled_orders']):,}")

    st.divider()
    st.subheader(":material/trending_up: Revenue performance")

    monthly = reports["monthly"]
    if monthly.empty:
        st.info("No completed sales were found for this reporting period.")
    else:
        fig = px.line(
            monthly,
            x="sales_month",
            y="monthly_revenue",
            markers=True,
            labels={
                "sales_month": "Month",
                "monthly_revenue": "Revenue (NGN)",
            },
            title="Monthly completed revenue",
        )
        fig.update_layout(yaxis_tickprefix="₦", yaxis_tickformat=",.0f")
        st.plotly_chart(fig, use_container_width=True)

    left, right = st.columns(2)

    with left:
        st.markdown("**Revenue by sales channel**")
        channels = reports["channels"]
        if channels.empty:
            st.info("No completed sales channel data is available.")
        else:
            fig = px.bar(
                channels,
                x="sales_channel",
                y="total_revenue",
                labels={
                    "sales_channel": "Sales channel",
                    "total_revenue": "Revenue (NGN)",
                },
            )
            fig.update_layout(yaxis_tickprefix="₦", yaxis_tickformat=",.0f")
            st.plotly_chart(fig, use_container_width=True)

    with right:
        st.markdown("**Revenue by product category**")
        categories = reports["categories"]
        if categories.empty:
            st.info("No completed product category data is available.")
        else:
            fig = px.pie(
                categories,
                names="product_category",
                values="category_revenue",
                hole=0.45,
            )
            st.plotly_chart(fig, use_container_width=True)

    st.subheader(":material/medication: Top 10 products by completed revenue")
    products = reports["products"].copy()
    if products.empty:
        st.info("No completed product sales were found for this period.")
    else:
        display_products = products.copy()
        display_products["product_revenue"] = display_products[
            "product_revenue"
        ].apply(_format_naira)
        st.dataframe(display_products, use_container_width=True, hide_index=True)

    st.subheader(":material/download: Report exports")
    export_col1, export_col2 = st.columns(2)

    with export_col1:
        st.download_button(
            "Download Excel report",
            data=_excel_download(reports),
            file_name="pharma360_business_reports.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

    with export_col2:
        csv_data = products.to_csv(index=False).encode("utf-8")
        st.download_button(
            "Download product report (CSV)",
            data=csv_data,
            file_name="pharma360_top_products.csv",
            mime="text/csv",
            use_container_width=True,
        )


def render_reports(current_user):
    """
    Role-aware reporting entry point.

    Administrator and Pharmacy Manager: full business reports.
    Staff: operational reports only.
    """
    role = _role_key(current_user)

    if role not in OPERATIONAL_REPORT_ROLES:
        st.error("You do not have permission to access reporting.")
        st.stop()

    st.title(":material/description: Pharma360 Reports")
    st.caption(f"Reporting access: {current_user.get('user_role', 'Unknown role')}")

    date_params = _date_filter()
    if date_params is None:
        return

    try:
        if role in FULL_REPORT_ROLES:
            _render_full_reports(date_params)
        else:
            _render_operational_reports(date_params)
    except Exception as exc:
        st.error("Unable to load the reports from PostgreSQL.")
        st.exception(exc)
