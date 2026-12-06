import pandas as pd
import streamlit as st
import plotly.express as px
from sqlalchemy import text

from config.database import engine


# =========================================================
# DATA ACCESS
# =========================================================

def get_sales_kpis(start_date, end_date):
    query = text("""
        SELECT
            COALESCE(SUM(net_sales_ngn), 0) AS total_revenue,
            COUNT(*) AS total_orders,
            COUNT(DISTINCT customer_id) AS purchasing_customers,
            COALESCE(SUM(net_sales_ngn) / NULLIF(COUNT(*), 0), 0)
                AS average_order_value
        FROM public.sales_orders
        WHERE LOWER(order_status) = 'completed'
          AND order_date >= :start_date
          AND order_date < (CAST(:end_date AS date) + INTERVAL '1 day');
    """)
    return pd.read_sql_query(
        query, engine,
        params={"start_date": start_date, "end_date": end_date}
    )


def get_sales_trend(start_date, end_date, granularity="month"):
    date_expression = {
        "day": "DATE_TRUNC('day', order_date)",
        "month": "DATE_TRUNC('month', order_date)",
        "year": "DATE_TRUNC('year', order_date)"
    }.get(granularity, "DATE_TRUNC('month', order_date)")

    query = text(f"""
        SELECT
            {date_expression} AS sales_period,
            SUM(net_sales_ngn) AS revenue,
            COUNT(*) AS total_orders
        FROM public.sales_orders
        WHERE LOWER(order_status) = 'completed'
          AND order_date >= :start_date
          AND order_date < (CAST(:end_date AS date) + INTERVAL '1 day')
        GROUP BY 1
        ORDER BY 1;
    """)
    return pd.read_sql_query(
        query, engine,
        params={"start_date": start_date, "end_date": end_date}
    )


def get_channel_performance(start_date, end_date):
    query = text("""
        SELECT
            sales_channel,
            COUNT(*) AS total_orders,
            COUNT(DISTINCT customer_id) AS purchasing_customers,
            SUM(net_sales_ngn) AS total_revenue,
            AVG(net_sales_ngn) AS average_order_value
        FROM public.sales_orders
        WHERE LOWER(order_status) = 'completed'
          AND order_date >= :start_date
          AND order_date < (CAST(:end_date AS date) + INTERVAL '1 day')
        GROUP BY sales_channel
        ORDER BY total_revenue DESC;
    """)
    return pd.read_sql_query(
        query, engine,
        params={"start_date": start_date, "end_date": end_date}
    )


def get_product_performance(start_date, end_date, limit=15):
    query = text("""
        SELECT
            soi.product_id,
            COALESCE(p.product_name, soi.product_name) AS product_name,
            p.product_category,
            SUM(soi.quantity) AS units_sold,
            SUM(soi.line_net_sales_ngn) AS total_revenue,
            COUNT(DISTINCT so.order_id) AS order_count
        FROM public.sales_order_items soi
        INNER JOIN public.sales_orders so
            ON soi.order_id = so.order_id
        LEFT JOIN public.products p
            ON soi.product_id = p.product_id
        WHERE LOWER(so.order_status) = 'completed'
          AND so.order_date >= :start_date
          AND so.order_date < (CAST(:end_date AS date) + INTERVAL '1 day')
        GROUP BY
            soi.product_id,
            COALESCE(p.product_name, soi.product_name),
            p.product_category
        ORDER BY total_revenue DESC
        LIMIT :limit;
    """)
    return pd.read_sql_query(
        query, engine,
        params={
            "start_date": start_date,
            "end_date": end_date,
            "limit": limit
        }
    )


