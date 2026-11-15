import os
import urllib.parse
import sqlalchemy as sa
from sqlalchemy.engine import Engine

DW_DATABASE = os.getenv("DW_DATABASE", "wincommerce_dw")
SOURCE_PG_DATABASE = os.getenv("SOURCE_PG_DATABASE", "logistics_purchasing")
SQL_SERVER_DATABASE = os.getenv("SQL_SERVER_DATABASE", "multichannel_sales")

SQL_SERVER_INSTANCE = os.getenv("SQL_SERVER_INSTANCE", ".")
ODBC_DRIVER = os.getenv("ODBC_DRIVER", "ODBC Driver 18 for SQL Server")

PG_HOST = os.getenv("PG_HOST", "127.0.0.1")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_USER = os.getenv("PG_USER", "postgres")
PG_PASSWORD = os.getenv("PG_PASSWORD", "h$c4122005")


def get_sql_server_engine(db_name: str = SQL_SERVER_DATABASE) -> Engine:
    """Return a SQLAlchemy engine for the Microsoft SQL Server source database."""
    drivers_to_try = [ODBC_DRIVER, "ODBC Driver 18 for SQL Server", "SQL Server"]
    instances_to_try = [SQL_SERVER_INSTANCE, r".\SQLEXPRESS", "."]
    last_error = None

    for instance in instances_to_try:
        for driver in drivers_to_try:
            try:
                quoted_driver = urllib.parse.quote_plus(driver)
                url = (
                    f"mssql+pyodbc://@{instance}/{db_name}"
                    f"?driver={quoted_driver}"
                    "&trusted_connection=yes"
                    "&TrustServerCertificate=yes"
                )
                engine = sa.create_engine(url, fast_executemany=True)
                with engine.connect() as conn:
                    conn.execute(sa.text("SELECT 1"))
                return engine
            except Exception as exc:  # pragma: no cover - environment-dependent
                last_error = exc

    raise RuntimeError(f"Không thể kết nối SQL Server [{db_name}]: {last_error}")


def get_postgres_engine(db_name: str = SOURCE_PG_DATABASE) -> Engine:
    """Return a SQLAlchemy engine for the PostgreSQL source database."""
    quoted_password = urllib.parse.quote_plus(PG_PASSWORD)
    url = (
        f"postgresql+psycopg2://{PG_USER}:{quoted_password}@{PG_HOST}:{PG_PORT}/{db_name}"
    )
    return sa.create_engine(url)


def get_dw_engine(db_name: str = DW_DATABASE) -> Engine:
    """Return a SQLAlchemy engine for the PostgreSQL Data Warehouse database."""
    return get_postgres_engine(db_name)
