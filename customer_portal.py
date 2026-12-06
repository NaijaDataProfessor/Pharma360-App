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
from modules.customer_navigation import render_customer_navigation
from modules.persistent_sessions import restore_customer_session
from modules.brand import apply_brand_theme, render_brand_footer


st.set_page_config(
    page_title="Pharma360 Customer Portal",
    page_icon="💊",
    layout="wide",
    initial_sidebar_state="collapsed",
)

restore_customer_session()
apply_brand_theme()

st.title(":material/local_pharmacy: Pharma360 Customer Portal")
st.caption("Your pharmacy services and online access")
st.divider()

# Customer authentication.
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

# Show navigation only after successful login.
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

st.divider()
render_brand_footer()
