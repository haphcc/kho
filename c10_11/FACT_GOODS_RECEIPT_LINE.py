# -*- coding: utf-8 -*-
"""Load the goods receipt fact from the logistics source system into dw."""

from __future__ import annotations

import pandas as pd

from db_setup import get_dw_engine, get_postgres_engine


def main() -> None:
    pg_engine = get_postgres_engine("logistics_purchasing")
    dw_engine = get_dw_engine()

    goods_receipts = pd.read_sql(
        """
        SELECT
            receipt_id,
            warehouse_id,
            receipt_datetime,
            receipt_number
        FROM goods_receipts
        """,
        pg_engine,
    )
    receipt_items = pd.read_sql(
        """
        SELECT
            receipt_item_id,
            receipt_id,
            product_id,
            batch_no,
            expiry_date,
            received_qty,
            accepted_qty,
            rejected_qty,
            unit_cost
        FROM goods_receipt_items
        """,
        pg_engine,
    )

    dim_warehouse = pd.read_sql(
        "SELECT warehouse_id, warehouse_dim_id FROM dw.dim_warehouse",
        dw_engine,
    )
    dim_product = pd.read_sql(
        "SELECT product_id, product_dim_id FROM dw.dim_product",
        dw_engine,
    )
    dim_batch = pd.read_sql(
        "SELECT batch_no, product_id, batch_dim_id FROM dw.dim_batch",
        dw_engine,
    )

    data = receipt_items.merge(goods_receipts[["receipt_id", "warehouse_id", "receipt_datetime"]], on="receipt_id", how="left")
    data["receipt_ts"] = pd.to_datetime(data["receipt_datetime"], errors="coerce")

    data = (
        data.merge(dim_warehouse, on="warehouse_id", how="left")
        .merge(dim_product, on="product_id", how="left")
        .merge(dim_batch, on=["batch_no", "product_id"], how="left")
    )

    fact = pd.DataFrame(
        {
            "date_dim_id": data["receipt_ts"].dt.strftime("%Y%m%d").astype("Int64"),
            "time_dim_id": data["receipt_ts"].dt.strftime("%H%M").astype("Int64"),
            "warehouse_dim_id": data["warehouse_dim_id"].fillna(-1).astype(int),
            "product_dim_id": data["product_dim_id"].fillna(-1).astype(int),
            "batch_dim_id": data["batch_dim_id"].fillna(-1).astype(int),
            "receipt_item_id": data["receipt_item_id"].astype(str),
            "received_qty": data["received_qty"].fillna(0).astype(float).round(3),
            "accepted_qty": data["accepted_qty"].fillna(0).astype(float).round(3),
            "rejected_qty": data["rejected_qty"].fillna(0).astype(float).round(3),
            "unit_cost": data["unit_cost"].fillna(0).astype(float).round(2),
            "line_total_amount": (data["accepted_qty"].fillna(0) * data["unit_cost"].fillna(0)).astype(float).round(2),
        }
    )

    fact.to_sql(
        name="fact_goods_receipt_line",
        con=dw_engine,
        schema="dw",
        if_exists="replace",
        index=False,
        chunksize=1000,
        method="multi",
    )

    print(f"Đã nạp {len(fact)} dòng vào dw.fact_goods_receipt_line")


if __name__ == "__main__":
    main()
