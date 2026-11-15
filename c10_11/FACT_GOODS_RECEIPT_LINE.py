# -*- coding: utf-8 -*-
"""
FACT_GOODS_RECEIPT_LINE: Nạp dữ liệu tiếp nhận và kiểm tra hàng nhập kho vào Data Warehouse (dw.fact_goods_receipt_line)
Tuân thủ thiết kế Câu 8 (Bảng 2 trong tài liệu thiết kế kho dữ liệu WinCommerce).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import sqlalchemy as sa
from sqlalchemy import types

from db_setup import get_dw_engine, get_postgres_engine


def build_fact_goods_receipt_line() -> pd.DataFrame:
    pg_engine = get_postgres_engine("logistics_purchasing")
    dw_engine = get_dw_engine()

    goods_receipts = pd.read_sql(
        """
        SELECT
            receipt_id,
            purchase_order_id,
            warehouse_id,
            receipt_number,
            receipt_datetime,
            status AS receipt_status
        FROM goods_receipts
        """,
        pg_engine,
    )
    receipt_items = pd.read_sql(
        """
        SELECT
            receipt_item_id,
            receipt_id,
            po_item_id,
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
    purchase_orders = pd.read_sql(
        """
        SELECT
            purchase_order_id,
            supplier_id,
            po_number,
            order_date,
            expected_delivery_date
        FROM purchase_orders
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
    dim_supplier = pd.read_sql(
        "SELECT supplier_id, supplier_dim_id FROM dw.dim_supplier",
        dw_engine,
    )

    # Chuẩn hóa kiểu chuỗi cho các trường dùng để join
    goods_receipts["receipt_id"] = goods_receipts["receipt_id"].astype(str)
    goods_receipts["purchase_order_id"] = goods_receipts["purchase_order_id"].astype(str)
    goods_receipts["warehouse_id"] = goods_receipts["warehouse_id"].astype(str)

    receipt_items["receipt_id"] = receipt_items["receipt_id"].astype(str)
    receipt_items["product_id"] = receipt_items["product_id"].astype(str)
    receipt_items["batch_no"] = receipt_items["batch_no"].astype(str)

    purchase_orders["purchase_order_id"] = purchase_orders["purchase_order_id"].astype(str)
    purchase_orders["supplier_id"] = purchase_orders["supplier_id"].astype(str)

    dim_warehouse["warehouse_id"] = dim_warehouse["warehouse_id"].astype(str)
    dim_product["product_id"] = dim_product["product_id"].astype(str)
    dim_batch["product_id"] = dim_batch["product_id"].astype(str)
    dim_batch["batch_no"] = dim_batch["batch_no"].astype(str)
    dim_supplier["supplier_id"] = dim_supplier["supplier_id"].astype(str)

    # Nối dữ liệu dòng nhận hàng với phiếu nhận và đơn đặt mua (PO)
    gr = receipt_items.merge(goods_receipts, on="receipt_id", how="left")
    gr = gr.merge(purchase_orders, on="purchase_order_id", how="left")

    # Tra cứu các Dimension để lấy Surrogate Key
    gr = (
        gr.merge(dim_warehouse, on="warehouse_id", how="left")
        .merge(dim_product, on="product_id", how="left")
        .merge(dim_batch, on=["batch_no", "product_id"], how="left")
        .merge(dim_supplier, on="supplier_id", how="left")
    )

    receipt_ts = pd.to_datetime(gr["receipt_datetime"], errors="coerce")
    order_ts = pd.to_datetime(gr["order_date"], errors="coerce")
    exp_deliv_ts = pd.to_datetime(gr["expected_delivery_date"], errors="coerce")

    received_qty = gr["received_qty"].fillna(0).astype(float).round(3)
    unit_cost = gr["unit_cost"].fillna(0).astype(float).round(2)
    received_amount = (received_qty * unit_cost).round(2)

    fact = pd.DataFrame(
        {
            "receipt_date_dim_id": receipt_ts.dt.strftime("%Y%m%d").astype(int),
            "order_date_dim_id": order_ts.dt.strftime("%Y%m%d").fillna(-1).astype(int),
            "expected_delivery_date_dim_id": exp_deliv_ts.dt.strftime("%Y%m%d").fillna(-1).astype(int),
            "receipt_time_dim_id": receipt_ts.dt.strftime("%H%M").astype(int),
            "product_dim_id": gr["product_dim_id"].fillna(-1).astype(int),
            "supplier_dim_id": gr["supplier_dim_id"].fillna(-1).astype(int),
            "warehouse_dim_id": gr["warehouse_dim_id"].fillna(-1).astype(int),
            "batch_dim_id": gr["batch_dim_id"].fillna(-1).astype(int),
            "receipt_item_id": gr["receipt_item_id"].astype(np.int64),
            "receipt_number": gr["receipt_number"].astype(str),
            "po_number": gr["po_number"].fillna("UNKNOWN").astype(str),
            "po_item_id": gr["po_item_id"].fillna(-1).astype(np.int64),
            "receipt_status": gr["receipt_status"].fillna("UNKNOWN").astype(str),
            "received_qty": received_qty,
            "accepted_qty": gr["accepted_qty"].fillna(0).astype(float).round(3),
            "rejected_qty": gr["rejected_qty"].fillna(0).astype(float).round(3),
            "unit_cost": unit_cost,
            "received_amount": received_amount,
            "receipt_line_count": 1,
        }
    )
    return fact


def main() -> None:
    fact = build_fact_goods_receipt_line()
    dw_engine = get_dw_engine()

    dtype_map = {
        "receipt_date_dim_id": types.Integer(),
        "order_date_dim_id": types.Integer(),
        "expected_delivery_date_dim_id": types.Integer(),
        "receipt_time_dim_id": types.Integer(),
        "product_dim_id": types.BigInteger(),
        "supplier_dim_id": types.BigInteger(),
        "warehouse_dim_id": types.BigInteger(),
        "batch_dim_id": types.BigInteger(),
        "receipt_item_id": types.BigInteger(),
        "receipt_number": types.String(50),
        "po_number": types.String(50),
        "po_item_id": types.BigInteger(),
        "receipt_status": types.String(15),
        "received_qty": types.Numeric(12, 3),
        "accepted_qty": types.Numeric(12, 3),
        "rejected_qty": types.Numeric(12, 3),
        "unit_cost": types.Numeric(15, 2),
        "received_amount": types.Numeric(18, 2),
        "receipt_line_count": types.Integer(),
    }

    fact.to_sql(
        name="fact_goods_receipt_line",
        con=dw_engine,
        schema="dw",
        if_exists="replace",
        index=False,
        chunksize=1000,
        method="multi",
        dtype=dtype_map,
    )

    df_check = pd.read_sql("SELECT * FROM dw.fact_goods_receipt_line LIMIT 10", dw_engine)
    print(f"Đã nạp thành công {len(fact)} dòng vào dw.fact_goods_receipt_line:")
    print(df_check.to_string(index=False))


if __name__ == "__main__":
    main()
