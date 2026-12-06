
import streamlit as st
from sqlalchemy import text

from config.database import engine
from modules.customer_cart import add_product_to_cart
from modules.customer_navigation import go_to_customer_page


def get_catalogue_categories():
    query = text("""
        SELECT DISTINCT product_category
        FROM public.products
        WHERE COALESCE(active, FALSE) = TRUE
          AND NULLIF(TRIM(product_category), '') IS NOT NULL
        ORDER BY product_category;
    """)

    with engine.connect() as connection:
        return [
            row[0]
            for row in connection.execute(query).all()
        ]


def get_catalogue_products(
    search_term="",
    category="All categories",
    prescription_filter="All products"
):
    conditions = [
        "COALESCE(active, FALSE) = TRUE"
    ]

    params = {}

    # Search by product name or product ID
    if search_term.strip():
        conditions.append(
            "(product_name ILIKE :search_pattern "
            "OR product_id ILIKE :search_pattern)"
        )
        params["search_pattern"] = f"%{search_term.strip()}%"

    # Filter by category
    if category != "All categories":
        conditions.append(
            "product_category = :category"
        )
        params["category"] = category

    # Filter by prescription requirement
    if prescription_filter == "Prescription required":
        conditions.append(
            "COALESCE(prescription_required, FALSE) = TRUE"
        )

    elif prescription_filter == "No prescription required":
        conditions.append(
            "COALESCE(prescription_required, FALSE) = FALSE"
        )

    query = text(f"""
        SELECT
            product_id,
            product_name,
            product_category,
            unit_selling_price_ngn,
            COALESCE(prescription_required, FALSE)
                AS prescription_required
        FROM public.products
        WHERE {" AND ".join(conditions)}
        ORDER BY product_category NULLS LAST, product_name;
    """)

    with engine.connect() as connection:
        rows = connection.execute(
            query, params
        ).mappings().all()

    return [dict(row) for row in rows]


def _format_naira(value):
    return f"₦{float(value or 0):,.2f}"


def render_customer_catalogue():
    intro_col, photo_col = st.columns([1.25, 0.75], gap="large")
    with intro_col:
        st.title(":material/medication: Pharmacy Product Catalogue")
        st.caption(
            "Browse products listed by the pharmacy. "
            "Prices are displayed in Nigerian naira."
        )
    with photo_col:
        st.image(
            "assets/pharmacist-at-work.jpg",
            use_container_width=True,
            caption="Browse products with clear details and guidance",
        )

    try:

        # Get active product categories
        categories = (
            ["All categories"] + get_catalogue_categories()
        )

        # Search and category filters
        search_col, category_col = st.columns([1.5, 1])

        with search_col:
            search_term = st.text_input(
                "Search products",
                placeholder="Enter a product name or product ID",
                key="catalogue_search"
            )

        with category_col:
            selected_category = st.selectbox(
                "Product category",
                categories,
                key="catalogue_category"
            )

        prescription_filter = st.selectbox(
            "Prescription requirement",
            [
                "All products",
                "No prescription required",
                "Prescription required"
            ],
            key="catalogue_prescription_filter"
        )

        # Retrieve filtered products
        products = get_catalogue_products(
            search_term=search_term,
            category=selected_category,
            prescription_filter=prescription_filter
        )

        st.divider()

        st.write(
            f"**{len(products):,} product(s) found**"
        )

        if not products:

            st.info(
                "No active products match your search. "
                "Try another product name or category."
            )

            return

        # Display products in three columns
        columns = st.columns(3)

        for index, product in enumerate(products):

            with columns[index % 3]:

                with st.container(border=True):

                    # Product name
                    st.markdown(
                        f"**{product.get('product_name') or 'Unnamed product'}**"
                    )

                    # Product category
                    st.caption(
                        product.get("product_category")
                        or "Uncategorised"
                    )

                    # Selling price
                    st.markdown(
                        f"### {_format_naira(product.get('unit_selling_price_ngn'))}"
                    )

                    # Product reference
                    st.caption(
                        f"Product ID: {product['product_id']}"
                    )

                    # Prescription information
                    if product["prescription_required"]:

                        st.warning(
                            "Prescription required",
                            icon=":material/medical_services:",
                        )

                    else:

                        st.success(
                            "No prescription required"
                        )

                    # ADD TO CART BUTTON
                    if st.button(
                        "Add to Cart",
                        key=f"add_to_cart_{product['product_id']}",
                        use_container_width=True,
                        icon=":material/add_shopping_cart:",
                    ):

                        add_product_to_cart(
                            product["product_id"]
                        )

        st.divider()

        cart_count = sum(
            int(quantity or 0)
            for quantity in st.session_state.get("customer_cart", {}).values()
        )
        if st.button(
            f"Review cart ({cart_count})",
            type="primary",
            disabled=cart_count == 0,
            use_container_width=True,
        ):
            go_to_customer_page("Shopping Cart")

        st.divider()

        st.caption(
            "Catalogue prices are supplied by the pharmacy. "
            "An active listing does not guarantee current stock availability. "
            "Prescription-required products remain subject to pharmacist review."
        )

    except Exception as error:

        st.error(
            "We could not load the product catalogue."
        )

        st.caption(
            f"Technical detail: {error}"
        )
