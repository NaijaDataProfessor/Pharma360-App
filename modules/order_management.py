import pandas as pd
import streamlit as st
from sqlalchemy import text
from config.database import engine

STATUS_TRANSITIONS = {
    "Pending": ["Confirmed", "Cancelled"],
    "Confirmed": ["Processing", "Cancelled"],
    "Processing": ["Collected", "Delivered", "Cancelled"],
    "Delivered": ["Completed"],
    "Collected": ["Completed"],
    "Cancelled": [],
    "Completed": [],
}
ALLOWED_ROLES = {"administrator", "pharmacy manager", "staff"}


def _money(value):
    try:
        return f"₦{float(value or 0):,.2f}"
    except (TypeError, ValueError):
        return "₦0.00"


def _load_orders(search_term="", status_filter="All", fulfilment_filter="All"):
    clauses, params = [], {}
    if search_term.strip():
        clauses.append("""(
            so.order_id ILIKE :search
            OR COALESCE(so.order_reference, '') ILIKE :search
            OR COALESCE(so.customer_id, '') ILIKE :search
        )""")
        params["search"] = f"%{search_term.strip()}%"
    if status_filter != "All":
        clauses.append("so.order_status = :status")
        params["status"] = status_filter
    if fulfilment_filter != "All":
        clauses.append("so.fulfilment_method = :fulfilment")
        params["fulfilment"] = fulfilment_filter
    where_sql = "WHERE " + " AND ".join(clauses) if clauses else ""
    query = f"""
        SELECT order_id, order_reference, order_date, customer_id,
               customer_phone, order_status, fulfilment_method,
               collection_location, delivery_address, net_sales_ngn,
               prescription_review_status
        FROM public.sales_orders so
        {where_sql}
        ORDER BY order_date DESC NULLS LAST, order_id DESC
        LIMIT 500
    """
    with engine.connect() as conn:
        return pd.read_sql(text(query), conn, params=params)


def _load_items(order_id):
    query = text("""
        SELECT soi.product_id, soi.product_name, soi.quantity,
               soi.unit_price_ngn, soi.line_net_sales_ngn,
               COALESCE(p.prescription_required, FALSE) AS prescription_required
        FROM public.sales_order_items soi
        LEFT JOIN public.products p ON p.product_id = soi.product_id
        WHERE soi.order_id = :order_id
        ORDER BY soi.sales_line_id
    """)
    with engine.connect() as conn:
        return pd.read_sql(query, conn, params={"order_id": order_id})


def _load_history(order_id):
    query = text("""
        SELECT h.previous_status, h.new_status,
               COALESCE(u.full_name, u.username, 'System') AS changed_by,
               h.change_notes, h.changed_at
        FROM public.order_status_history h
        LEFT JOIN public.app_users u ON u.user_id = h.changed_by
        WHERE h.order_id = :order_id
        ORDER BY h.changed_at DESC, h.history_id DESC
    """)
    with engine.connect() as conn:
        return pd.read_sql(query, conn, params={"order_id": order_id})


def _next_statuses(current_status, fulfilment_method):
    """Return only the valid next actions for the order's fulfilment method."""
    options = list(STATUS_TRANSITIONS.get(current_status, []))
    method = str(fulfilment_method or "").lower()

    if "collect" in method:
        return [status for status in options if status != "Delivered"]

    if "deliver" in method:
        return [status for status in options if status != "Collected"]

    return options


def _save_status(order_id, new_status, user_id, notes):
    # Lock, validate, update and audit in one transaction.
    with engine.begin() as conn:
        order = conn.execute(text("""
            SELECT order_status, fulfilment_method
            FROM public.sales_orders
            WHERE order_id = :order_id
            FOR UPDATE
        """), {"order_id": order_id}).mappings().first()
        if not order:
            raise ValueError("Order not found.")

        old_status = str(order["order_status"] or "").strip()
        allowed = STATUS_TRANSITIONS.get(old_status)
        if allowed is None or new_status not in allowed:
            raise ValueError(f"Transition from '{old_status}' to '{new_status}' is not permitted.")

        method = str(order["fulfilment_method"] or "").lower()
        if new_status == "Collected" and "collect" not in method:
            raise ValueError("This status is only valid for pharmacy collection orders.")
        if new_status == "Delivered" and "deliver" not in method:
            raise ValueError("This status is only valid for delivery orders.")

        conn.execute(text("""
            UPDATE public.sales_orders
            SET order_status = :new_status
            WHERE order_id = :order_id
        """), {"new_status": new_status, "order_id": order_id})

        conn.execute(text("""
            INSERT INTO public.order_status_history
                (order_id, previous_status, new_status, changed_by, change_notes)
            VALUES (:order_id, :old_status, :new_status, :user_id, :notes)
        """), {
            "order_id": order_id, "old_status": old_status,
            "new_status": new_status, "user_id": user_id,
            "notes": notes.strip() or None,
        })


