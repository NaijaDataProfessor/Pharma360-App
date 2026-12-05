
import pandas as pd
from config.database import engine


def get_overview_kpis():

    query = """
        SELECT
            COALESCE(SUM(net_sales_ngn), 0) AS total_revenue,

            COUNT(DISTINCT order_id) AS total_orders,

            COUNT(DISTINCT customer_id) AS purchasing_customers,

            COALESCE(
                SUM(net_sales_ngn) /
                NULLIF(COUNT(DISTINCT order_id), 0),
                0
            ) AS average_order_value

        FROM public.sales_orders

        WHERE LOWER(TRIM(order_status)) = 'completed';
    """

    return pd.read_sql(query, engine)


def get_revenue_trend():

    query = """
        SELECT
            DATE_TRUNC('month', order_date)::DATE AS sales_month,

            SUM(net_sales_ngn) AS monthly_revenue,

            COUNT(DISTINCT order_id) AS total_orders

        FROM public.sales_orders

        WHERE LOWER(TRIM(order_status)) = 'completed'

        GROUP BY 1

        ORDER BY 1;
    """

    return pd.read_sql(query, engine)


def get_channel_performance():

    query = """
        SELECT
            sales_channel,

            SUM(net_sales_ngn) AS total_revenue,

            COUNT(DISTINCT order_id) AS total_orders

        FROM public.sales_orders

        WHERE LOWER(TRIM(order_status)) = 'completed'

        GROUP BY sales_channel

        ORDER BY total_revenue DESC;
    """

    return pd.read_sql(query, engine)


def get_segment_performance():

    query = """
        SELECT
            customer_segment,

            COUNT(*) AS total_customers,

            SUM(monetary) AS total_revenue

        FROM public.vw_customer_segments

        GROUP BY customer_segment

        ORDER BY total_revenue DESC;
    """

    return pd.read_sql(query, engine)


def get_top_products():

    query = """
        SELECT
            product_id,

            product_name,

            SUM(quantity) AS units_sold,

            SUM(line_net_sales_ngn) AS total_revenue

        FROM public.sales_order_items

        GROUP BY product_id, product_name

        ORDER BY total_revenue DESC

        LIMIT 10;
    """

    return pd.read_sql(query, engine)
