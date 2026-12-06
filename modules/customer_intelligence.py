
from datetime import date

import streamlit as st
import pandas as pd
import plotly.express as px
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from config.database import engine


# --------------------------------------------------
# DATA FUNCTIONS
# --------------------------------------------------

def get_customer_directory():
    query = """
        SELECT
            v.customer_id,
            v.customer_name,
            c.customer_area,
            c.customer_city_country,
            v.last_purchase_date,
            v.recency,
            v.frequency,
            v.monetary,
            v.rfm_score,
            v.customer_segment
        FROM public.vw_customer_segments v
        LEFT JOIN public.customers c
            ON v.customer_id = c.customer_id
        ORDER BY v.customer_name;
    """
    return pd.read_sql_query(query, engine)


def get_customer_profile(customer_id):
    query = text("""
        SELECT
            v.*,
            c.customer_area,
            c.customer_city_country,
            c.registration_date,
            c.customer_gender,
            c.customer_type
        FROM public.vw_customer_segments v
        LEFT JOIN public.customers c
            ON v.customer_id = c.customer_id
        WHERE v.customer_id = :customer_id;
    """)

    with engine.connect() as connection:
        result = connection.execute(
            query,
            {"customer_id": customer_id}
        )
        return pd.DataFrame(result.mappings().all())


def get_customer_orders(customer_id):
    query = text("""
        SELECT
            order_id,
            order_date,
            sales_channel,
            net_sales_ngn,
            order_status
        FROM public.sales_orders
        WHERE customer_id = :customer_id
        ORDER BY order_date DESC;
    """)

    with engine.connect() as connection:
        result = connection.execute(
            query,
            {"customer_id": customer_id}
        )
        return pd.DataFrame(result.mappings().all())


def get_segment_summary():
    query = """
        SELECT
            customer_segment,
            COUNT(*) AS total_customers,
            SUM(monetary) AS total_revenue,
            AVG(monetary) AS average_customer_value,
            AVG(frequency) AS average_frequency
        FROM public.vw_customer_segments
        GROUP BY customer_segment
        ORDER BY total_customers DESC;
    """
    return pd.read_sql_query(query, engine)


def get_customer_rfm_snapshot_bounds():
    query = text("""
        SELECT
            MIN(order_date)::date AS min_date,
            MAX(order_date)::date AS max_date
        FROM public.sales_orders
        WHERE LOWER(TRIM(COALESCE(order_status, ''))) = 'completed';
    """)
    with engine.connect() as connection:
        return connection.execute(query).mappings().one()


