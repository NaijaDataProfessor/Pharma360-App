
import streamlit as st
import pandas as pd
import plotly.express as px
from sqlalchemy import text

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


# --------------------------------------------------
# PAGE CONFIGURATION AND STYLING
# --------------------------------------------------

def render_customer_intelligence():

    st.title(":material/psychology: Customer Intelligence")
    st.caption(
        "Understand customer behaviour, purchasing patterns, "
        "RFM segments and engagement opportunities."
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

    directory_tab, profile_tab, segment_tab, opportunity_tab = st.tabs([
        "Customer Directory",
        "Customer Profiles",
        "Segment Analysis",
        "Engagement Opportunities"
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
            data=filtered_customers.to_csv(index=False).encode("utf-8"),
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
                "RFM Score",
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
                st.markdown("**RFM Classification**")

                st.write(
                    f"R Score: {customer['r_score']}"
                )

                st.write(
                    f"F Score: {customer['f_score']}"
                )

                st.write(
                    f"M Score: {customer['m_score']}"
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

                    st.dataframe(
                        segment_customers[
                            [
                                "customer_id",
                                "customer_name",
                                "recency",
                                "frequency",
                                "monetary",
                                "rfm_score"
                            ]
                        ],
                        use_container_width=True,
                        hide_index=True
                    )

                    st.download_button(
                        f"Download {segment_name} List",
                        data=segment_customers.to_csv(
                            index=False
                        ).encode("utf-8"),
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

    st.divider()

    st.caption(
        "Pharma360 | Customer Intelligence | "
        "Powered by PostgreSQL and Streamlit"
    )
