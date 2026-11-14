# -*- coding: utf-8 -*-
"""Create the daily inventory snapshot fact from the warehouse stock tables."""

from __future__ import annotations

import pandas as pd

from db_setup import get_dw_engine, get_postgres_engine


def main() -> None:
    pg_engine = get_postgres_engine("logistics_purchasing")
    dw_engine = get_dw_engine()

    inventory = pd.read_sql(
        """
        SELECT
            warehouse_id,
            product_id,
            batch_no,
            expiry_date,
            on_hand_qty,
            reserved_qty,
            available_qty,
            updated_at
        FROM inventory_balance
        """,
        pg_engine,
    )
    inventory["snapshot_ts"] = pd.to_datetime(inventory["updated_at"], errors="coerce").fillna(pd.Timestamp.now())
    inventory["date_dim_id"] = inventory["snapshot_ts"].dt.strftime("%Y%m%d").astype("Int64")
    inventory["time_dim_id"] = inventory["snapshot_ts"].dt.strftime("%H%M").astype("Int64")

    dim_warehouse = pd.read_sql("SELECT warehouse_id, warehouse_dim_id FROM dw.dim_warehouse", dw_engine)
    dim_product = pd.read_sql("SELECT product_id, product_dim_id FROM dw.dim_product", dw_engine)
    dim_batch = pd.read_sql("SELECT batch_no, product_id, batch_dim_id FROM dw.dim_batch", dw_engine)

    inventory = (
        inventory.merge(dim_warehouse, on="warehouse_id", how="left")
        .merge(dim_product, on="product_id", how="left")
        .merge(dim_batch, on=["batch_no", "product_id"], how="left")
    )

    fact = pd.DataFrame(
        {
            "date_dim_id": inventory["date_dim_id"].astype(int),
            "time_dim_id": inventory["time_dim_id"].astype(int),
            "warehouse_dim_id": inventory["warehouse_dim_id"].fillna(-1).astype(int),
            "product_dim_id": inventory["product_dim_id"].fillna(-1).astype(int),
            "batch_dim_id": inventory["batch_dim_id"].fillna(-1).astype(int),
            "on_hand_qty": inventory["on_hand_qty"].fillna(0).astype(float).round(3),
            "reserved_qty": inventory["reserved_qty"].fillna(0).astype(float).round(3),
            "available_qty": inventory["available_qty"].fillna(0).astype(float).round(3),
            "snapshot_datetime": inventory["snapshot_ts"],
        }
    )

    fact.to_sql(
        name="fact_inventory_daily_snapshot",
        con=dw_engine,
        schema="dw",
        if_exists="replace",
        index=False,
        chunksize=1000,
        method="multi",
    )

    print(f"Đã nạp {len(fact)} dòng vào dw.fact_inventory_daily_snapshot")


if __name__ == "__main__":
    main()