def get_category_performance(start_date, end_date):
    query = text("""
        SELECT
            COALESCE(p.product_category, 'Unclassified') AS product_category,
            SUM(soi.quantity) AS units_sold,
            SUM(soi.line_net_sales_ngn) AS total_revenue,
            COUNT(DISTINCT so.order_id) AS order_count
        FROM public.sales_order_items soi
        INNER JOIN public.sales_orders so
            ON soi.order_id = so.order_id
        LEFT JOIN public.products p
            ON soi.product_id = p.product_id
        WHERE LOWER(so.order_status) = 'completed'
          AND so.order_date >= :start_date
          AND so.order_date < (CAST(:end_date AS date) + INTERVAL '1 day')
        GROUP BY 1
        ORDER BY total_revenue DESC;
    """)
    return pd.read_sql_query(
        query, engine,
        params={"start_date": start_date, "end_date": end_date}
    )


# =========================================================
# PRESENTATION
# =========================================================

def format_naira(value):
    return f"₦{float(value or 0):,.2f}"


def render_sales_analytics():
    st.title(":material/query_stats: Sales Analytics")
    st.caption(
        "Analyse pharmacy revenue, order activity, sales channels "
        "and product performance."
    )

    try:
        date_bounds = pd.read_sql_query("""
            SELECT
                MIN(order_date)::date AS min_date,
                MAX(order_date)::date AS max_date
            FROM public.sales_orders
            WHERE LOWER(order_status) = 'completed';
        """, engine)

        if date_bounds.empty or pd.isna(date_bounds.iloc[0]["min_date"]):
            st.warning("No completed sales transactions were found.")
            return

        min_date = date_bounds.iloc[0]["min_date"]
        max_date = date_bounds.iloc[0]["max_date"]

        date_col, granularity_col = st.columns([2, 1])

        with date_col:
            selected_dates = st.date_input(
                "Sales reporting period",
                value=(min_date, max_date),
                min_value=min_date,
                max_value=max_date
            )

        with granularity_col:
            granularity_label = st.selectbox(
                "Revenue trend interval",
                ["Monthly", "Daily", "Yearly"],
                index=0
            )

        if not isinstance(selected_dates, (tuple, list)) or len(selected_dates) != 2:
            st.info("Select both a start date and an end date.")
            return

        start_date, end_date = selected_dates

        if start_date > end_date:
            st.error("The start date cannot be later than the end date.")
            return

        granularity = {
            "Daily": "day",
            "Monthly": "month",
            "Yearly": "year"
        }[granularity_label]

        with st.spinner("Loading sales analytics from PostgreSQL..."):
            kpis = get_sales_kpis(start_date, end_date)
            trend = get_sales_trend(start_date, end_date, granularity)
            channels = get_channel_performance(start_date, end_date)
            products = get_product_performance(start_date, end_date)
            categories = get_category_performance(start_date, end_date)

        if kpis.empty:
            st.warning("No sales data is available for this reporting period.")
            return

        kpi = kpis.iloc[0]

        st.divider()
        st.subheader(":material/insights: Sales Performance")

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Total Revenue", format_naira(kpi["total_revenue"]))
        col2.metric("Completed Orders", f'{int(kpi["total_orders"]):,}')
        col3.metric(
            "Purchasing Customers",
            f'{int(kpi["purchasing_customers"]):,}'
        )
        col4.metric(
            "Average Order Value",
            format_naira(kpi["average_order_value"])
        )

        st.caption(
            f"Reporting period: {start_date:%d %b %Y} – "
            f"{end_date:%d %b %Y}. Revenue includes completed orders only."
        )

        st.divider()
        st.subheader(":material/trending_up: Revenue Trend")

        if not trend.empty:
            trend["sales_period"] = pd.to_datetime(trend["sales_period"])
            trend_chart = px.line(
                trend,
                x="sales_period",
                y="revenue",
                markers=True,
                title=f"{granularity_label} Revenue",
                labels={
                    "sales_period": "Sales Period",
                    "revenue": "Revenue (₦)"
                }
            )
            trend_chart.update_traces(
                line=dict(color="#168B78", width=3),
                marker=dict(size=7)
            )
            trend_chart.update_layout(
                yaxis_tickprefix="₦",
                yaxis_tickformat=",.0f",
                hovermode="x unified"
            )
            st.plotly_chart(trend_chart, use_container_width=True)
        else:
            st.info("No revenue trend data is available for this period.")

        st.divider()
        st.subheader(":material/storefront: Sales Channel Performance")

        channel_col, channel_table_col = st.columns([1.2, 1])

        with channel_col:
            if not channels.empty:
                channel_chart = px.bar(
                    channels,
                    x="sales_channel",
                    y="total_revenue",
                    color="sales_channel",
                    title="Revenue by Sales Channel",
                    labels={
                        "sales_channel": "Sales Channel",
                        "total_revenue": "Revenue (₦)"
                    },
                    color_discrete_sequence=["#168B78", "#E69A35"]
                )
                channel_chart.update_layout(
                    yaxis_tickprefix="₦",
                    yaxis_tickformat=",.0f",
                    showlegend=False
                )
                st.plotly_chart(channel_chart, use_container_width=True)
            else:
                st.info("No channel data is available.")

        with channel_table_col:
            if not channels.empty:
                channel_display = channels.copy()
                channel_display["total_revenue"] = (
                    channel_display["total_revenue"].apply(format_naira)
                )
                channel_display["average_order_value"] = (
                    channel_display["average_order_value"].apply(format_naira)
                )
                st.dataframe(
                    channel_display,
                    use_container_width=True,
                    hide_index=True
                )

        st.divider()
        st.subheader(":material/category: Product Category Performance")

        if not categories.empty:
            category_chart = px.bar(
                categories.sort_values("total_revenue", ascending=True),
                x="total_revenue",
                y="product_category",
                orientation="h",
                title="Revenue by Product Category",
                labels={
                    "total_revenue": "Revenue (₦)",
                    "product_category": "Product Category"
                },
                color="total_revenue",
                color_continuous_scale=["#B8E3DC", "#168B78"]
            )
            category_chart.update_layout(
                xaxis_tickprefix="₦",
                xaxis_tickformat=",.0f",
                coloraxis_showscale=False
            )
            st.plotly_chart(category_chart, use_container_width=True)

            category_display = categories.copy()
            category_display["total_revenue"] = (
                category_display["total_revenue"].apply(format_naira)
            )
            st.dataframe(
                category_display,
                use_container_width=True,
                hide_index=True
            )
        else:
            st.info("No product category data is available.")

        st.divider()
        st.subheader(":material/medication: Top Products by Revenue")

        if not products.empty:
            product_display = products.copy()
            product_display["total_revenue"] = (
                product_display["total_revenue"].apply(format_naira)
            )
            product_display["units_sold"] = (
                product_display["units_sold"].apply(
                    lambda value: f"{int(value):,}"
                )
            )
            st.dataframe(
                product_display,
                use_container_width=True,
                hide_index=True
            )
            product_export = products.copy()
            product_export.insert(
                0,
                "Revenue trend interval",
                granularity_label,
            )
            product_export.insert(
                1,
                "Reporting period start",
                start_date.isoformat(),
            )
            product_export.insert(
                2,
                "Reporting period end",
                end_date.isoformat(),
            )
            st.download_button(
                "Download Product Performance",
                data=product_export.to_csv(index=False).encode("utf-8"),
                file_name=(
                    f"sales_product_performance_{granularity_label.lower()}_"
                    f"{start_date:%Y%m%d}_{end_date:%Y%m%d}.csv"
                ),
                mime="text/csv"
            )
        else:
            st.info("No product sales are available for this period.")

        st.divider()
        st.success("Sales analytics data successfully retrieved from PostgreSQL.")
        st.caption(
            "Pharma360 | Sales Analytics | Source: PostgreSQL | "
            "Completed transactions only"
        )

    except Exception as error:
        st.error(f"Unable to load Sales Analytics: {error}")
        st.exception(error)
