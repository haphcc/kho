# -*- coding: utf-8 -*-
"""
FACT_SALES_TRANSACTION: Nạp dữ liệu giao dịch bán lẻ đa kênh vào Data Warehouse (dw.fact_sales_transaction)
Tuân thủ thiết kế Câu 8 (Bảng 0 trong tài liệu thiết kế kho dữ liệu WinCommerce).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import sqlalchemy as sa
from sqlalchemy import types

from db_setup import get_dw_engine, get_sql_server_engine


def build_fact_sales_transaction() -> pd.DataFrame:
    sql_engine = get_sql_server_engine("multichannel_sales")
    dw_engine = get_dw_engine()

    orders = pd.read_sql(
        """
        SELECT
            order_id,
            customer_id,
            store_id,
            channel,
            order_datetime,
            order_status,
            gross_amount,
            discount_amount,
            net_amount
        FROM sales_orders
        """,
        sql_engine,
    )
    items = pd.read_sql(
        """
        SELECT
            order_item_id,
            order_id,
            product_id,
            promotion_id,
            quantity,
            unit_price,
            gross_amount,
            discount_amount,
            tax_amount,
            cost_amount,
            line_amount
        FROM sales_order_items
        """,
        sql_engine,
    )

    dim_store = pd.read_sql(
        "SELECT DISTINCT store_id, store_dim_id FROM dw.dim_store WHERE is_current = TRUE",
        dw_engine,
    )
    dim_product = pd.read_sql(
        "SELECT DISTINCT product_id, product_dim_id FROM dw.dim_product",
        dw_engine,
    )
    dim_customer = pd.read_sql(
        "SELECT DISTINCT customer_id, customer_dim_id, member_level FROM dw.dim_customer WHERE is_current = TRUE",
        dw_engine,
    )
    dim_promotion = pd.read_sql(
        "SELECT DISTINCT promotion_id, promotion_dim_id FROM dw.dim_promotion",
        dw_engine,
    )

    # Chuẩn hóa kiểu chuỗi cho các trường dùng để join tra cứu SK
    orders["order_id"] = orders["order_id"].astype(str)
    orders["store_id"] = orders["store_id"].astype(str)
    orders["customer_id"] = orders["customer_id"].dropna().astype(np.int64).astype(str)

    items["order_id"] = items["order_id"].astype(str)
    items["product_id"] = items["product_id"].astype(str)
    items["promotion_id"] = items["promotion_id"].dropna().astype(np.int64).astype(str)

    dim_store["store_id"] = dim_store["store_id"].astype(str)
    dim_product["product_id"] = dim_product["product_id"].astype(str)
    dim_customer["customer_id"] = dim_customer["customer_id"].astype(str)
    dim_promotion["promotion_id"] = dim_promotion["promotion_id"].astype(str)

    sales = items.merge(
        orders[["order_id", "customer_id", "store_id", "channel", "order_datetime", "order_status"]],
        on="order_id",
        how="inner",
    )
    sales["order_ts"] = pd.to_datetime(sales["order_datetime"], errors="coerce")
    sales = sales.dropna(subset=["order_ts"]).copy()

    sales_joined = (
        sales.merge(dim_store[["store_id", "store_dim_id"]], on="store_id", how="left")
        .merge(dim_product[["product_id", "product_dim_id"]], on="product_id", how="left")
        .merge(dim_customer[["customer_id", "customer_dim_id", "member_level"]], on="customer_id", how="left")
        .merge(dim_promotion[["promotion_id", "promotion_dim_id"]], on="promotion_id", how="left")
    )

    fact = pd.DataFrame(
        {
            "date_dim_id": sales_joined["order_ts"].dt.strftime("%Y%m%d").astype(int),
            "time_dim_id": sales_joined["order_ts"].dt.strftime("%H%M").astype(int),
            "store_dim_id": sales_joined["store_dim_id"].fillna(-1).astype(int),
            "customer_dim_id": sales_joined["customer_dim_id"].fillna(-1).astype(int),
            "product_dim_id": sales_joined["product_dim_id"].fillna(-1).astype(int),
            "promotion_dim_id": sales_joined["promotion_dim_id"].fillna(-1).astype(int),
            "sales_order_id": sales_joined["order_id"].astype(str),
            "channel": sales_joined["channel"].fillna("UNKNOWN").astype(str),
            "quantity": sales_joined["quantity"].fillna(0).astype(float).round(2),
            "unit_price": sales_joined["unit_price"].fillna(0).astype(float).round(2),
            "discount_amount": sales_joined["discount_amount"].fillna(0).astype(float).round(2),
            "line_total_amount": sales_joined["line_amount"].fillna(0).astype(float).round(2),
            "line_cost_amount": sales_joined["cost_amount"].fillna(0).astype(float).round(2),
            "line_gross_profit": (
                sales_joined["line_amount"].fillna(0) - sales_joined["cost_amount"].fillna(0)
            ).astype(float).round(2),
            "is_cancelled": np.where(
                sales_joined["order_status"].isin(["CANCELLED", "RETURNED"]), 1, 0
            ),
            "is_win_member": np.where(
                sales_joined["member_level"].notna() & (sales_joined["member_level"] != "STANDARD"), 1, 0
            ),
        }
    )
    return fact


def main() -> None:
    fact = build_fact_sales_transaction()
    dw_engine = get_dw_engine()
    
    dtype_map = {
        "date_dim_id": types.Integer(),
        "time_dim_id": types.Integer(),
        "store_dim_id": types.BigInteger(),
        "customer_dim_id": types.BigInteger(),
        "product_dim_id": types.BigInteger(),
        "promotion_dim_id": types.BigInteger(),
        "sales_order_id": types.String(50),
        "channel": types.String(20),
        "quantity": types.Numeric(12, 2),
        "unit_price": types.Numeric(15, 2),
        "discount_amount": types.Numeric(15, 2),
        "line_total_amount": types.Numeric(15, 2),
        "line_cost_amount": types.Numeric(15, 2),
        "line_gross_profit": types.Numeric(15, 2),
        "is_cancelled": types.SmallInteger(),
        "is_win_member": types.SmallInteger(),
    }

    fact.to_sql(
        name="fact_sales_transaction",
        con=dw_engine,
        schema="dw",
        if_exists="replace",
        index=False,
        chunksize=1000,
        method="multi",
        dtype=dtype_map,
    )

    df_check = pd.read_sql("SELECT * FROM dw.fact_sales_transaction LIMIT 10", dw_engine)
    print(f"Đã nạp thành công {len(fact)} dòng vào dw.fact_sales_transaction:")
    print(df_check.to_string(index=False))


if __name__ == "__main__":
    main()
