# -*- coding: utf-8 -*-
"""
Nạp đầy đủ 4 bảng FACT (dw.fact_sales_transaction, dw.fact_retail_daily,
dw.fact_goods_receipt_line, dw.fact_inventory_daily_snapshot) vào PostgreSQL [wincommerce_dw]
khớp chính xác 100% kiểu khóa Surrogate Key (date_dim_id dạng 'YY/MM/DD', time_dim_id dạng 'HH:MM',
và SCD Type 2 store_dim_id / customer_dim_id) của 9 bảng dw.dim_* đang có trên PostgreSQL.
"""

from __future__ import annotations

import json
import os
import sys
import numpy as np
import pandas as pd
import sqlalchemy as sa
from sqlalchemy import text, types

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
DB_DIR = os.path.join(ROOT_DIR, "database")
sys.path.insert(0, BASE_DIR)

from build_c12_dwh_data import parse_sql_inserts

PG_HOST = os.getenv("PG_HOST", "127.0.0.1")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_USER = os.getenv("PG_USER", "postgres")
PG_PASSWORD = os.getenv("PG_PASSWORD", "1")


def get_pg_engine(db_name: str) -> sa.Engine:
    return sa.create_engine(f"postgresql+psycopg2://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{db_name}")


def fmt_date_sk(ts_series: pd.Series) -> pd.Series:
    return ts_series.dt.strftime("%y/%m/%d").fillna("-1")


def fmt_time_sk(ts_series: pd.Series) -> pd.Series:
    return ts_series.dt.strftime("%H:%M").fillna("-1")


