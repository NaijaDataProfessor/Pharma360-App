
import pandas as pd
from sqlalchemy import text
from config.database import engine


# ==========================================
# 1. RETRIEVE ALL CUSTOMERS
# ==========================================

def get_all_customers():

    query = """
        SELECT
            customer_id,
            customer_name,
            rfm_score,
            customer_segment
        FROM public.vw_customer_segments
        ORDER BY customer_name;
    """

    return pd.read_sql(query, engine)


# ==========================================
# 2. RETRIEVE CUSTOMER PROFILE
# ==========================================

def get_customer_profile(customer_id):

    query = text("""
        SELECT *
        FROM public.vw_customer_segments
        WHERE customer_id = :customer_id;
    """)

    with engine.connect() as connection:

        result = connection.execute(
            query,
            {"customer_id": customer_id}
        )

        return pd.DataFrame(
            result.mappings().all()
        )


# ==========================================
# 3. RETRIEVE CUSTOMER SEGMENT SUMMARY
# ==========================================

def get_customer_segment_summary():

    query = """
        SELECT
            customer_segment,
            COUNT(*) AS total_customers
        FROM public.vw_customer_segments
        GROUP BY customer_segment
        ORDER BY total_customers DESC;
    """

    return pd.read_sql(query, engine)
