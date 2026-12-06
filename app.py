
import streamlit as st
import pandas as pd
import plotly.express as px


from modules.authentication import (
    is_authenticated,
    render_login,
    logout
)

from modules.customer_intelligence import render_customer_intelligence
from modules.product_intelligence import render_product_intelligence
from modules.sales_analytics import render_sales_analytics
from modules.campaign_management import render_campaign_management
from modules.contact_management import render_contact_management
from modules.customer_360 import render_customer_360
from modules.customer_registration import render_customer_registration
from modules.staff_management import render_staff_management
from modules.reports import render_reports
from modules.order_management import render_order_management

from modules.overview import (
    get_overview_kpis,
    get_revenue_trend,
    get_channel_performance,
    get_segment_performance,
    get_top_products
)

from modules.customer_portal_auth import (
    customer_is_authenticated,
    customer_logout,
    render_customer_portal_auth,
)
from modules.customer_dashboard import render_customer_dashboard
from modules.customer_catalogue import render_customer_catalogue
from modules.customer_cart import render_customer_cart
from modules.customer_checkout import render_customer_checkout
from modules.customer_order_tracking import render_customer_order_tracking
from modules.customer_navigation import render_customer_navigation
from modules.persistent_sessions import restore_portal_sessions
from modules.brand import apply_brand_theme, render_brand_footer


# ==========================================
# PAGE CONFIGURATION
# ==========================================

st.set_page_config(
    page_title="Pharma360 | Pharmacy Intelligence",
    page_icon="💊",
    layout="wide",
    initial_sidebar_state="expanded"
)

restore_portal_sessions()
apply_brand_theme()

if "portal_mode" not in st.session_state:
    st.session_state["portal_mode"] = "home"

portal_mode = st.session_state["portal_mode"]

