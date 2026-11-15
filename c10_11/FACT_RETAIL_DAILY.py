# -*- coding: utf-8 -*-
"""
FACT_RETAIL_DAILY: Nạp dữ liệu doanh thu bán lẻ định kỳ theo ngày vào Data Warehouse (dw.fact_retail_daily)
Tuân thủ thiết kế Câu 8 (Bảng 1 trong tài liệu thiết kế kho dữ liệu WinCommerce).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import sqlalchemy as sa
from sqlalchemy import types

from db_setup import get_dw_engine, get_sql_server_engine


def build_fact_retail_daily() -> pd.DataFrame:
    sql_engine = get_sql_server_engine("multichannel_sales")
    dw_engine = get_dw_engine()

    orders = pd.read_sql(
        """
        SELECT
            order_id,
            customer_id,
            store_id,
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
            order_id,
            product_id,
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
    dim_customer = pd.read_sql(
        "SELECT DISTINCT customer_id, customer_dim_id, member_level FROM dw.dim_customer WHERE is_current = TRUE",
        dw_engine,
    )

    # Chuẩn hóa kiểu chuỗi cho các khóa dùng để join
    orders["order_id"] = orders["order_id"].astype(str)
    orders["store_id"] = orders["store_id"].astype(str)
    orders["customer_id"] = orders["customer_id"].dropna().astype(np.int64).astype(str)

    items["order_id"] = items["order_id"].astype(str)
    dim_store["store_id"] = dim_store["store_id"].astype(str)
    dim_customer["customer_id"] = dim_customer["customer_id"].astype(str)

    order_profit = (
        items.assign(item_profit=items["line_amount"] - items["cost_amount"])
        .groupby("order_id", as_index=False)
        .agg(order_profit=("item_profit", "sum"))
    )

    orders_cleaned = orders.merge(order_profit, on="order_id", how="left")
    orders_cleaned["order_ts"] = pd.to_datetime(orders_cleaned["order_datetime"], errors="coerce")
    orders_cleaned["date_dim_id"] = orders_cleaned["order_ts"].dt.strftime("%Y%m%d").astype(int)
    orders_cleaned["is_cancelled"] = np.where(
        orders_cleaned["order_status"].isin(["CANCELLED", "RETURNED"]), 1, 0
    )

    orders_joined = (
        orders_cleaned.merge(dim_store[["store_id", "store_dim_id"]], on="store_id", how="left")
        .merge(dim_customer[["customer_id", "customer_dim_id", "member_level"]], on="customer_id", how="left")
    )
    orders_joined["store_dim_id"] = orders_joined["store_dim_id"].fillna(-1).astype(int)
    orders_joined["is_win_member"] = np.where(
        orders_joined["member_level"].notna() & (orders_joined["member_level"] != "STANDARD"), 1, 0
    )

    orders_valid = orders_joined.assign(
        valid_orders_count=np.where(orders_joined["is_cancelled"] == 0, 1, 0),
        valid_net_amount=np.where(orders_joined["is_cancelled"] == 0, orders_joined["net_amount"], 0.0),
        valid_discount=np.where(orders_joined["is_cancelled"] == 0, orders_joined["discount_amount"], 0.0),
        valid_profit=np.where(orders_joined["is_cancelled"] == 0, orders_joined["order_profit"].fillna(0), 0.0),
        valid_win_member=np.where((orders_joined["is_cancelled"] == 0) & (orders_joined["is_win_member"] == 1), 1, 0),
    )

    fact = (
        orders_valid.groupby(["date_dim_id", "store_dim_id"], as_index=False)
        .agg(
            total_orders_daily=("valid_orders_count", "sum"),
            total_revenue_daily=("valid_net_amount", "sum"),
            total_discount_daily=("valid_discount", "sum"),
            total_profit_daily=("valid_profit", "sum"),
            total_customers_daily=("customer_id", "nunique"),
            win_member_orders_daily=("valid_win_member", "sum"),
            cancelled_orders_daily=("is_cancelled", "sum"),
        )
    )

    fact["total_revenue_daily"] = fact["total_revenue_daily"].round(2)
    fact["total_discount_daily"] = fact["total_discount_daily"].round(2)
    fact["total_profit_daily"] = fact["total_profit_daily"].round(2)

    # Giá trị giỏ hàng trung bình = Doanh thu thuần / Số đơn thành công
    fact["avg_order_value_daily"] = np.where(
        fact["total_orders_daily"] > 0,
        (fact["total_revenue_daily"] / fact["total_orders_daily"]).round(2),
        0.0,
    )
    # Thời điểm tiến trình batch cập nhật dữ liệu vào Data Mart
    fact["update_timestamp"] = pd.Timestamp.now()

    return fact


def main() -> None:
    fact = build_fact_retail_daily()
    dw_engine = get_dw_engine()

    dtype_map = {
        "date_dim_id": types.Integer(),
        "store_dim_id": types.BigInteger(),
        "total_orders_daily": types.Integer(),
        "total_revenue_daily": types.Numeric(18, 2),
        "total_discount_daily": types.Numeric(18, 2),
        "total_profit_daily": types.Numeric(18, 2),
        "total_customers_daily": types.Integer(),
        "win_member_orders_daily": types.Integer(),
        "cancelled_orders_daily": types.Integer(),
        "avg_order_value_daily": types.Numeric(15, 2),
        "update_timestamp": types.TIMESTAMP(),
    }

    fact.to_sql(
        name="fact_retail_daily",
        con=dw_engine,
        schema="dw",
        if_exists="replace",
        index=False,
        chunksize=1000,
        method="multi",
        dtype=dtype_map,
    )

    df_check = pd.read_sql("SELECT * FROM dw.fact_retail_daily LIMIT 10", dw_engine)
    print(f"Đã nạp thành công {len(fact)} dòng vào dw.fact_retail_daily:")
    print(df_check.to_string(index=False))


if __name__ == "__main__":
    main()
