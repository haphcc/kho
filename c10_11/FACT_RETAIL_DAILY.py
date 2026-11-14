from __future__ import annotations

import numpy as np
import pandas as pd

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
        "SELECT DISTINCT store_id, store_dim_id FROM dw.dim_store",
        dw_engine,
    )
    dim_customer = pd.read_sql(
        "SELECT DISTINCT customer_id, customer_dim_id, member_level FROM dw.dim_customer",
        dw_engine,
    )

    order_profit = (
        items.assign(item_profit=items["line_amount"] - items["cost_amount"])
        .groupby("order_id", as_index=False)
        .agg(order_profit=("item_profit", "sum"))
    )

    orders_cleaned = orders.merge(order_profit, on="order_id", how="left")
    orders_cleaned["order_ts"] = pd.to_datetime(orders_cleaned["order_datetime"], errors="coerce")
    orders_cleaned["date_dim_id"] = orders_cleaned["order_ts"].dt.strftime("%Y%m%d").astype("Int64")
    orders_cleaned["is_cancelled"] = np.where(
        orders_cleaned["order_status"].isin(["CANCELLED", "RETURNED"]), 1, 0
    )

    orders_joined = orders_cleaned.merge(dim_store, on="store_id", how="left").merge(dim_customer, on="customer_id", how="left")
    orders_joined["store_dim_id"] = orders_joined["store_dim_id"].fillna(-1).astype(int)
    orders_joined["is_win_member"] = np.where(
        orders_joined["member_level"].notna() & (orders_joined["member_level"] != "STANDARD"), 1, 0
    )

    orders_valid = orders_joined.assign(
        valid_net_amount=np.where(orders_joined["is_cancelled"] == 0, orders_joined["net_amount"], 0.0),
        valid_discount=np.where(orders_joined["is_cancelled"] == 0, orders_joined["discount_amount"], 0.0),
        valid_profit=np.where(orders_joined["is_cancelled"] == 0, orders_joined["order_profit"].fillna(0), 0.0),
    )

    fact = (
        orders_valid.groupby(["date_dim_id", "store_dim_id"], as_index=False)
        .agg(
            total_orders_daily=("order_id", "nunique"),
            total_revenue_daily=("valid_net_amount", "sum"),
            total_discount_daily=("valid_discount", "sum"),
            total_profit_daily=("valid_profit", "sum"),
            total_customers_daily=("customer_id", "nunique"),
            win_member_orders_daily=("is_win_member", "sum"),
            cancelled_orders_daily=("is_cancelled", "sum"),
        )
    )

    valid_orders = np.maximum(fact["total_orders_daily"] - fact["cancelled_orders_daily"], 1)
    fact["avg_order_value_daily"] = (fact["total_revenue_daily"] / valid_orders).round(2)
    fact["total_revenue_daily"] = fact["total_revenue_daily"].round(2)
    fact["total_discount_daily"] = fact["total_discount_daily"].round(2)
    fact["total_profit_daily"] = fact["total_profit_daily"].round(2)
    return fact


def main() -> None:
    fact = build_fact_retail_daily()
    dw_engine = get_dw_engine()
    fact.to_sql(
        name="fact_retail_daily",
        con=dw_engine,
        schema="dw",
        if_exists="replace",
        index=False,
        chunksize=1000,
        method="multi",
    )

    df_check = pd.read_sql("SELECT * FROM dw.fact_retail_daily LIMIT 15", dw_engine)
    print(f"Đã đổ thành công {len(fact)} dòng vào dw.fact_retail_daily:")
    print(df_check.to_string(index=False))


if __name__ == "__main__":
    main()
