from datetime import date
from math import ceil

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from config.database import engine


# --------------------------------------------------
# PRODUCT DATA AND CLASSIFICATION
# --------------------------------------------------

def get_product_analysis_date_bounds():
    query = text("""
        SELECT
            MIN(order_date)::date AS min_date,
            MAX(order_date)::date AS max_date
        FROM public.sales_orders
        WHERE LOWER(TRIM(order_status)) = 'completed';
    """)
    with engine.connect() as connection:
        return connection.execute(query).mappings().one()


def get_product_revenue_data(start_date, end_date):
    query = text("""
        WITH product_sales AS (
            SELECT
                soi.product_id,
                MAX(soi.product_name) AS sold_product_name,
                SUM(soi.line_net_sales_ngn) AS total_revenue,
                SUM(CASE WHEN COALESCE(soi.quantity, 0) > 0
                    THEN soi.quantity ELSE 0 END) AS units_sold,
                COUNT(DISTINCT so.order_id) AS order_count
            FROM public.sales_order_items soi
            INNER JOIN public.sales_orders so
                ON soi.order_id = so.order_id
            WHERE soi.product_id IS NOT NULL
              AND LOWER(TRIM(so.order_status)) = 'completed'
              AND so.order_date >= :start_date
              AND so.order_date < (CAST(:end_date AS date) + INTERVAL '1 day')
            GROUP BY soi.product_id
        ),
        product_ids AS (
            SELECT product_id
            FROM public.products
            WHERE active IS TRUE
            UNION
            SELECT product_id
            FROM product_sales
        )
        SELECT
            product_ids.product_id,
            COALESCE(
                NULLIF(TRIM(products.product_name), ''),
                NULLIF(TRIM(product_sales.sold_product_name), ''),
                product_ids.product_id
            ) AS product_name,
            COALESCE(products.product_category, 'Unclassified') AS product_category,
            COALESCE(products.active, FALSE) AS is_active,
            COALESCE(product_sales.total_revenue, 0) AS total_revenue,
            COALESCE(product_sales.units_sold, 0) AS units_sold,
            COALESCE(product_sales.order_count, 0) AS order_count
        FROM product_ids
        LEFT JOIN public.products products
            ON products.product_id = product_ids.product_id
        LEFT JOIN product_sales
            ON product_sales.product_id = product_ids.product_id
        ORDER BY total_revenue DESC, product_name;
    """)
    return pd.read_sql_query(
        query,
        engine,
        params={"start_date": start_date, "end_date": end_date},
    )


def get_product_period_demand(start_date, end_date, interval):
    period_granularity = {
        "Monthly": "month",
        "Weekly": "week",
    }.get(interval)
    if period_granularity is None:
        raise ValueError("Demand interval must be Monthly or Weekly.")

    query = text(f"""
        SELECT
            soi.product_id,
            DATE_TRUNC('{period_granularity}', so.order_date)::date AS period_start,
            SUM(soi.quantity) AS units_sold
        FROM public.sales_order_items soi
        INNER JOIN public.sales_orders so
            ON soi.order_id = so.order_id
        WHERE soi.product_id IS NOT NULL
          AND COALESCE(soi.quantity, 0) > 0
          AND LOWER(TRIM(so.order_status)) = 'completed'
          AND so.order_date >= :start_date
          AND so.order_date < (CAST(:end_date AS date) + INTERVAL '1 day')
        GROUP BY soi.product_id, period_start
        ORDER BY soi.product_id, period_start;
    """)
    return pd.read_sql_query(
        query,
        engine,
        params={"start_date": start_date, "end_date": end_date},
    )


def classify_abc_products(products, threshold_a=0.70, threshold_b=0.90):
    """Classify products by cumulative share of positive net line revenue."""
    if not 0 < threshold_a < threshold_b < 1:
        raise ValueError("Revenue thresholds must satisfy 0 < first < second < 1.")

    result = products.copy()
    result["total_revenue"] = pd.to_numeric(
        result["total_revenue"], errors="coerce"
    ).fillna(0.0)
    result["abc_class"] = "No revenue"
    result["revenue_share_pct"] = 0.0
    result["cumulative_revenue_share_pct"] = 0.0

    positive = result[result["total_revenue"] > 0].sort_values(
        ["total_revenue", "product_name", "product_id"],
        ascending=[False, True, True],
        kind="stable",
    )
    total_revenue = float(positive["total_revenue"].sum())
    if total_revenue <= 0:
        return result

    shares = positive["total_revenue"] / total_revenue
    cumulative = shares.cumsum()
    cumulative_before = cumulative - shares
    classes = [
        "A" if previous < threshold_a else
        "B" if previous < threshold_b else
        "C"
        for previous in cumulative_before
    ]

    result.loc[positive.index, "abc_class"] = classes
    result.loc[positive.index, "revenue_share_pct"] = shares * 100
    result.loc[positive.index, "cumulative_revenue_share_pct"] = cumulative * 100
    return result


