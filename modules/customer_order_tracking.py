import pandas as pd
import streamlit as st
from sqlalchemy import text

from config.database import engine


STATUS_HELP = {
    "Pending": "Your order has been received and is awaiting pharmacy review.",
    "Confirmed": "The pharmacy has accepted your order.",
    "Processing": "The pharmacy team is preparing your order.",
    "Ready for Collection": "Your order is ready at your selected pharmacy branch.",
    "Dispatched": "Your order has been dispatched for delivery.",
    "Delivered": "Your order has been delivered.",
    "Collected": "Your order has been collected from the pharmacy.",
    "Cancelled": "This order has been cancelled.",
    "Completed": "Your order and transaction have been completed. Thank you for choosing Pharma360.",
}


def _money(value):
    try:
        return f"₦{float(value or 0):,.2f}"
    except (TypeError, ValueError):
        return "₦0.00"


def _get_customer_orders(customer_id):
    """Only return orders belonging to the authenticated customer."""
    query = text("""
        SELECT
            order_id,
            COALESCE(order_reference, order_id) AS order_reference,
            order_date,
            order_status,
            fulfilment_method,
            collection_location,
            delivery_address,
            customer_phone,
            net_sales_ngn,
            total_items_quantity,
            prescription_review_status
        FROM public.sales_orders
        WHERE customer_id = :customer_id
        ORDER BY order_date DESC NULLS LAST, order_id DESC
    """)
    with engine.connect() as connection:
        return pd.read_sql(query, connection, params={"customer_id": customer_id})


def _get_order_items(order_id, customer_id):
    """Join through sales_orders to enforce ownership of the requested order."""
    query = text("""
        SELECT
            soi.product_id,
            soi.product_name,
            soi.quantity,
            soi.unit_price_ngn,
            soi.line_net_sales_ngn
        FROM public.sales_order_items soi
        INNER JOIN public.sales_orders so
            ON so.order_id = soi.order_id
        WHERE soi.order_id = :order_id
          AND so.customer_id = :customer_id
        ORDER BY soi.sales_line_id
    """)
    with engine.connect() as connection:
        return pd.read_sql(
            query,
            connection,
            params={"order_id": order_id, "customer_id": customer_id},
        )


def _get_status_history(order_id, customer_id):
    """Return customer-safe status events, never internal staff notes."""
    query = text("""
        SELECT
            h.previous_status,
            h.new_status,
            h.changed_at
        FROM public.order_status_history h
        INNER JOIN public.sales_orders so
            ON so.order_id = h.order_id
        WHERE h.order_id = :order_id
          AND so.customer_id = :customer_id
        ORDER BY h.changed_at ASC, h.history_id ASC
    """)
    with engine.connect() as connection:
        return pd.read_sql(
            query,
            connection,
            params={"order_id": order_id, "customer_id": customer_id},
        )


def _render_timeline(order_date, current_status, history):
    st.markdown("**Order progress**")

    events = [{
        "status": "Order placed",
        "when": order_date,
        "description": "Your order was submitted to Pharma360.",
    }]

    if not history.empty:
        for row in history.to_dict("records"):
            events.append({
                "status": row["new_status"],
                "when": row["changed_at"],
                "description": STATUS_HELP.get(
                    row["new_status"], "Your order status was updated."
                ),
            })
    elif current_status not in ("Pending", None, ""):
        # Legacy orders may not have status-history entries.
        events.append({
            "status": current_status,
            "when": None,
            "description": STATUS_HELP.get(
                current_status, "Current order status."
            ),
        })

    for index, event in enumerate(events):
        when = event["when"]
        when_text = (
            pd.to_datetime(when).strftime("%d %b %Y, %I:%M %p")
            if pd.notna(when) else "Timestamp not available"
        )
        is_latest = index == len(events) - 1
        icon = "✅" if event["status"] == "Completed" else (
            "🟢" if is_latest else "✓"
        )
        st.markdown(
            f"{icon} **{event['status']}**  \n"
            f"<small>{when_text} · {event['description']}</small>",
            unsafe_allow_html=True,
        )


