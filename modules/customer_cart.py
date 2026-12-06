import streamlit as st
from sqlalchemy import bindparam, text

from config.database import engine
from modules.customer_navigation import go_to_customer_page


def _get_active_product(product_id: str):
    query = text("""
        SELECT
            product_id,
            product_name,
            product_category,
            unit_selling_price_ngn,
            COALESCE(prescription_required, FALSE) AS prescription_required
        FROM public.products
        WHERE product_id = :product_id
          AND COALESCE(active, FALSE) = TRUE;
    """)

    with engine.connect() as connection:
        row = connection.execute(
            query, {"product_id": product_id}
        ).mappings().one_or_none()

    return dict(row) if row else None


def add_product_to_cart(product_id: str):
    """Add an active product to the current customer's session cart."""
    product = _get_active_product(product_id)

    if not product:
        st.error("This product is no longer available in the active catalogue.")
        return

    price = product.get("unit_selling_price_ngn")
    if price is None or float(price) <= 0:
        st.error("This product does not currently have a valid selling price.")
        return

    cart = st.session_state.setdefault("customer_cart", {})
    cart[product_id] = int(cart.get(product_id, 0)) + 1
    st.session_state["customer_cart"] = cart
    st.success(f"{product['product_name']} added to your cart.")


def get_cart_products():
    """Re-read product names and prices from PostgreSQL; trust only cart IDs/quantities."""
    cart = st.session_state.get("customer_cart", {})
    product_ids = list(cart.keys())

    if not product_ids:
        return []

    query = text("""
        SELECT
            product_id,
            product_name,
            product_category,
            unit_selling_price_ngn,
            COALESCE(prescription_required, FALSE) AS prescription_required
        FROM public.products
        WHERE product_id IN :product_ids
          AND COALESCE(active, FALSE) = TRUE
    """).bindparams(bindparam("product_ids", expanding=True))

    with engine.connect() as connection:
        rows = connection.execute(
            query, {"product_ids": product_ids}
        ).mappings().all()

    products_by_id = {row["product_id"]: dict(row) for row in rows}
    items = []

    for product_id in product_ids:
        product = products_by_id.get(product_id)
        if not product:
            continue

        quantity = max(1, int(cart.get(product_id, 1)))
        unit_price = float(product.get("unit_selling_price_ngn") or 0)

        product["quantity"] = quantity
        product["unit_price"] = unit_price
        product["line_total"] = unit_price * quantity
        items.append(product)

    return items


def render_customer_cart():
    """Display and manage the current session's shopping cart."""
    st.title(":material/shopping_cart: Your Shopping Cart")
    st.caption("Review products and quantities before proceeding.")

    try:
        items = get_cart_products()
    except Exception as error:
        st.error("We could not load your shopping cart.")
        st.caption(f"Technical detail: {error}")
        return

    if not items:
        st.info(
            "Your cart is empty. Visit the Product Catalogue to add products.",
            icon=":material/add_shopping_cart:",
        )
        return

    updated_cart = dict(st.session_state.get("customer_cart", {}))
    grand_total = 0.0
    prescription_items = []

    for index, item in enumerate(items):
        product_id = item["product_id"]
        quantity = item["quantity"]
        line_total = item["line_total"]
        grand_total += line_total

        with st.container(border=True):
            name_col, price_col = st.columns([2, 1])

            with name_col:
                st.markdown(f"**{item['product_name']}**")
                st.caption(
                    f"{item.get('product_category') or 'Uncategorised'} "
                    f"• Product ID: {product_id}"
                )

            with price_col:
                st.markdown(f"**₦{item['unit_price']:,.2f} each**")
                st.write(f"Line total: ₦{line_total:,.2f}")

            if item["prescription_required"]:
                st.warning(
                    "Prescription required — pharmacist review will be needed.",
                    icon=":material/medical_services:",
                )
                prescription_items.append(item["product_name"])

            qty_col, update_col, remove_col = st.columns([1, 1, 1])

            with qty_col:
                new_quantity = st.number_input(
                    "Quantity",
                    min_value=1,
                    max_value=99,
                    value=quantity,
                    step=1,
                    key=f"cart_quantity_{product_id}",
                )

            with update_col:
                st.write("")
                if st.button(
                    "Update",
                    key=f"cart_update_{product_id}",
                    use_container_width=True,
                ):
                    updated_cart[product_id] = int(new_quantity)
                    st.session_state["customer_cart"] = updated_cart
                    st.rerun()

            with remove_col:
                st.write("")
                if st.button(
                    "Remove",
                    key=f"cart_remove_{product_id}",
                    use_container_width=True,
                ):
                    updated_cart.pop(product_id, None)
                    st.session_state["customer_cart"] = updated_cart
                    st.rerun()

    st.divider()
    st.subheader(":material/receipt_long: Cart summary")
    st.metric("Cart subtotal", f"₦{grand_total:,.2f}")
    st.caption(f"{len(items)} distinct product(s) in your cart.")

    if prescription_items:
        st.warning(
            "Your cart contains prescription-required products. "
            "These items are subject to pharmacist review before any order can be accepted."
        )

    st.info(
        "This is a shopping-cart preview only. Stock has not been reserved, "
        "and no order or payment has been created."
    )

    clear_col, checkout_col = st.columns(2)
    with clear_col:
        if st.button("Clear cart", type="secondary", use_container_width=True):
            st.session_state["customer_cart"] = {}
            st.rerun()
    with checkout_col:
        if st.button(
            "Proceed to checkout",
            type="primary",
            use_container_width=True,
        ):
            go_to_customer_page("Checkout")