def get_customer_rfm_snapshots(start_date, end_date, interval):
    period_steps = {
        "Weekly": "1 week",
        "Monthly": "1 month",
        "Quarterly": "3 months",
    }
    if interval not in period_steps:
        raise ValueError(
            "Purchase trend interval must be Weekly, Monthly, or Quarterly."
        )

    query = text("""
        WITH parameters AS (
            SELECT
                CAST(:start_date AS date) AS range_start,
                CAST(:end_date AS date) AS range_end,
                CAST(:period_step AS interval) AS period_step,
                CAST(:interval AS text) AS interval_name
        ),
        period_bounds AS (
            SELECT
                CASE interval_name
                    WHEN 'Weekly' THEN
                        DATE_TRUNC('week', range_start)
                    WHEN 'Monthly' THEN
                        DATE_TRUNC('month', range_start)
                    WHEN 'Quarterly' THEN
                        DATE_TRUNC('quarter', range_start)
                END AS first_period_start,
                interval_name,
                range_start,
                range_end,
                period_step
            FROM parameters
        ),
        generated_period_ends AS (
            SELECT
                CASE period_bounds.interval_name
                    WHEN 'Weekly' THEN
                        (generated_period.period_start + INTERVAL '6 days')::date
                    WHEN 'Monthly' THEN
                        (
                            generated_period.period_start
                            + INTERVAL '1 month'
                            - INTERVAL '1 day'
                        )::date
                    WHEN 'Quarterly' THEN
                        (
                            generated_period.period_start
                            + INTERVAL '3 months'
                            - INTERVAL '1 day'
                        )::date
                END AS period_end,
                period_bounds.range_start,
                period_bounds.range_end
            FROM period_bounds
            CROSS JOIN LATERAL GENERATE_SERIES(
                period_bounds.first_period_start::timestamp,
                period_bounds.range_end::timestamp,
                period_bounds.period_step
            ) AS generated_period(period_start)
        ),
        periods AS (
            SELECT period_end
            FROM generated_period_ends
            WHERE period_end >= range_start
              AND period_end <= range_end
        ),
        customer_metrics AS (
            SELECT
                periods.period_end,
                customers.customer_id,
                MAX(sales_orders.order_date)::date AS last_purchase_date,
                periods.period_end - MAX(sales_orders.order_date)::date
                    AS recency,
                COUNT(DISTINCT sales_orders.order_id) AS frequency,
                COALESCE(SUM(sales_orders.net_sales_ngn), 0) AS monetary
            FROM periods
            CROSS JOIN public.customers customers
            LEFT JOIN public.sales_orders sales_orders
                ON sales_orders.customer_id = customers.customer_id
               AND LOWER(TRIM(COALESCE(sales_orders.order_status, '')))
                    = 'completed'
               AND sales_orders.order_date
                    > periods.period_end - INTERVAL '12 months'
               AND sales_orders.order_date <= periods.period_end
            WHERE customers.registration_date IS NULL
               OR customers.registration_date::date <= periods.period_end
            GROUP BY periods.period_end, customers.customer_id
        ),
        active_customer_scores AS (
            SELECT
                period_end,
                customer_id,
                11 - NTILE(10) OVER (
                    PARTITION BY period_end
                    ORDER BY recency ASC, customer_id
                ) AS r_score,
                NTILE(10) OVER (
                    PARTITION BY period_end
                    ORDER BY frequency ASC, customer_id
                ) AS f_score,
                NTILE(10) OVER (
                    PARTITION BY period_end
                    ORDER BY monetary ASC, customer_id
                ) AS m_score
            FROM customer_metrics
            WHERE last_purchase_date IS NOT NULL
        ),
        customer_segments AS (
            SELECT
                customer_metrics.period_end,
                customer_metrics.customer_id,
                customer_metrics.frequency,
                customer_metrics.monetary,
                CASE
                    WHEN customer_metrics.last_purchase_date IS NULL
                      OR customer_metrics.recency > 180
                        THEN 'Inactive & Lost Customers'
                    WHEN active_customer_scores.r_score >= 8
                     AND active_customer_scores.f_score >= 8
                     AND active_customer_scores.m_score >= 8
                        THEN 'VIP & Priority Customers'
                    WHEN active_customer_scores.r_score >= 6
                     AND active_customer_scores.f_score >= 6
                        THEN 'Regular & Loyal Customers'
                    ELSE 'Refill & Retention Watchlist'
                END AS customer_segment
            FROM customer_metrics
            LEFT JOIN active_customer_scores
                ON active_customer_scores.period_end =
                    customer_metrics.period_end
               AND active_customer_scores.customer_id =
                    customer_metrics.customer_id
        )
        SELECT
            period_end,
            customer_segment,
            COUNT(*) AS total_customers,
            SUM(monetary) AS rolling_12_month_revenue,
            AVG(frequency) AS average_frequency,
            AVG(monetary) AS average_customer_value
        FROM customer_segments
        GROUP BY period_end, customer_segment
        ORDER BY period_end, customer_segment;
    """)
    return pd.read_sql_query(
        query,
        engine,
        params={
            "start_date": start_date,
            "end_date": end_date,
            "period_step": period_steps[interval],
            "interval": interval,
        },
    )