def render_customer_order_tracking(account):
    st.title(":material/local_shipping: My Orders")
    st.caption("View your orders and follow their progress.")

    customer_id = str(account.get("customer_id") or "").strip()
    if not customer_id:
        st.error("Your customer account could not be identified. Please sign in again.")
        return

    try:
        orders = _get_customer_orders(customer_id)
    except Exception as exc:
        st.error("Unable to retrieve your orders at this time.")
        st.exception(exc)
        return

    if orders.empty:
        st.info(
            "You haven't placed any orders yet. Browse the Product Catalogue "
            "to find products and place your first order."
        )
        return

    st.metric("Total orders", f"{len(orders):,}")

    options = orders["order_id"].astype(str).tolist()
    labels = {}
    for row in orders.to_dict("records"):
        ref = str(row["order_reference"] or row["order_id"])
        date_label = (
            pd.to_datetime(row["order_date"]).strftime("%d %b %Y")
            if pd.notna(row["order_date"]) else "Date unavailable"
        )
        labels[str(row["order_id"])] = (
            f"{ref} · {date_label} · {row['order_status']}"
        )

    selected_order_id = st.selectbox(
        "Select an order to track",
        options,
        format_func=lambda value: labels.get(value, value),
    )

    selected = orders.loc[
        orders["order_id"].astype(str) == selected_order_id
    ].iloc[0]

    status = str(selected["order_status"] or "Unknown")
    st.divider()

    st.subheader(f":material/receipt_long: Order {selected['order_reference']}")
    st.caption(
        STATUS_HELP.get(status, "Your order status is shown below.")
    )

    c1, c2, c3 = st.columns(3)
    c1.metric(
        "Current status",
        "✅ Completed" if status == "Completed" else status,
    )
    c2.metric("Order total", _money(selected["net_sales_ngn"]))
    c3.metric("Total items", int(selected["total_items_quantity"] or 0))

    left, right = st.columns(2)
    with left:
        st.markdown("**Fulfilment details**")
        st.write(f"Method: {selected['fulfilment_method'] or 'Not specified'}")
        if selected["collection_location"]:
            st.write(f"Collection branch: {selected['collection_location']}")
        if selected["delivery_address"]:
            st.write(f"Delivery address: {selected['delivery_address']}")
        if selected["customer_phone"]:
            st.write(f"Contact phone: {selected['customer_phone']}")

    with right:
        st.markdown("**Prescription review**")
        prescription_status = (
            selected["prescription_review_status"] or "Not specified"
        )
        st.write(prescription_status)
        if prescription_status == "Pending Pharmacist Review":
            st.warning(
                "This order contains a prescription-required product. "
                "A pharmacist must review it before fulfilment."
            )

    st.divider()
    st.subheader(":material/inventory_2: Items in this order")
    try:
        items = _get_order_items(selected_order_id, customer_id)
        if items.empty:
            st.info("No order line items were found.")
        else:
            display = items.rename(columns={
                "product_id": "Product ID",
                "product_name": "Product",
                "quantity": "Quantity",
                "unit_price_ngn": "Unit price",
                "line_net_sales_ngn": "Line total",
            }).copy()
            display["Unit price"] = display["Unit price"].apply(_money)
            display["Line total"] = display["Line total"].apply(_money)
            st.dataframe(display, use_container_width=True, hide_index=True)
    except Exception as exc:
        st.error("Unable to retrieve the products in this order.")
        st.exception(exc)

    st.divider()
    try:
        history = _get_status_history(selected_order_id, customer_id)
        _render_timeline(
            selected["order_date"],
            status,
            history,
        )
        if history.empty:
            st.caption(
                "Detailed status-change history will appear here as the pharmacy "
                "updates your order. Older orders may not have historical events."
            )
    except Exception as exc:
        st.error("Unable to retrieve the order progress history.")
        st.exception(exc)