def render_order_management(current_user):
    role = str(current_user.get("user_role", "")).strip().lower()
    if role not in ALLOWED_ROLES:
        st.error("You do not have permission to access Order Management.")
        return

    st.title(":material/inventory_2: Order Management")
    st.caption("Review customer orders, manage fulfilment and record every status change.")

    try:
        with engine.connect() as conn:
            counts = pd.read_sql(text("""
                SELECT order_status, COUNT(*) AS total_orders
                FROM public.sales_orders GROUP BY order_status
            """), conn)
        count_map = dict(zip(counts["order_status"], counts["total_orders"]))
        metrics = [
            ("Pending", "Pending"), ("Confirmed", "Confirmed"),
            ("Processing", "Processing"), ("Completed", "Completed"),
        ]
        cols = st.columns(len(metrics))
        for col, (status, label) in zip(cols, metrics):
            col.metric(label, f"{int(count_map.get(status, 0)):,}")

        st.divider()
        st.subheader(":material/search: Find customer orders")
        c1, c2, c3 = st.columns([2, 1, 1])
        search = c1.text_input("Search", placeholder="Order ID, reference or customer ID")
        status_filter = c2.selectbox(
            "Order status",
            ["All", "Pending", "Confirmed", "Processing", "Delivered",
             "Collected", "Cancelled", "Completed"],
        )
        fulfilment_filter = c3.selectbox(
            "Fulfilment", ["All", "Delivery", "Pharmacy Collection"]
        )

        orders = _load_orders(search, status_filter, fulfilment_filter)
        st.caption(f"Showing {len(orders):,} order(s), maximum 500.")
        if orders.empty:
            st.info("No orders match these filters.")
            return

        display = orders.rename(columns={
            "order_id": "Order ID", "order_reference": "Reference",
            "order_date": "Date", "customer_id": "Customer ID",
            "customer_phone": "Phone", "order_status": "Status",
            "fulfilment_method": "Fulfilment",
            "collection_location": "Collection Branch",
            "net_sales_ngn": "Order Total",
        }).copy()
        display["Order Total"] = display["Order Total"].apply(_money)
        st.dataframe(display[
            ["Order ID", "Reference", "Date", "Customer ID", "Phone",
             "Status", "Fulfilment", "Collection Branch", "Order Total"]
        ], use_container_width=True, hide_index=True)

        st.divider()
        st.subheader(":material/edit_note: Review and update an order")
        ids = orders["order_id"].astype(str).tolist()
        selected_id = st.selectbox("Select order", ids)
        selected = orders.loc[orders["order_id"].astype(str) == selected_id].iloc[0]

        a, b = st.columns(2)
        with a:
            st.markdown("**Order information**")
            st.write(f"Order ID: {selected['order_id']}")
            st.write(f"Reference: {selected.get('order_reference') or '—'}")
            st.write(f"Customer ID: {selected.get('customer_id') or '—'}")
            st.write(f"Phone: {selected.get('customer_phone') or '—'}")
            st.write(f"Order date: {selected.get('order_date') or '—'}")
            st.write(f"Order total: {_money(selected.get('net_sales_ngn'))}")
        with b:
            st.markdown("**Fulfilment information**")
            st.write(f"Method: {selected.get('fulfilment_method') or '—'}")
            st.write(f"Collection branch: {selected.get('collection_location') or '—'}")
            st.write(f"Delivery address: {selected.get('delivery_address') or '—'}")
            st.write(f"Prescription review: {selected.get('prescription_review_status') or 'Not specified'}")

        st.markdown("**Products in this order**")
        items = _load_items(selected_id)
        if items.empty:
            st.info("No order line items found.")
        else:
            item_view = items.rename(columns={
                "product_id": "Product ID", "product_name": "Product",
                "quantity": "Quantity", "unit_price_ngn": "Unit Price",
                "line_net_sales_ngn": "Line Total",
                "prescription_required": "Prescription Required",
            }).copy()
            item_view["Unit Price"] = item_view["Unit Price"].apply(_money)
            item_view["Line Total"] = item_view["Line Total"].apply(_money)
            st.dataframe(item_view, use_container_width=True, hide_index=True)

        current = str(selected.get("order_status") or "").strip()
        next_options = _next_statuses(
            current,
            selected.get("fulfilment_method"),
        )
        st.markdown("**Update order status**")
        if not next_options:
            st.info(f"This order is '{current}' and has no available status transitions.")
        else:
            with st.form("order_status_update"):
                new_status = st.selectbox("New status", next_options)
                notes = st.text_area("Update notes (optional)")
                submitted = st.form_submit_button("Save status update", type="primary")
            if submitted:
                user_id = current_user.get("user_id")
                if user_id is None:
                    st.error("Your staff account has no user_id. No change was made.")
                else:
                    try:
                        _save_status(selected_id, new_status, user_id, notes)
                        st.success(f"Order {selected_id} updated to {new_status}.")
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Unable to update order: {exc}")

        st.divider()
        st.subheader(":material/history: Order status history")
        history = _load_history(selected_id)
        if history.empty:
            st.info("No status changes have been recorded for this order yet.")
        else:
            st.dataframe(history.rename(columns={
                "previous_status": "Previous Status", "new_status": "New Status",
                "changed_by": "Changed By", "change_notes": "Notes",
                "changed_at": "Changed At",
            }), use_container_width=True, hide_index=True)

    except Exception as exc:
        st.error("Unable to load Order Management.")
        st.exception(exc)
