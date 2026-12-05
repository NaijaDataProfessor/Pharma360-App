import streamlit as st

from modules.customer_portal_auth import (
    customer_is_authenticated,
    render_customer_portal_auth,
)

from modules.customer_dashboard import render_customer_dashboard
from modules.customer_catalogue import render_customer_catalogue
from modules.customer_cart import render_customer_cart
from modules.customer_checkout import render_customer_checkout
from modules.customer_order_tracking import render_customer_order_tracking


st.set_page_config(
    page_title="Pharma360 Customer Portal",
    page_icon="💊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Customer-facing application styling.
st.markdown(
    """
    <style>
    .block-container {
        max-width: 1100px;
        padding-top: 2rem;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("💊 Pharma360 Customer Portal")
st.caption("Your pharmacy services and online access")
st.divider()

# Customer authentication.
render_customer_portal_auth()

# Show navigation only after successful login.
if customer_is_authenticated():

    st.divider()

    selected_page = st.radio(
        "Customer Navigation",
        [
            "Dashboard",
            "Product Catalogue",
            "Shopping Cart",
            "Checkout",
            "Order Tracking",
        ],
        horizontal=True,
        label_visibility="collapsed",
        key="customer_navigation",
    )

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

st.divider()
st.caption("Pharma360 | Customer access")