def build_complete_demand_series(period_rows, analysis_end, interval):
    """Fill zero-demand periods from a product's first observed sale to period end."""
    frequency = {
        "Monthly": ("MS", "month"),
        "Weekly": ("W-MON", "week"),
    }.get(interval)
    if frequency is None:
        raise ValueError("Demand interval must be Monthly or Weekly.")

    if period_rows.empty:
        return pd.Series(dtype="float64")

    pandas_frequency, period_unit = frequency
    sales = period_rows.copy()
    sales["period_start"] = pd.to_datetime(sales["period_start"]).dt.normalize()
    sales["units_sold"] = pd.to_numeric(
        sales["units_sold"], errors="coerce"
    ).fillna(0.0)
    sales = sales.groupby("period_start")["units_sold"].sum().sort_index()

    first_period = sales.index.min()
    end_date = pd.Timestamp(analysis_end)
    if period_unit == "month":
        end_period = end_date.to_period("M").start_time
    else:
        end_period = end_date - pd.Timedelta(days=end_date.weekday())

    complete_periods = pd.date_range(
        start=first_period,
        end=end_period,
        freq=pandas_frequency,
    )
    if complete_periods.empty:
        return sales
    return sales.reindex(complete_periods, fill_value=0.0)


XYZ_X_TARGET_SHARE = 0.20
XYZ_Y_TARGET_SHARE = 0.30


def calculate_xyz_metrics(
    period_demand,
    minimum_periods=6,
):
    """Calculate population CV and determine whether history is classifiable."""
    demand = pd.to_numeric(
        pd.Series(period_demand), errors="coerce"
    ).fillna(0.0)
    if (demand < 0).any():
        raise ValueError("Demand quantities cannot be negative.")

    period_count = len(demand)
    average_demand = float(demand.mean()) if period_count else 0.0
    standard_deviation = (
        float(demand.std(ddof=0)) if period_count else 0.0
    )
    cv = (
        standard_deviation / average_demand
        if average_demand > 0
        else None
    )

    if average_demand <= 0:
        xyz_class = "No demand"
    elif period_count < minimum_periods:
        xyz_class = "Insufficient history"
    else:
        xyz_class = "Classifiable"

    return {
        "average_period_demand": average_demand,
        "demand_std_dev": standard_deviation,
        "demand_cv": cv,
        "demand_period_count": period_count,
        "xyz_class": xyz_class,
    }


PRODUCT_ACTION_RECOMMENDATIONS = {
    "AX": "Keep high-revenue products with steady sales available and review stock regularly.",
    "AY": "Review high-revenue products with changing sales often, especially around promotions or seasonal peaks.",
    "AZ": "Check demand before reordering high-revenue products with unpredictable sales.",
    "BX": "Use routine stock checks for mid-revenue products with steady sales.",
    "BY": "Watch for sales changes in mid-revenue products during regular stock reviews.",
    "BZ": "Check recent sales before reordering mid-revenue products with unpredictable sales.",
    "CX": "Use simple, low-touch stock checks for lower-revenue products with steady sales.",
    "CY": "Review lower-revenue products with changing sales periodically and avoid excess stock.",
    "CZ": "Review whether lower-revenue products with unpredictable sales need to be kept in stock.",
}

REVENUE_GROUP_LABELS = {
    "A": "Top revenue contributors",
    "B": "Next revenue contributors",
    "C": "Remaining revenue contributors",
    "No revenue": "No positive revenue",
}

DEMAND_PATTERN_LABELS = {
    "X": "Steady sales",
    "Y": "Changing sales",
    "Z": "Unpredictable sales",
    "Insufficient history": "Limited sales history",
    "No demand": "No sales in chosen dates",
}