def load_all_facts():
    dw_eng = get_pg_engine("wincommerce_dw")
    lp_eng = get_pg_engine("logistics_purchasing")

    # Đọc các bảng DIM thực tế từ PostgreSQL wincommerce_dw
    dim_store = pd.read_sql("SELECT store_id, store_dim_id FROM dw.dim_store WHERE is_current = TRUE", dw_eng)
    dim_customer = pd.read_sql("SELECT customer_id, customer_dim_id, member_level FROM dw.dim_customer WHERE is_current = TRUE", dw_eng)
    dim_product = pd.read_sql("SELECT product_id, product_dim_id FROM dw.dim_product", dw_eng)
    dim_promotion = pd.read_sql("SELECT promotion_id, promotion_dim_id FROM dw.dim_promotion", dw_eng)
    dim_warehouse = pd.read_sql("SELECT warehouse_id, warehouse_dim_id FROM dw.dim_warehouse", dw_eng)
    dim_supplier = pd.read_sql("SELECT supplier_id, supplier_dim_id FROM dw.dim_supplier", dw_eng)
    dim_batch = pd.read_sql("SELECT batch_no, product_id, batch_dim_id FROM dw.dim_batch", dw_eng)

    for df, col in [
        (dim_store, "store_id"),
        (dim_customer, "customer_id"),
        (dim_product, "product_id"),
        (dim_promotion, "promotion_id"),
        (dim_warehouse, "warehouse_id"),
        (dim_supplier, "supplier_id"),
        (dim_batch, "product_id"),
        (dim_batch, "batch_no"),
    ]:
        df[col] = df[col].astype(str)

    # -------------------------------------------------------------------------
    # 1 & 2. FACT_SALES_TRANSACTION & FACT_RETAIL_DAILY (từ multichannel_sales)
    # -------------------------------------------------------------------------
    ms = parse_sql_inserts(os.path.join(DB_DIR, "multichannel_sales_data.sql"))
    orders = ms["sales_orders"].copy()
    items = ms["sales_order_items"].copy()

    orders["order_id"] = orders["order_id"].astype(str)
    orders["store_id"] = orders["store_id"].astype(str)
    orders["customer_id"] = orders["customer_id"].apply(lambda x: str(int(x)) if pd.notna(x) else None)

    items["order_id"] = items["order_id"].astype(str)
    items["product_id"] = items["product_id"].astype(str)
    items["promotion_id"] = items["promotion_id"].apply(lambda x: str(int(x)) if pd.notna(x) else None)

    sales = items.merge(
        orders[["order_id", "customer_id", "store_id", "channel", "order_datetime", "order_status"]],
        on="order_id",
        how="inner",
    )
    sales["order_ts"] = pd.to_datetime(sales["order_datetime"], errors="coerce")
    sales = sales.dropna(subset=["order_ts"]).copy()

    sj = (
        sales.merge(dim_store, on="store_id", how="left")
        .merge(dim_product, on="product_id", how="left")
        .merge(dim_customer, on="customer_id", how="left")
        .merge(dim_promotion, on="promotion_id", how="left")
    )

    fact_sales = pd.DataFrame(
        {
            "date_dim_id": fmt_date_sk(sj["order_ts"]),
            "time_dim_id": fmt_time_sk(sj["order_ts"]),
            "store_dim_id": sj["store_dim_id"].fillna(-1).astype(np.int64),
            "customer_dim_id": sj["customer_dim_id"].fillna(-1).astype(np.int64),
            "product_dim_id": sj["product_dim_id"].fillna(-1).astype(np.int64),
            "promotion_dim_id": sj["promotion_dim_id"].fillna(-1).astype(np.int64),
            "sales_order_id": sj["order_id"].astype(str),
            "channel": sj["channel"].fillna("UNKNOWN").astype(str),
            "quantity": sj["quantity"].fillna(0).astype(float).round(2),
            "unit_price": sj["unit_price"].fillna(0).astype(float).round(2),
            "discount_amount": sj["discount_amount"].fillna(0).astype(float).round(2),
            "line_total_amount": sj["line_amount"].fillna(0).astype(float).round(2),
            "line_cost_amount": sj["cost_amount"].fillna(0).astype(float).round(2),
            "line_gross_profit": (sj["line_amount"].fillna(0) - sj["cost_amount"].fillna(0)).astype(float).round(2),
            "is_cancelled": np.where(sj["order_status"].isin(["CANCELLED", "RETURNED"]), 1, 0),
            "is_win_member": np.where(sj["member_level"].notna() & (sj["member_level"] != "STANDARD"), 1, 0),
        }
    )

    fact_sales.to_sql(
        "fact_sales_transaction",
        dw_eng,
        schema="dw",
        if_exists="replace",
        index=False,
        method="multi",
        dtype={
            "date_dim_id": types.String(10),
            "time_dim_id": types.String(10),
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
        },
    )

    # FACT_RETAIL_DAILY
    order_profit = (
        items.assign(item_profit=items["line_amount"] - items["cost_amount"])
        .groupby("order_id", as_index=False)
        .agg(order_profit=("item_profit", "sum"))
    )
    oc = orders.merge(order_profit, on="order_id", how="left")
    oc["order_ts"] = pd.to_datetime(oc["order_datetime"], errors="coerce")
    oc["date_dim_id"] = fmt_date_sk(oc["order_ts"])
    oc["is_cancelled"] = np.where(oc["order_status"].isin(["CANCELLED", "RETURNED"]), 1, 0)
    oj = oc.merge(dim_store, on="store_id", how="left").merge(dim_customer, on="customer_id", how="left")
    oj["store_dim_id"] = oj["store_dim_id"].fillna(-1).astype(np.int64)
    oj["is_win_member"] = np.where(oj["member_level"].notna() & (oj["member_level"] != "STANDARD"), 1, 0)

    ov = oj.assign(
        valid_orders=np.where(oj["is_cancelled"] == 0, 1, 0),
        valid_net=np.where(oj["is_cancelled"] == 0, oj["net_amount"], 0.0),
        valid_disc=np.where(oj["is_cancelled"] == 0, oj["discount_amount"], 0.0),
        valid_prof=np.where(oj["is_cancelled"] == 0, oj["order_profit"].fillna(0), 0.0),
        valid_win=np.where((oj["is_cancelled"] == 0) & (oj["is_win_member"] == 1), 1, 0),
    )
    fact_daily = ov.groupby(["date_dim_id", "store_dim_id"], as_index=False).agg(
        total_orders_daily=("valid_orders", "sum"),
        total_revenue_daily=("valid_net", "sum"),
        total_discount_daily=("valid_disc", "sum"),
        total_profit_daily=("valid_prof", "sum"),
        total_customers_daily=("customer_id", "nunique"),
        win_member_orders_daily=("valid_win", "sum"),
        cancelled_orders_daily=("is_cancelled", "sum"),
    )
    fact_daily["total_revenue_daily"] = fact_daily["total_revenue_daily"].round(2)
    fact_daily["total_discount_daily"] = fact_daily["total_discount_daily"].round(2)
    fact_daily["total_profit_daily"] = fact_daily["total_profit_daily"].round(2)
    fact_daily["avg_order_value_daily"] = np.where(
        fact_daily["total_orders_daily"] > 0,
        (fact_daily["total_revenue_daily"] / fact_daily["total_orders_daily"]).round(2),
        0.0,
    )
    fact_daily["update_timestamp"] = pd.Timestamp.now()

    fact_daily.to_sql(
        "fact_retail_daily",
        dw_eng,
        schema="dw",
        if_exists="replace",
        index=False,
        method="multi",
        dtype={
            "date_dim_id": types.String(10),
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
        },
    )

    # -------------------------------------------------------------------------
    # 3. FACT_GOODS_RECEIPT_LINE (trực tiếp từ PostgreSQL logistics_purchasing!)
    # -------------------------------------------------------------------------
    gr_hdr = pd.read_sql("SELECT receipt_id, purchase_order_id, warehouse_id, receipt_number, receipt_datetime, status AS receipt_status FROM goods_receipts", lp_eng)
    gr_itm = pd.read_sql("SELECT receipt_item_id, receipt_id, po_item_id, product_id, batch_no, expiry_date, received_qty, accepted_qty, rejected_qty, unit_cost FROM goods_receipt_items", lp_eng)
    po_hdr = pd.read_sql("SELECT purchase_order_id, supplier_id, po_number, order_date, expected_delivery_date FROM purchase_orders", lp_eng)

    for df, cols in [
        (gr_hdr, ["receipt_id", "purchase_order_id", "warehouse_id"]),
        (gr_itm, ["receipt_id", "product_id", "batch_no"]),
        (po_hdr, ["purchase_order_id", "supplier_id"]),
    ]:
        for col in cols:
            df[col] = df[col].astype(str)

    gr = (
        gr_itm.merge(gr_hdr, on="receipt_id", how="left")
        .merge(po_hdr, on="purchase_order_id", how="left")
        .merge(dim_warehouse, on="warehouse_id", how="left")
        .merge(dim_product, on="product_id", how="left")
        .merge(dim_batch, on=["batch_no", "product_id"], how="left")
        .merge(dim_supplier, on="supplier_id", how="left")
    )

    rec_ts = pd.to_datetime(gr["receipt_datetime"], errors="coerce")
    ord_ts = pd.to_datetime(gr["order_date"], errors="coerce")
    exp_ts = pd.to_datetime(gr["expected_delivery_date"], errors="coerce")
    rec_qty = gr["received_qty"].fillna(0).astype(float).round(3)
    uc = gr["unit_cost"].fillna(0).astype(float).round(2)

    fact_gr = pd.DataFrame(
        {
            "receipt_date_dim_id": fmt_date_sk(rec_ts),
            "order_date_dim_id": fmt_date_sk(ord_ts),
            "expected_delivery_date_dim_id": fmt_date_sk(exp_ts),
            "receipt_time_dim_id": fmt_time_sk(rec_ts),
            "product_dim_id": gr["product_dim_id"].fillna(-1).astype(np.int64),
            "supplier_dim_id": gr["supplier_dim_id"].fillna(-1).astype(np.int64),
            "warehouse_dim_id": gr["warehouse_dim_id"].fillna(-1).astype(np.int64),
            "batch_dim_id": gr["batch_dim_id"].fillna(-1).astype(np.int64),
            "receipt_item_id": gr["receipt_item_id"].astype(np.int64),
            "receipt_number": gr["receipt_number"].astype(str),
            "po_number": gr["po_number"].fillna("UNKNOWN").astype(str),
            "po_item_id": gr["po_item_id"].fillna(-1).astype(np.int64),
            "receipt_status": gr["receipt_status"].fillna("UNKNOWN").astype(str),
            "received_qty": rec_qty,
            "accepted_qty": gr["accepted_qty"].fillna(0).astype(float).round(3),
            "rejected_qty": gr["rejected_qty"].fillna(0).astype(float).round(3),
            "unit_cost": uc,
            "received_amount": (rec_qty * uc).round(2),
            "receipt_line_count": 1,
        }
    )

    fact_gr.to_sql(
        "fact_goods_receipt_line",
        dw_eng,
        schema="dw",
        if_exists="replace",
        index=False,
        method="multi",
        dtype={
            "receipt_date_dim_id": types.String(10),
            "order_date_dim_id": types.String(10),
            "expected_delivery_date_dim_id": types.String(10),
            "receipt_time_dim_id": types.String(10),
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
        },
    )

    # -------------------------------------------------------------------------
    # 4. FACT_INVENTORY_DAILY_SNAPSHOT (trực tiếp từ PostgreSQL logistics_purchasing!)
    # -------------------------------------------------------------------------
    inv = pd.read_sql(
        "SELECT warehouse_id, product_id, batch_no, expiry_date, on_hand_qty, reserved_qty, available_qty, reorder_point, unit_cost, last_updated FROM inventory_balance",
        lp_eng,
    )
    for col in ["warehouse_id", "product_id", "batch_no"]:
        inv[col] = inv[col].astype(str)

    inv = (
        inv.merge(dim_warehouse, on="warehouse_id", how="left")
        .merge(dim_product, on="product_id", how="left")
        .merge(dim_batch, on=["batch_no", "product_id"], how="left")
    )

    snap_ts = pd.to_datetime(inv["last_updated"], errors="coerce").fillna(pd.Timestamp("2026-08-31"))
    on_hand = inv["on_hand_qty"].fillna(0).astype(float).round(3)
    res_q = inv["reserved_qty"].fillna(0).astype(float).round(3)
    avail = (on_hand - res_q).round(3)
    rp = inv["reorder_point"].fillna(0).astype(float).round(3)
    inv_uc = inv["unit_cost"].fillna(0).astype(float).round(2)

    fact_inv = pd.DataFrame(
        {
            "snapshot_date_dim_id": fmt_date_sk(snap_ts),
            "product_dim_id": inv["product_dim_id"].fillna(-1).astype(np.int64),
            "warehouse_dim_id": inv["warehouse_dim_id"].fillna(-1).astype(np.int64),
            "batch_dim_id": inv["batch_dim_id"].fillna(-1).astype(np.int64),
            "batch_no_raw": inv["batch_no"].astype(str),
            "on_hand_qty": on_hand,
            "reserved_qty": res_q,
            "available_qty": avail,
            "reorder_point": rp,
            "unit_cost": inv_uc,
            "inventory_value": (on_hand * inv_uc).round(2),
            "below_reorder_flag": np.where(avail <= rp, 1, 0),
            "snapshot_count": 1,
        }
    )

    fact_inv.to_sql(
        "fact_inventory_daily_snapshot",
        dw_eng,
        schema="dw",
        if_exists="replace",
        index=False,
        method="multi",
        dtype={
            "snapshot_date_dim_id": types.String(10),
            "product_dim_id": types.BigInteger(),
            "warehouse_dim_id": types.BigInteger(),
            "batch_dim_id": types.BigInteger(),
            "batch_no_raw": types.String(100),
            "on_hand_qty": types.Numeric(12, 3),
            "reserved_qty": types.Numeric(12, 3),
            "available_qty": types.Numeric(12, 3),
            "reorder_point": types.Numeric(12, 3),
            "unit_cost": types.Numeric(15, 2),
            "inventory_value": types.Numeric(18, 2),
            "below_reorder_flag": types.SmallInteger(),
            "snapshot_count": types.Integer(),
        },
    )

    # Ghi nhật ký vào etl_log.etl_run_log
    metrics = {
        "fact_sales_transaction": len(fact_sales),
        "fact_retail_daily": len(fact_daily),
        "fact_goods_receipt_line": len(fact_gr),
        "fact_inventory_daily_snapshot": len(fact_inv),
    }
    with dw_eng.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO etl_log.etl_run_log (process_name, completed_at, status, rows_processed)
                VALUES ('load_4_facts_postgres', CURRENT_TIMESTAMP, 'SUCCESS', CAST(:m AS JSONB))
                """
            ),
            {"m": json.dumps(metrics)},
        )

    print("=== ĐÃ NẠP THÀNH CÔNG 4 BẢNG FACT VÀO POSTGRESQL [wincommerce_dw.dw] ===")
    for k, v in metrics.items():
        print(f" [OK] dw.{k:<30}: {v:>6,} dòng")


if __name__ == "__main__":
    load_all_facts()
