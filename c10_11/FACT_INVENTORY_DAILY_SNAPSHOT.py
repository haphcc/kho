# -*- coding: utf-8 -*-
"""
FACT_INVENTORY_DAILY_SNAPSHOT: Nạp dữ liệu ảnh chụp tồn kho định kỳ cuối ngày vào Data Warehouse (dw.fact_inventory_daily_snapshot)
Tuân thủ thiết kế Câu 8 (Bảng 3 trong tài liệu thiết kế kho dữ liệu WinCommerce).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import sqlalchemy as sa
from sqlalchemy import types

from db_setup import get_dw_engine, get_postgres_engine


def build_fact_inventory_daily_snapshot() -> pd.DataFrame:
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
            reorder_point,
            unit_cost,
            last_updated
        FROM inventory_balance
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

    # Chuẩn hóa kiểu chuỗi cho các trường dùng để join
    inventory["warehouse_id"] = inventory["warehouse_id"].astype(str)
    inventory["product_id"] = inventory["product_id"].astype(str)
    inventory["batch_no"] = inventory["batch_no"].astype(str)

    dim_warehouse["warehouse_id"] = dim_warehouse["warehouse_id"].astype(str)
    dim_product["product_id"] = dim_product["product_id"].astype(str)
    dim_batch["product_id"] = dim_batch["product_id"].astype(str)
    dim_batch["batch_no"] = dim_batch["batch_no"].astype(str)

    # Tra cứu Surrogate Key từ các Dimension tương ứng
    inventory = (
        inventory.merge(dim_warehouse, on="warehouse_id", how="left")
        .merge(dim_product, on="product_id", how="left")
        .merge(dim_batch, on=["batch_no", "product_id"], how="left")
    )

    snapshot_ts = pd.to_datetime(inventory["last_updated"], errors="coerce").fillna(pd.Timestamp.now())
    on_hand = inventory["on_hand_qty"].fillna(0).astype(float).round(3)
    reserved = inventory["reserved_qty"].fillna(0).astype(float).round(3)
    available = (on_hand - reserved).round(3)
    reorder_pt = inventory["reorder_point"].fillna(0).astype(float).round(3)
    unit_c = inventory["unit_cost"].fillna(0).astype(float).round(2)
    inv_val = (on_hand * unit_c).round(2)
    below_flag = np.where(available <= reorder_pt, 1, 0)

    fact = pd.DataFrame(
        {
            "snapshot_date_dim_id": snapshot_ts.dt.strftime("%Y%m%d").astype(int),
            "product_dim_id": inventory["product_dim_id"].fillna(-1).astype(int),
            "warehouse_dim_id": inventory["warehouse_dim_id"].fillna(-1).astype(int),
            "batch_dim_id": inventory["batch_dim_id"].fillna(-1).astype(int),
            "on_hand_qty": on_hand,
            "reserved_qty": reserved,
            "available_qty": available,
            "reorder_point": reorder_pt,
            "unit_cost": unit_c,
            "inventory_value": inv_val,
            "below_reorder_flag": below_flag,
            "snapshot_count": 1,
        }
    )
    return fact


def main() -> None:
    fact = build_fact_inventory_daily_snapshot()
    dw_engine = get_dw_engine()

    dtype_map = {
        "snapshot_date_dim_id": types.Integer(),
        "product_dim_id": types.BigInteger(),
        "warehouse_dim_id": types.BigInteger(),
        "batch_dim_id": types.BigInteger(),
        "on_hand_qty": types.Numeric(12, 3),
        "reserved_qty": types.Numeric(12, 3),
        "available_qty": types.Numeric(12, 3),
        "reorder_point": types.Numeric(12, 3),
        "unit_cost": types.Numeric(15, 2),
        "inventory_value": types.Numeric(18, 2),
        "below_reorder_flag": types.SmallInteger(),
        "snapshot_count": types.Integer(),
    }

    fact.to_sql(
        name="fact_inventory_daily_snapshot",
        con=dw_engine,
        schema="dw",
        if_exists="replace",
        index=False,
        chunksize=1000,
        method="multi",
        dtype=dtype_map,
    )

    df_check = pd.read_sql("SELECT * FROM dw.fact_inventory_daily_snapshot LIMIT 10", dw_engine)
    print(f"Đã nạp thành công {len(fact)} dòng vào dw.fact_inventory_daily_snapshot:")
    print(df_check.to_string(index=False))


if __name__ == "__main__":
    main()