def classify_xyz_products(
    products,
    period_demand,
    analysis_end,
    interval,
    x_target_share=XYZ_X_TARGET_SHARE,
    y_target_share=XYZ_Y_TARGET_SHARE,
):
    if (
        not 0 < x_target_share <= 1
        or not 0 <= y_target_share <= 1
        or x_target_share + y_target_share > 1
    ):
        raise ValueError(
            "Sales pattern shares must be non-negative, with the first share "
            "greater than zero and the combined shares no greater than 100%."
        )

    demand_by_product = {
        product_id: rows
        for product_id, rows in period_demand.groupby("product_id", sort=False)
    }
    results = []
    for product_id in products["product_id"]:
        demand_series = build_complete_demand_series(
            demand_by_product.get(product_id, pd.DataFrame()),
            analysis_end,
            interval,
        )
        results.append({
            "product_id": product_id,
            **calculate_xyz_metrics(demand_series),
        })

    metrics = pd.DataFrame(
        results,
        columns=[
            "product_id",
            "average_period_demand",
            "demand_std_dev",
            "demand_cv",
            "demand_period_count",
            "xyz_class",
        ],
    )
    result = products.merge(metrics, on="product_id", how="left")
    classifiable = result[result["xyz_class"] == "Classifiable"].sort_values(
        ["demand_cv", "product_id"],
        ascending=[True, True],
        kind="stable",
    )
    x_count = ceil(len(classifiable) * x_target_share)
    y_count = min(
        len(classifiable) - x_count,
        ceil(len(classifiable) * y_target_share),
    )
    x_indexes = classifiable.iloc[:x_count].index
    y_indexes = classifiable.iloc[x_count:x_count + y_count].index
    z_indexes = classifiable.iloc[x_count + y_count:].index
    result.loc[x_indexes, "xyz_class"] = "X"
    result.loc[y_indexes, "xyz_class"] = "Y"
    result.loc[z_indexes, "xyz_class"] = "Z"
    return result


def add_product_recommendations(products):
    result = products.copy()

    def recommendation(row):
        if row["abc_class"] == "No revenue":
            return "Review product availability, pricing and sales activity before reclassifying."
        if row["xyz_class"] == "No demand":
            return "Check whether the product is new, unavailable, or no longer stocked before reordering."
        if row["xyz_class"] == "Insufficient history":
            return "Collect more sales history before relying on its sales-pattern group."
        return PRODUCT_ACTION_RECOMMENDATIONS[
            f'{row["abc_class"]}{row["xyz_class"]}'
        ]

    result["revenue_group"] = result["abc_class"].map(REVENUE_GROUP_LABELS)
    result["demand_pattern"] = result["xyz_class"].map(DEMAND_PATTERN_LABELS)
    result["product_profile"] = result.apply(
        lambda row: (
            f'{row["revenue_group"]} + {row["demand_pattern"]}'
            if row["abc_class"] in {"A", "B", "C"}
            and row["xyz_class"] in {"X", "Y", "Z"}
            else row["demand_pattern"]
            if row["abc_class"] != "No revenue"
            else REVENUE_GROUP_LABELS["No revenue"]
        ),
        axis=1,
    )
    result["recommendation"] = result.apply(recommendation, axis=1)
    return result


def _default_product_analysis_dates(min_date, max_date):
    first_month = pd.Timestamp(min_date).to_period("M")
    latest_month = pd.Timestamp(max_date).to_period("M")
    last_complete_month = pd.Timestamp(date.today()).to_period("M") - 1
    end_month = min(latest_month, last_complete_month)
    if end_month < first_month:
        end_month = latest_month

    start_month = max(first_month, end_month - 11)
    start_date = start_month.start_time.date()
    end_date = min(end_month.end_time.date(), date.today())
    if end_date < start_date:
        start_date = min_date
        end_date = max_date
    return start_date, end_date


