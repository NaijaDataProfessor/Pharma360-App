"""Shared button navigation for the authenticated customer portal."""

import streamlit as st


CUSTOMER_PAGES = (
    "Dashboard",
    "Product Catalogue",
    "Shopping Cart",
    "Checkout",
    "Order Tracking",
)


def get_customer_page() -> str:
    """Return the current customer page, defaulting safely to the dashboard."""
    page = st.session_state.get("customer_portal_page", "Dashboard")
    return page if page in CUSTOMER_PAGES else "Dashboard"


def go_to_customer_page(page: str) -> None:
    """Navigate within the customer portal through a Streamlit rerun."""
    if page not in CUSTOMER_PAGES:
        raise ValueError(f"Unknown customer portal page: {page}")

    st.session_state["customer_portal_page"] = page
    st.rerun()


def render_customer_navigation() -> str:
    """Render the portal page controls and return the active page."""
    active_page = get_customer_page()
    labels = {
        "Dashboard": "Dashboard",
        "Product Catalogue": "Products",
        "Shopping Cart": "Cart",
        "Checkout": "Checkout",
        "Order Tracking": "Track",
    }
    icons = {
        "Dashboard": "space_dashboard",
        "Product Catalogue": "medication",
        "Shopping Cart": "shopping_cart",
        "Checkout": "shopping_bag",
        "Order Tracking": "local_shipping",
    }

    columns = st.columns(len(CUSTOMER_PAGES))
    for column, page in zip(columns, CUSTOMER_PAGES):
        with column:
            if st.button(
                labels[page],
                key=f"customer_navigation_{page}",
                type="primary" if page == active_page else "secondary",
                use_container_width=True,
                icon=f":material/{icons[page]}:",
            ):
                go_to_customer_page(page)

    return active_page