def _default_rfm_snapshot_dates(min_date, max_date):
    first_month = pd.Timestamp(min_date).to_period("M")
    latest_month = pd.Timestamp(max_date).to_period("M")
    last_complete_month = pd.Timestamp(date.today()).to_period("M") - 1
    end_month = min(latest_month, last_complete_month)
    if end_month < first_month:
        end_month = latest_month

    start_month = max(first_month, end_month - 11)
    start_date = max(min_date, start_month.start_time.date())
    end_date = min(end_month.end_time.date(), date.today())
    if end_date < start_date:
        return min_date, max_date
    return start_date, end_date


def render_customer_rfm_trends():
    st.subheader(":material/monitoring: Customer Purchase Trends")
    st.write(
        "Track how customer segments change across weekly, monthly, or "
        "quarterly periods."
    )

    try:
        date_bounds = get_customer_rfm_snapshot_bounds()
    except SQLAlchemyError as error:
        st.error(f"Could not load customer purchase trend date bounds: {error}")
        return

    min_date = date_bounds["min_date"]
    max_date = date_bounds["max_date"]
    if min_date is None or max_date is None:
        st.info("There are no completed sales orders to analyse yet.")
        return

    date_col, interval_col = st.columns([2, 1])
    with date_col:
        selected_dates = st.date_input(
            "Snapshot date range",
            value=_default_rfm_snapshot_dates(min_date, max_date),
            max_value=date.today(),
            key="customer_rfm_snapshot_dates",
        )
    with interval_col:
        interval = st.radio(
            "Snapshot interval",
            options=["Weekly", "Monthly", "Quarterly"],
            index=1,
            horizontal=True,
            key="customer_rfm_snapshot_interval",
        )

    if not isinstance(selected_dates, tuple) or len(selected_dates) != 2:
        st.info(
            "Select both a start date and an end date to view purchase trends."
        )
        return

    start_date, end_date = selected_dates
    if start_date > end_date:
        st.error("The start date must be on or before the end date.")
        return

    st.caption(
        "Each point is scored at a completed week, month, or quarter end. "
        "Frequency and monetary value use completed orders in the trailing "
        "12 months; recency is measured in days as of that period end. The "
        "existing customer directory and profile tabs remain unchanged."
    )
    st.caption(
        "Customer registration dates are respected. Customers with no "
        "completed order in the 12-month window, or whose last order was over "
        "180 days before the snapshot, are classified as inactive."
    )

    try:
        snapshots = get_customer_rfm_snapshots(
            start_date,
            end_date,
            interval,
        )
    except SQLAlchemyError as error:
        st.error(f"Could not calculate customer purchase trends: {error}")
        return

    if snapshots.empty:
        st.info(
            f"No complete {interval.lower()} period ends fall inside the "
            "selected date range. Adjust the dates and try again."
        )
        return

    snapshots["period_end"] = pd.to_datetime(snapshots["period_end"])
    segment_order = [
        "VIP & Priority Customers",
        "Regular & Loyal Customers",
        "Refill & Retention Watchlist",
        "Inactive & Lost Customers",
    ]
    latest_period = snapshots["period_end"].max()
    latest_snapshot = snapshots[snapshots["period_end"] == latest_period]
    latest_counts = latest_snapshot.set_index("customer_segment")[
        "total_customers"
    ]
    total_at_latest = int(latest_snapshot["total_customers"].sum())
    inactive_at_latest = int(
        latest_counts.get("Inactive & Lost Customers", 0)
    )
    vip_at_latest = int(latest_counts.get("VIP & Priority Customers", 0))

    metric_cols = st.columns(4)
    metric_cols[0].metric(
        "Snapshot date",
        latest_period.strftime("%d %b %Y"),
    )
    metric_cols[1].metric(
        "Customers",
        f"{total_at_latest:,}",
    )
    metric_cols[2].metric(
        "VIP & priority",
        f"{vip_at_latest:,}",
    )
    metric_cols[3].metric(
        "Inactive & lost",
        f"{inactive_at_latest:,}",
    )

    counts_by_period = snapshots.pivot(
        index="period_end",
        columns="customer_segment",
        values="total_customers",
    ).fillna(0).reindex(columns=segment_order, fill_value=0).reset_index()
    counts_figure = px.area(
        counts_by_period,
        x="period_end",
        y=segment_order,
        title=f"Customer segment counts by {interval.lower()} snapshot",
        labels={
            "period_end": "Snapshot date",
            "value": "Customers",
            "variable": "Customer segment",
        },
        color_discrete_map={
            "VIP & Priority Customers": "#168A72",
            "Regular & Loyal Customers": "#3478B7",
            "Refill & Retention Watchlist": "#D99A22",
            "Inactive & Lost Customers": "#64748B",
        },
    )
    counts_figure.update_layout(legend_title="Customer segment")
    st.plotly_chart(counts_figure, width="stretch")

    revenue_by_period = snapshots.pivot(
        index="period_end",
        columns="customer_segment",
        values="rolling_12_month_revenue",
    ).fillna(0).reindex(columns=segment_order, fill_value=0).reset_index()
    revenue_figure = px.line(
        revenue_by_period,
        x="period_end",
        y=segment_order,
        markers=True,
        title="Trailing 12-month revenue by customer segment",
        labels={
            "period_end": "Snapshot date",
            "value": "Trailing 12-month revenue (₦)",
            "variable": "Customer segment",
        },
        color_discrete_map={
            "VIP & Priority Customers": "#168A72",
            "Regular & Loyal Customers": "#3478B7",
            "Refill & Retention Watchlist": "#D99A22",
            "Inactive & Lost Customers": "#64748B",
        },
    )
    revenue_figure.update_layout(legend_title="Customer segment")
    st.plotly_chart(revenue_figure, width="stretch")

    st.markdown("#### Latest snapshot segment detail")
    latest_detail = (
        latest_snapshot.drop(columns="period_end")
        .set_index("customer_segment")
        .reindex(segment_order, fill_value=0)
        .reset_index()
    )
    st.dataframe(
        latest_detail,
        width="stretch",
        hide_index=True,
        column_config={
            "customer_segment": st.column_config.TextColumn("Customer segment"),
            "total_customers": st.column_config.NumberColumn(
                "Customers",
                format="%d",
            ),
            "rolling_12_month_revenue": st.column_config.NumberColumn(
                "Trailing 12-month revenue (₦)",
                format="₦%.2f",
            ),
            "average_frequency": st.column_config.NumberColumn(
                "Average orders",
                format="%.2f",
            ),
            "average_customer_value": st.column_config.NumberColumn(
                "Average trailing 12-month value (₦)",
                format="₦%.2f",
            ),
        },
    )
    trend_export = snapshots.rename(columns={
        "period_end": "Period ending",
        "customer_segment": "Customer group",
        "total_customers": "Customers",
        "rolling_12_month_revenue": "Trailing 12-month revenue (NGN)",
        "average_frequency": "Average orders",
        "average_customer_value": "Average trailing 12-month value (NGN)",
    })
    trend_export.insert(0, "Selected interval", interval)
    trend_export.insert(1, "Selected start date", start_date.isoformat())
    trend_export.insert(2, "Selected end date", end_date.isoformat())
    st.download_button(
        "Download Purchase Trends",
        data=trend_export.to_csv(index=False).encode("utf-8"),
        file_name=(
            f"customer_purchase_trends_{interval.lower()}_"
            f"{start_date:%Y%m%d}_{end_date:%Y%m%d}.csv"
        ),
        mime="text/csv",
        key="download_customer_rfm_trends",
    )