if portal_mode == "home":
    hero_copy, hero_visual = st.columns([1.05, 0.95], gap="large")
    with hero_copy:
        st.markdown("""
        <section class="pharma-hero">
          <h1>Pharma360</h1>
          <p>Trusted pharmacy care, simpler ordering, and connected business intelligence.</p>
        </section>
        """, unsafe_allow_html=True)
    with hero_visual:
        st.markdown('<div class="hero-image">', unsafe_allow_html=True)
        st.image("assets/pharma360-pharmacist-hero.png", use_container_width=True)
        st.markdown('</div>', unsafe_allow_html=True)

    left, right = st.columns(2, gap="large")

    with left:
        st.markdown(
            """
            <div class="portal-card">
                <div class="portal-icon" aria-hidden="true">
                    <svg viewBox="0 0 24 24" role="presentation">
                        <path d="M7 7V6a5 5 0 0 1 10 0v1h3l1 14H3L4 7h3Zm2 0h6V6a3 3 0 0 0-6 0v1Zm-2.2 2-1 10h12.4l-.7-10H17v3h-2V9H9v3H7V9h-.2Z"/>
                    </svg>
                </div>
                <h2>Customer Portal</h2>
                <p>Browse products, place orders, manage your shopping cart
                and track your pharmacy orders.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button(
            "Continue as Customer",
            type="primary",
            use_container_width=True,
            icon=":material/person:",
        ):
            st.session_state["portal_mode"] = "customer"
            st.rerun()

    with right:
        st.markdown(
            """
            <div class="portal-card">
                <div class="portal-icon" aria-hidden="true">
                    <svg viewBox="0 0 24 24" role="presentation">
                        <path d="M12 2 4 5v6c0 5.2 3.4 9.5 8 11 4.6-1.5 8-5.8 8-11V5l-8-3Zm0 2.2 6 2.2V11c0 4-2.4 7.4-6 8.8-3.6-1.4-6-4.8-6-8.8V6.4l6-2.2Zm0 3.3a3 3 0 0 0-3 3v1H8v5h8v-5h-1v-1a3 3 0 0 0-3-3Zm-1 4v-1a1 1 0 1 1 2 0v1h-2Z"/>
                    </svg>
                </div>
                <h2>Staff Portal</h2>
                <p>Secure access for Administrators, Pharmacy Managers
                and authorised pharmacy staff.</p>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button(
            "Continue as Staff",
            use_container_width=True,
            icon=":material/lock:",
        ):
            st.session_state["portal_mode"] = "staff"
            st.rerun()

    st.divider()
    st.caption("A connected pharmacy platform for patients and pharmacy teams.")

elif portal_mode == "customer":
    st.title(":material/local_pharmacy: Pharma360 Customer Portal")
    st.caption("Your pharmacy products, orders, and account in one place")

    top_left, top_right = st.columns([5, 1])
    with top_right:
        if st.button("← Home", use_container_width=True):
            if customer_is_authenticated():
                customer_logout()
            st.session_state["portal_mode"] = "home"
            st.rerun()

    st.divider()
    if customer_is_authenticated():
        render_customer_portal_auth()
    else:
        auth_col, photo_col = st.columns([1.65, 0.65], gap="large")
        with auth_col:
            render_customer_portal_auth()
        with photo_col:
            st.image(
                "assets/pharmacist-consultation.jpg",
                use_container_width=True,
                caption="A pharmacist explains a medicine to a customer",
            )

    if customer_is_authenticated():
        st.divider()
        selected_page = render_customer_navigation()
        st.divider()

        account = st.session_state["customer_account"]

        if selected_page == "Dashboard":
            render_customer_dashboard(account)
        elif selected_page == "Product Catalogue":
            render_customer_catalogue()
        elif selected_page == "Shopping Cart":
            render_customer_cart()
        elif selected_page == "Checkout":
            render_customer_checkout()
        elif selected_page == "Order Tracking":
            render_customer_order_tracking(account)

elif portal_mode == "staff":
    if not is_authenticated():
        top_left, top_right = st.columns([5, 1])
        with top_right:
            if st.button("← Home", use_container_width=True):
                st.session_state["portal_mode"] = "home"
                st.rerun()
        render_login()
        st.stop()

    # Existing staff dashboard and role-based navigation continue below.

    # ==========================================
    # BRANDING
    # ==========================================

    st.sidebar.title(":material/local_pharmacy: Pharma360")
    st.sidebar.caption("Pharmacy Intelligence Platform")

    # LOGGED-IN USER
    current_user = st.session_state["current_user"]

    st.sidebar.divider()

    st.sidebar.write(
        f"**Signed in:** {current_user['full_name']}"
    )

    st.sidebar.caption(
        f"Role: {current_user['user_role']}"
    )

    if st.sidebar.button("Log out", use_container_width=True):
        st.session_state["portal_mode"] = "home"
        logout()

    st.sidebar.divider()

    # ==========================================
    # ROLE-BASED NAVIGATION
    # ==========================================

    navigation_options = [
        "Executive Overview",
        "Customer Intelligence",
        "Customer 360",
        "Customer Registration",
        "Order Management",
        "Sales Analytics",
        "Product Intelligence",
        "Campaign Management",
        "Contact & Consent Management",
        "Reports"
    ]

    # Only Administrators can see Staff Management
    if current_user["user_role"] == "Administrator":
        navigation_options.insert(1, "Staff Management")

    navigation_icons = {
        "Executive Overview": "monitoring",
        "Staff Management": "manage_accounts",
        "Customer Intelligence": "psychology",
        "Customer 360": "person_search",
        "Customer Registration": "person_add",
        "Order Management": "inventory_2",
        "Sales Analytics": "query_stats",
        "Product Intelligence": "analytics",
        "Campaign Management": "campaign",
        "Contact & Consent Management": "contacts",
        "Reports": "summarize",
    }

    page = st.sidebar.radio(
        "Navigation",
        navigation_options,
        format_func=lambda value: (
            f":material/{navigation_icons[value]}: {value}"
        ),
    )

    st.sidebar.divider()
    st.sidebar.caption("Powered by Waterside Tree Limited")


    # ==========================================
    # HELPER FUNCTIONS
    # ==========================================

    def format_naira(value):
        return f"₦{float(value):,.2f}"


    # ==========================================
    # EXECUTIVE OVERVIEW
    # ==========================================

    if page == "Executive Overview":

        st.title(":material/monitoring: Pharma360 Executive Overview")

        st.caption(
            "Pharmacy Business Performance | "
            "Customer Intelligence | Revenue Analytics"
        )

        st.divider()

        try:

            # ----------------------------------
            # RETRIEVE DATA FROM POSTGRESQL
            # ----------------------------------

            with st.spinner("Loading pharmacy performance data..."):

                kpis = get_overview_kpis()
                revenue_trend = get_revenue_trend()
                channel_data = get_channel_performance()
                segment_data = get_segment_performance()
                product_data = get_top_products()

            # ----------------------------------
            # KPI CARDS
            # ----------------------------------

            total_revenue = kpis.iloc[0]["total_revenue"]
            total_orders = kpis.iloc[0]["total_orders"]
            purchasing_customers = kpis.iloc[0]["purchasing_customers"]
            average_order_value = kpis.iloc[0]["average_order_value"]

            st.subheader(":material/insights: Business Performance")

            col1, col2, col3, col4 = st.columns(4)

            col1.metric(
                "Total Revenue",
                format_naira(total_revenue)
            )

            col2.metric(
                "Completed Orders",
                f"{int(total_orders):,}"
            )

            col3.metric(
                "Purchasing Customers",
                f"{int(purchasing_customers):,}"
            )

            col4.metric(
                "Average Order Value",
                format_naira(average_order_value)
            )

            st.divider()

            # ----------------------------------
            # REVENUE TREND
            # ----------------------------------

            st.subheader(":material/trending_up: Monthly Revenue Performance")

            revenue_trend["sales_month"] = pd.to_datetime(
                revenue_trend["sales_month"]
            )

            fig_revenue = px.line(
                revenue_trend,
                x="sales_month",
                y="monthly_revenue",
                markers=True,
                title="Monthly Revenue Trend",
                labels={
                    "sales_month": "Month",
                    "monthly_revenue": "Revenue (NGN)"
                }
            )

            fig_revenue.update_traces(
                line=dict(color="#168B78", width=3),
                marker=dict(size=7)
            )

            fig_revenue.update_layout(
                yaxis_tickprefix="₦",
                yaxis_tickformat=",.0f",
                hovermode="x unified"
            )

            st.plotly_chart(
                fig_revenue,
                use_container_width=True
            )

            st.divider()

            # ----------------------------------
            # CUSTOMER SEGMENT PERFORMANCE
            # ----------------------------------

            st.subheader(":material/groups: Customer Intelligence")

            col1, col2 = st.columns(2)

            with col1:

                fig_segments = px.pie(
                    segment_data,
                    names="customer_segment",
                    values="total_customers",
                    hole=0.45,
                    title="Customer Distribution by Segment",
                    color_discrete_sequence=[
                        "#168B78",
                        "#36BFC0",
                        "#E69A35",
                        "#64748B"
                    ]
                )

                st.plotly_chart(
                    fig_segments,
                    use_container_width=True
                )

            with col2:

                fig_segment_revenue = px.bar(
                    segment_data.sort_values(
                        "total_revenue",
                        ascending=True
                    ),
                    x="total_revenue",
                    y="customer_segment",
                    orientation="h",
                    title="Revenue Contribution by Segment",
                    labels={
                        "total_revenue": "Revenue (NGN)",
                        "customer_segment": "Customer Segment"
                    },
                    color="total_revenue",
                    color_continuous_scale=[
                        "#B8E3DC",
                        "#168B78"
                    ]
                )

                fig_segment_revenue.update_layout(
                    xaxis_tickprefix="₦",
                    xaxis_tickformat=",.0f",
                    coloraxis_showscale=False
                )

                st.plotly_chart(
                    fig_segment_revenue,
                    use_container_width=True
                )

            # Segment summary table

            st.markdown("**Customer Segment Summary**")

            segment_display = segment_data.copy()

            segment_display["total_revenue"] = (
                segment_display["total_revenue"].apply(format_naira)
            )

            st.dataframe(
                segment_display,
                use_container_width=True,
                hide_index=True
            )

            st.divider()

            # ----------------------------------
            # SALES CHANNEL PERFORMANCE
            # ----------------------------------

            st.subheader(":material/storefront: Sales Channel Performance")

            col1, col2 = st.columns(2)

            with col1:

                fig_channel = px.bar(
                    channel_data,
                    x="sales_channel",
                    y="total_revenue",
                    color="sales_channel",
                    title="Revenue by Sales Channel",
                    labels={
                        "sales_channel": "Sales Channel",
                        "total_revenue": "Revenue (NGN)"
                    },
                    color_discrete_sequence=[
                        "#168B78",
                        "#E69A35"
                    ]
                )

                fig_channel.update_layout(
                    yaxis_tickprefix="₦",
                    yaxis_tickformat=",.0f",
                    showlegend=False
                )

                st.plotly_chart(
                    fig_channel,
                    use_container_width=True
                )

            with col2:

                fig_channel_orders = px.pie(
                    channel_data,
                    names="sales_channel",
                    values="total_orders",
                    hole=0.45,
                    title="Order Distribution by Channel",
                    color_discrete_sequence=[
                        "#168B78",
                        "#E69A35"
                    ]
                )

                st.plotly_chart(
                    fig_channel_orders,
                    use_container_width=True
                )

            # Channel summary table

            channel_display = channel_data.copy()

            channel_display["total_revenue"] = (
                channel_display["total_revenue"].apply(format_naira)
            )

            st.dataframe(
                channel_display,
                use_container_width=True,
                hide_index=True
            )

            st.divider()

            # ----------------------------------
            # TOP 10 PRODUCTS
            # ----------------------------------

            st.subheader(":material/medication: Top 10 Products by Revenue")

            product_display = product_data.copy()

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

            # ----------------------------------
            # SUCCESS MESSAGE
            # ----------------------------------

            st.divider()

            st.success(
                "Dashboard data successfully retrieved from PostgreSQL."
            )

            st.caption(
                "Source: Pharma360 PostgreSQL database | "
                "Revenue includes completed orders only."
            )

        except Exception as error:

            st.error(
                f"Unable to load dashboard data: {error}"
            )

            st.exception(error)

    # ==========================================
    # STAFF MANAGEMENT
    # ==========================================

    elif page == "Staff Management":
        render_staff_management()


    # ==========================================
    # CUSTOMER INTELLIGENCE
    # ==========================================

    elif page == "Customer Intelligence":

        render_customer_intelligence()

    # ==========================================
    # CUSTOMER 360
    # ==========================================

    elif page == "Customer 360":
        render_customer_360()



    # ==========================================
    # CUSTOMER REGISTRATION
    # ==========================================
    elif page == "Customer Registration":
        render_customer_registration()


    # ==========================================
    # SALES ANALYTICS
    # ==========================================

    elif page == "Sales Analytics":

        render_sales_analytics()

    # ==========================================
    # PRODUCT INTELLIGENCE
    # ==========================================

    elif page == "Product Intelligence":
        render_product_intelligence()


    # ==========================================
    # CAMPAIGN MANAGEMENT
    # ==========================================

    elif page == "Campaign Management":
        render_campaign_management()


    # ==========================================
    # CONTACT & CONSENT MANAGEMENT
    # ==========================================


    elif page == "Contact & Consent Management":
        render_contact_management()





    # ==========================================
    # REPORTS
    # ==========================================

    elif page == "Order Management":

        render_order_management(current_user)


    # ==========================================
    # REPORTS
    # ==========================================

    elif page == "Reports":

        render_reports(current_user)

render_brand_footer()
