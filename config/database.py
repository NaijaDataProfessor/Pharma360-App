
import os
import pandas as pd
import streamlit as st

from sqlalchemy import create_engine, text
from dotenv import load_dotenv

# Load local environment variables
load_dotenv()

# Get database URL from local .env first
DATABASE_URL = os.getenv("DATABASE_URL")

# If unavailable, retrieve it from Streamlit Secrets
if not DATABASE_URL:
    try:
        DATABASE_URL = st.secrets["DATABASE_URL"]
    except (KeyError, FileNotFoundError):
        DATABASE_URL = None

# Validate database configuration
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL is missing. "
        "Configure it in your local .env file "
        "or Streamlit Cloud Secrets."
    )

# Create database connection
# Explicitly use the psycopg2 driver
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgresql://",
        "postgresql+psycopg2://",
        1
    )

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True
)


def test_connection():
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT current_database()")
        )
        return result.scalar()


def get_customer_segments():
    query = """
        SELECT *
        FROM public.vw_customer_segments;
    """
    return pd.read_sql(query, engine)