def render_product_intelligence():
    st.title(":material/analytics: Product Intelligence")
    st.caption(
        "See which products bring in the most revenue and how steady their sales are."
    )

    try:
        date_bounds = get_product_analysis_date_bounds()
    except SQLAlchemyError as error:
        st.error(f"Could not load product analysis date bounds: {error}")
        return

    min_date = date_bounds["min_date"]
    max_date = date_bounds["max_date"]
    if min_date is None or max_date is None:
        st.info("There are no completed sales orders to analyse yet.")
        return

    default_dates = _default_product_analysis_dates(min_date, max_date)
    date_col, interval_col = st.columns([2, 1])
    with date_col:
        selected_dates = st.date_input(
            "Analysis date range",
            value=default_dates,
            max_value=date.today(),
            key="product_abc_xyz_date_range",
        )
    with interval_col:
        interval = st.radio(
            "Demand interval",
            options=["Monthly", "Weekly"],
            horizontal=True,
            key="product_abc_xyz_interval",
        )

    if not isinstance(selected_dates, tuple) or len(selected_dates) != 2:
        st.info("Select both a start date and an end date to run the analysis.")
        return

    start_date, end_date = selected_dates
    if start_date > end_date:
        st.error("The start date must be on or before the end date.")
        return

    try:
        products = get_product_revenue_data(start_date, end_date)
        period_demand = get_product_period_demand(
            start_date,
            end_date,
            interval,
        )
    except SQLAlchemyError as error:
        st.error(f"Could not load product revenue and demand data: {error}")
        return

    if products.empty:
        st.info("No active or selling products were found for this analysis.")
        return

    analysis = classify_abc_products(products)
    analysis = classify_xyz_products(
        analysis,
        period_demand,
        end_date,
        interval,
    )
    analysis = add_product_recommendations(analysis)
    classifiable_count = int(analysis["xyz_class"].isin(["X", "Y", "Z"]).sum())
    x_products = analysis[analysis["xyz_class"] == "X"]
    y_products = analysis[analysis["xyz_class"] == "Y"]
    z_count = int((analysis["xyz_class"] == "Z").sum())
    analysis["product_status"] = analysis["is_active"].map({
        True: "Active",
        False: "Inactive",
    })

    positive_revenue = float(
        analysis.loc[analysis["total_revenue"] > 0, "total_revenue"].sum()
    )
    top_group_revenue = float(
        analysis.loc[analysis["abc_class"] == "A", "total_revenue"].sum()
    )
    top_group_share = (
        top_group_revenue / positive_revenue * 100
        if positive_revenue
        else 0
    )
    date_range_label = (
        f"{start_date:%b %d, %Y} to {end_date:%b %d, %Y}"
    )
    revenue_summary = (
        f"top revenue contributors brought in {top_group_share:.1f}% of revenue."
        if positive_revenue
        else "No positive product revenue was recorded."
    )
    pattern_summary = (
        f"Of {classifiable_count} products with enough history: "
        f"{len(x_products)} steady, {len(y_products)} changing, and "
        f"{z_count} unpredictable. Steady to plan; changing calls for a scan."
        if classifiable_count
        else "No products had enough sales history to compare patterns."
    )
    st.info(
        f"For the {interval.lower()} view ({date_range_label}), "
        f"{revenue_summary} {pattern_summary}"
    )
    metric_cols = st.columns(4)
    metric_cols[0].metric("Products analysed", f"{len(analysis):,}")
    metric_cols[1].metric(
        "Positive product revenue",
        f"₦{positive_revenue:,.2f}",
    )
    metric_cols[2].metric(
        "Top contributors' revenue share",
        f"{top_group_share:.1f}%" if positive_revenue else "—",
    )
    metric_cols[3].metric(
        "Steady-sales products",
        f"{len(x_products):,}",
    )

    st.markdown("### Revenue contribution")
    positive_products = analysis[
        analysis["total_revenue"] > 0
    ].sort_values(
        ["total_revenue", "product_name"],
        ascending=[False, True],
        kind="stable",
    )

    if positive_products.empty:
        st.info("No positive product revenue was recorded in this date range.")
    else:
        chart_col, summary_col = st.columns([2, 1])
        pareto = positive_products.head(25).copy()
        pareto["cumulative_share"] = (
            pareto["total_revenue"].cumsum() / positive_revenue * 100
        )
        class_colors = {"A": "#168A72", "B": "#D99A22", "C": "#64748B"}
        figure = make_subplots(specs=[[{"secondary_y": True}]])
        figure.add_trace(
            go.Bar(
                x=pareto["product_name"],
                y=pareto["total_revenue"],
                marker_color=pareto["abc_class"].map(class_colors),
                name="Product revenue",
                hovertemplate="%{x}<br>₦%{y:,.2f}<extra></extra>",
            ),
            secondary_y=False,
        )
        figure.add_trace(
            go.Scatter(
                x=pareto["product_name"],
                y=pareto["cumulative_share"],
                mode="lines+markers",
                name="Cumulative revenue share",
                line={"color": "#253C63", "width": 3},
                hovertemplate="%{x}<br>%{y:.1f}%<extra></extra>",
            ),
            secondary_y=True,
        )
        figure.update_layout(
            title="Top 25 products by revenue",
            legend={"orientation": "h", "y": 1.12},
            margin={"l": 10, "r": 10, "t": 65, "b": 100},
            xaxis={"tickangle": -40},
        )
        figure.update_yaxes(title_text="Revenue (₦)", secondary_y=False)
        figure.update_yaxes(
            title_text="Cumulative share",
            range=[0, 100],
            ticksuffix="%",
            secondary_y=True,
        )
        with chart_col:
            st.plotly_chart(figure, width="stretch")
            st.caption(
                "Bars show the top 25 products; the cumulative line uses all "
                "positive-revenue products in the selected range."
            )

        class_summary = []
        for abc_class in ["A", "B", "C"]:
            class_products = analysis[analysis["abc_class"] == abc_class]
            class_revenue = float(class_products["total_revenue"].sum())
            class_summary.append({
                "Revenue group": REVENUE_GROUP_LABELS[abc_class],
                "Products": len(class_products),
                "Revenue (₦)": class_revenue,
                "Actual revenue share": (
                    class_revenue / positive_revenue * 100
                    if positive_revenue
                    else 0
                ),
            })
        with summary_col:
            st.markdown("#### Revenue group summary")
            st.dataframe(
                pd.DataFrame(class_summary),
                width="stretch",
                hide_index=True,
                column_config={
                    "Revenue (₦)": st.column_config.NumberColumn(
                        format="₦%.2f"
                    ),
                    "Actual revenue share": st.column_config.NumberColumn(
                        format="%.1f%%"
                    ),
                },
            )

    st.markdown("### Sales patterns")
    demand_pattern_order = [
        DEMAND_PATTERN_LABELS[class_name]
        for class_name in ["X", "Y", "Z", "Insufficient history", "No demand"]
    ]
    pattern_counts = (
        analysis["demand_pattern"]
        .value_counts()
        .reindex(demand_pattern_order, fill_value=0)
        .rename_axis("Sales pattern")
        .reset_index(name="Products")
    )
    demand_figure = px.bar(
        pattern_counts,
        x="Sales pattern",
        y="Products",
        color="Sales pattern",
        color_discrete_map={
            "Steady sales": "#168A72",
            "Changing sales": "#D99A22",
            "Unpredictable sales": "#C2413B",
            "Limited sales history": "#64748B",
            "No sales in chosen dates": "#94A3B8",
        },
        title=f"Products by {interval.lower()} sales pattern",
    )
    demand_figure.update_layout(showlegend=False)
    st.plotly_chart(demand_figure, width="stretch")

    st.markdown("### Product action guide")
    matrix_products = analysis[
        analysis["revenue_group"].isin(
            [REVENUE_GROUP_LABELS[key] for key in ["A", "B", "C"]]
        )
        & analysis["demand_pattern"].isin(
            [DEMAND_PATTERN_LABELS[key] for key in ["X", "Y", "Z"]]
        )
    ]
    matrix = pd.crosstab(
        matrix_products["revenue_group"],
        matrix_products["demand_pattern"],
    ).reindex(
        index=[REVENUE_GROUP_LABELS[key] for key in ["A", "B", "C"]],
        columns=[DEMAND_PATTERN_LABELS[key] for key in ["X", "Y", "Z"]],
        fill_value=0,
    )
    matrix.index.name = "Revenue group"
    matrix_col, action_col = st.columns([1, 2])
    with matrix_col:
        st.dataframe(matrix, width="stretch")
        st.caption(
            "Products without positive revenue, sales, or enough history are "
            "kept outside this guide."
        )
    with action_col:
        action_rows = [
            {
                "Revenue group": REVENUE_GROUP_LABELS[combination[0]],
                "Sales pattern": DEMAND_PATTERN_LABELS[combination[1]],
                "Products": int(
                    (
                        (analysis["abc_class"] == combination[0])
                        & (analysis["xyz_class"] == combination[1])
                    ).sum()
                ),
                "Suggested handling": recommendation,
            }
            for combination, recommendation in PRODUCT_ACTION_RECOMMENDATIONS.items()
        ]
        st.dataframe(
            pd.DataFrame(action_rows),
            width="stretch",
            hide_index=True,
        )

    st.markdown("### Product detail and export")
    filter_cols = st.columns([2, 2, 1, 1])
    with filter_cols[0]:
        search = st.text_input(
            "Search products",
            placeholder="Name or product ID",
            key="product_abc_xyz_search",
        ).strip()
    categories = ["All categories"] + sorted(
        analysis["product_category"].fillna("Unclassified").unique().tolist()
    )
    with filter_cols[1]:
        selected_category = st.selectbox(
            "Category",
            categories,
            key="product_abc_xyz_category",
        )
    with filter_cols[2]:
        selected_revenue_group = st.selectbox(
            "Revenue group",
            ["All groups"] + list(REVENUE_GROUP_LABELS.values()),
            key="product_revenue_group_filter",
        )
    with filter_cols[3]:
        selected_demand_pattern = st.selectbox(
            "Sales pattern",
            ["All patterns"] + list(DEMAND_PATTERN_LABELS.values()),
            key="product_demand_pattern_filter",
        )

    filtered = analysis.copy()
    if search:
        filtered = filtered[
            filtered["product_name"].str.contains(search, case=False, na=False)
            | filtered["product_id"].astype(str).str.contains(
                search,
                case=False,
                na=False,
            )
        ]
    if selected_category != "All categories":
        filtered = filtered[
            filtered["product_category"].fillna("Unclassified")
            == selected_category
        ]
    if selected_revenue_group != "All groups":
        filtered = filtered[
            filtered["revenue_group"] == selected_revenue_group
        ]
    if selected_demand_pattern != "All patterns":
        filtered = filtered[
            filtered["demand_pattern"] == selected_demand_pattern
        ]

    average_demand_label = "week" if interval == "Weekly" else "month"
    display_columns = [
        "product_id",
        "product_name",
        "product_category",
        "product_status",
        "units_sold",
        "order_count",
        "total_revenue",
        "revenue_share_pct",
        "cumulative_revenue_share_pct",
        "revenue_group",
        "average_period_demand",
        "demand_cv",
        "demand_period_count",
        "demand_pattern",
        "product_profile",
        "recommendation",
    ]
    export_data = filtered[display_columns].rename(columns={
        "product_id": "Product ID",
        "product_name": "Product",
        "product_category": "Category",
        "product_status": "Status",
        "units_sold": "Positive units sold",
        "order_count": "Orders",
        "total_revenue": "Revenue (NGN)",
        "revenue_share_pct": "Revenue share (%)",
        "cumulative_revenue_share_pct": "Cumulative revenue share (%)",
        "revenue_group": "Revenue group",
        "average_period_demand": f"Average units per {average_demand_label}",
        "demand_cv": "Sales variation score",
        "demand_period_count": "Sales periods",
        "demand_pattern": "Sales pattern",
        "product_profile": "Product summary",
        "recommendation": "Suggested action",
    })
    export_data.insert(0, "Demand interval", interval)
    export_data.insert(1, "Analysis start date", start_date.isoformat())
    export_data.insert(2, "Analysis end date", end_date.isoformat())
    st.dataframe(
        filtered[display_columns],
        width="stretch",
        hide_index=True,
        column_config={
            "product_status": st.column_config.TextColumn("Status"),
            "units_sold": st.column_config.NumberColumn(
                "Positive units sold",
                format="%d",
            ),
            "order_count": st.column_config.NumberColumn(
                "Orders",
                format="%d",
            ),
            "total_revenue": st.column_config.NumberColumn(
                "Revenue (₦)",
                format="₦%.2f",
            ),
            "revenue_share_pct": st.column_config.NumberColumn(
                "Revenue share",
                format="%.1f%%",
            ),
            "cumulative_revenue_share_pct": st.column_config.NumberColumn(
                "Cumulative share",
                format="%.1f%%",
            ),
            "average_period_demand": st.column_config.NumberColumn(
                f"Average units / {average_demand_label}",
                format="%.2f",
            ),
            "demand_cv": st.column_config.NumberColumn(
                "Sales variation score",
                format="%.2f",
            ),
            "demand_period_count": st.column_config.NumberColumn(
                "Demand periods",
                format="%d",
            ),
            "revenue_group": st.column_config.TextColumn("Revenue group"),
            "demand_pattern": st.column_config.TextColumn("Sales pattern"),
            "product_profile": st.column_config.TextColumn("Product summary"),
        },
    )
    st.download_button(
        "Download Product Analysis",
        data=export_data.to_csv(index=False).encode("utf-8"),
        file_name=(
            f"product_intelligence_{interval.lower()}_"
            f"{start_date:%Y%m%d}_{end_date:%Y%m%d}.csv"
        ),
        mime="text/csv",
        key="download_product_abc_xyz",
    )
    st.caption("Sales patterns guide review; they are not reorder quantities.")