# --------------------------------------------------
# PAGE CONFIGURATION AND STYLING
# --------------------------------------------------

def render_customer_intelligence():

    st.title(":material/psychology: Customer Intelligence")
    st.caption(
        "Understand customer behaviour, purchasing patterns, "
        "customer groups and engagement opportunities."
    )

    st.markdown("""
        <style>
        .customer-header {
            color: #102A43;
            font-weight: 700;
        }
        </style>
    """, unsafe_allow_html=True)

    # --------------------------------------------------
    # LOAD DATA
    # --------------------------------------------------

    try:
        customers = get_customer_directory()
        segments = get_segment_summary()

    except Exception as error:
        st.error(f"Unable to load customer intelligence data: {error}")
        return

    if customers.empty:
        st.warning("No customer records were found.")
        return

    # --------------------------------------------------
    # TOP LEVEL METRICS
    # --------------------------------------------------

    total_customers = len(customers)

    purchasing_customers = customers[
        customers["last_purchase_date"].notna()
    ]["customer_id"].nunique()

    inactive_customers = len(
        customers[
            customers["customer_segment"] ==
            "Inactive & Lost Customers"
        ]
    )

    vip_customers = len(
        customers[
            customers["customer_segment"] ==
            "VIP & Priority Customers"
        ]
    )

    col1, col2, col3, col4 = st.columns(4)

    col1.metric(
        "Total Customers",
        f"{total_customers:,}"
    )

    col2.metric(
        "Purchasing Customers",
        f"{purchasing_customers:,}"
    )

    col3.metric(
        "VIP Customers",
        f"{vip_customers:,}"
    )

    col4.metric(
        "Inactive Customers",
        f"{inactive_customers:,}"
    )

    st.divider()

    # --------------------------------------------------
    # NAVIGATION TABS
    # --------------------------------------------------

    (
        directory_tab,
        profile_tab,
        segment_tab,
        opportunity_tab,
        rfm_trend_tab,
    ) = st.tabs([
        "Customer Directory",
        "Customer Profiles",
        "Segment Analysis",
        "Engagement Opportunities",
        "Purchase Trends",
    ])

    # ==================================================
    # TAB 1: CUSTOMER DIRECTORY
    # ==================================================

    with directory_tab:

        st.subheader(":material/groups: Customer Directory")

        search_col, segment_col = st.columns([2, 1])

        with search_col:
            search_term = st.text_input(
                "Search by customer name or ID",
                placeholder="Enter customer name or customer ID..."
            )

        with segment_col:
            segment_options = [
                "All Segments"
            ] + sorted(
                customers["customer_segment"].dropna().unique().tolist()
            )

            selected_segment = st.selectbox(
                "Filter by Customer Segment",
                segment_options
            )

        filtered_customers = customers.copy()

        if search_term:
            search_term = search_term.strip()

            filtered_customers = filtered_customers[
                filtered_customers["customer_name"].str.contains(
                    search_term,
                    case=False,
                    na=False
                )
                |
                filtered_customers["customer_id"].str.contains(
                    search_term,
                    case=False,
                    na=False
                )
            ]

        if selected_segment != "All Segments":
            filtered_customers = filtered_customers[
                filtered_customers["customer_segment"] ==
                selected_segment
            ]

        st.write(
            f"Showing **{len(filtered_customers):,}** customer records"
        )

        directory_columns = [
            "customer_id",
            "customer_name",
            "customer_area",
            "rfm_score",
            "recency",
            "frequency",
            "monetary",
            "customer_segment"
        ]

        st.dataframe(
            filtered_customers[directory_columns],
            use_container_width=True,
            hide_index=True,
            column_config={
                "rfm_score": st.column_config.TextColumn("Purchase score"),
                "monetary": st.column_config.NumberColumn(
                    "Monetary Value (₦)",
                    format="₦%.2f"
                ),
                "recency": st.column_config.NumberColumn(
                    "Recency (Days)",
                    format="%d"
                ),
                "frequency": st.column_config.NumberColumn(
                    "Purchase Frequency",
                    format="%d"
                )
            }
        )

        st.download_button(
            "Download Customer Directory",
            data=filtered_customers.rename(
                columns={"rfm_score": "Purchase Score"}
            ).to_csv(index=False).encode("utf-8"),
            file_name="pharma360_customer_directory.csv",
            mime="text/csv"
        )

    # ==================================================
    # TAB 2: INDIVIDUAL CUSTOMER PROFILE
    # ==================================================

    with profile_tab:

        st.subheader(":material/account_circle: Individual Customer Profile")

        customer_options = customers[
            ["customer_id", "customer_name"]
        ].copy()

        customer_options["display"] = (
            customer_options["customer_name"]
            + " | "
            + customer_options["customer_id"]
        )

        selected_customer = st.selectbox(
            "Select a customer",
            customer_options["display"].tolist(),
            key="customer_profile_selector"
        )

        customer_id = customer_options.loc[
            customer_options["display"] == selected_customer,
            "customer_id"
        ].iloc[0]

        profile = get_customer_profile(customer_id)

        if not profile.empty:

            customer = profile.iloc[0]

            st.markdown(f"### {customer['customer_name']}")

            st.caption(
                f"Customer ID: {customer['customer_id']} "
                f"| Segment: {customer['customer_segment']}"
            )

            metric1, metric2, metric3, metric4 = st.columns(4)

            metric1.metric(
                "Recency",
                f"{int(customer['recency']) if pd.notna(customer['recency']) else 0} days"
            )

            metric2.metric(
                "Frequency",
                f"{int(customer['frequency'])}"
            )

            metric3.metric(
                "Monetary Value",
                f"₦{float(customer['monetary']):,.2f}"
            )

            metric4.metric(
                "Purchase Score",
                str(customer["rfm_score"])
            )

            st.divider()

            left, right = st.columns(2)

            with left:
                st.markdown("**Customer Information**")

                st.write(
                    f"Customer ID: {customer['customer_id']}"
                )

                st.write(
                    f"Area: {customer['customer_area'] or 'Not available'}"
                )

                st.write(
                    f"City: {customer['customer_city_country'] or 'Not available'}"
                )

                st.write(
                    f"Customer Type: {customer['customer_type'] or 'Not available'}"
                )

                st.write(
                    f"Registration Date: {customer['registration_date'] or 'Not available'}"
                )

            with right:
                st.markdown("**Purchase Profile**")

                st.write(
                    f"Recent purchase score: {customer['r_score']}"
                )

                st.write(
                    f"Purchase frequency score: {customer['f_score']}"
                )

                st.write(
                    f"Purchase value score: {customer['m_score']}"
                )

                st.write(
                    f"Last Purchase: {customer['last_purchase_date'] or 'No completed purchase'}"
                )

                st.write(
                    f"Customer Segment: {customer['customer_segment']}"
                )

            st.divider()

            st.markdown("### Customer Order History")

            orders = get_customer_orders(customer_id)

            if not orders.empty:

                st.dataframe(
                    orders,
                    use_container_width=True,
                    hide_index=True,
                    column_config={
                        "net_sales_ngn": st.column_config.NumberColumn(
                            "Net Sales (₦)",
                            format="₦%.2f"
                        )
                    }
                )

                completed_orders = orders[
                    orders["order_status"].astype(str).str.lower()
                    == "completed"
                ]

                st.caption(
                    f"Total recorded orders: {len(orders):,} | "
                    f"Completed orders: {len(completed_orders):,}"
                )

            else:
                st.info("No order history is available for this customer.")

    # ==================================================
    # TAB 3: CUSTOMER SEGMENT ANALYSIS
    # ==================================================

    with segment_tab:

        st.subheader(":material/pie_chart: Customer Segment Analysis")

        segment_col1, segment_col2 = st.columns(2)

        with segment_col1:

            fig_count = px.pie(
                segments,
                names="customer_segment",
                values="total_customers",
                hole=0.55,
                title="Customer Distribution by Segment"
            )

            fig_count.update_layout(
                legend_title="Customer Segment"
            )

            st.plotly_chart(
                fig_count,
                use_container_width=True
            )

        with segment_col2:

            fig_revenue = px.bar(
                segments,
                x="customer_segment",
                y="total_revenue",
                color="customer_segment",
                title="Revenue Contribution by Segment",
                labels={
                    "customer_segment": "Customer Segment",
                    "total_revenue": "Revenue (₦)"
                }
            )

            fig_revenue.update_layout(
                showlegend=False,
                xaxis_tickangle=-25
            )

            st.plotly_chart(
                fig_revenue,
                use_container_width=True
            )

        st.markdown("### Segment Performance Table")

        st.dataframe(
            segments,
            use_container_width=True,
            hide_index=True,
            column_config={
                "total_customers": st.column_config.NumberColumn(
                    "Total Customers",
                    format="%d"
                ),
                "total_revenue": st.column_config.NumberColumn(
                    "Total Revenue (₦)",
                    format="₦%.2f"
                ),
                "average_customer_value": st.column_config.NumberColumn(
                    "Average Customer Value (₦)",
                    format="₦%.2f"
                ),
                "average_frequency": st.column_config.NumberColumn(
                    "Average Purchase Frequency",
                    format="%.2f"
                )
            }
        )

    # ==================================================
    # TAB 4: CUSTOMER ENGAGEMENT OPPORTUNITIES
    # ==================================================

    with opportunity_tab:

        st.subheader(":material/volunteer_activism: Customer Engagement Opportunities")

        st.write(
            "Identify customer groups that may benefit from "
            "targeted retention and reactivation activities."
        )

        opportunity_segments = {
            "VIP & Priority Customers": (
                "Reward and recognise valuable customers. "
                "Consider loyalty benefits and appreciation campaigns."
            ),
            "Regular & Loyal Customers": (
                "Encourage repeat purchases through loyalty "
                "programmes and relevant product offers."
            ),
            "Refill & Retention Watchlist": (
                "Review recent purchasing patterns and consider "
                "appropriate retention or repeat-purchase campaigns."
            ),
            "Inactive & Lost Customers": (
                "Consider a win-back campaign and assess whether "
                "these customers are interested in returning."
            )
        }

        for segment_name, recommendation in opportunity_segments.items():

            segment_customers = customers[
                customers["customer_segment"] == segment_name
            ]

            with st.expander(
                f"{segment_name} ({len(segment_customers):,} customers)"
            ):

                st.write(recommendation)

                st.write(
                    f"Customers identified: {len(segment_customers):,}"
                )

                if not segment_customers.empty:

                    segment_export = segment_customers[
                        [
                            "customer_id",
                            "customer_name",
                            "recency",
                            "frequency",
                            "monetary",
                            "rfm_score",
                        ]
                    ].rename(columns={
                        "customer_id": "Customer ID",
                        "customer_name": "Customer",
                        "recency": "Days since last purchase",
                        "frequency": "Orders",
                        "monetary": "Purchase value (NGN)",
                        "rfm_score": "Purchase Score",
                    })
                    st.dataframe(
                        segment_export,
                        use_container_width=True,
                        hide_index=True
                    )

                    st.download_button(
                        f"Download {segment_name} List",
                        data=segment_export.to_csv(index=False).encode("utf-8"),
                        file_name=(
                            segment_name.lower()
                            .replace(" ", "_")
                            .replace("&", "and")
                            + ".csv"
                        ),
                        mime="text/csv",
                        key=f"download_{segment_name}"
                    )

        st.info(
            "Engagement recommendations are based on purchasing behaviour. "
            "Before any marketing campaign is sent, verify customer consent "
            "and applicable communication preferences."
        )

    # ==================================================
    # TAB 5: CUSTOMER PURCHASE TRENDS
    # ==================================================

    with rfm_trend_tab:
        render_customer_rfm_trends()

    st.divider()

    st.caption(
        "Pharma360 | Customer Intelligence | "
        "Powered by PostgreSQL and Streamlit"
    )
