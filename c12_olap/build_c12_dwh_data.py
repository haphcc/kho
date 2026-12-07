# -*- coding: utf-8 -*-
"""
Xây dựng dữ liệu Kho dữ liệu WinCommerce (9 bảng DIM + 4 bảng FACT) phục vụ Câu 12 (OLAP Power BI)
Bám sát 100% logic ETL của Câu 9, Câu 10 (load_dimensions.py) và Câu 11 (FACT_*.py)
trên tập dữ liệu thực tế của nhóm tại thư mục database/.
"""

from __future__ import annotations

import os
import re
from datetime import date, timedelta
import numpy as np
import pandas as pd
import duckdb

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
DB_DIR = os.path.join(ROOT_DIR, "database")
DATA_OUT_DIR = os.path.join(BASE_DIR, "data_dw")
DUCKDB_OUT_PATH = os.path.join(BASE_DIR, "wincommerce_dw_c12.duckdb")

FIXED_VIETNAM_HOLIDAYS = {(1, 1), (4, 30), (5, 1), (9, 2)}


def parse_sql_inserts(filepath: str) -> dict[str, pd.DataFrame]:
    """Đọc và phân tách chính xác toàn bộ câu lệnh INSERT INTO từ file SQL nguồn."""
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    lines = [
        ln for ln in content.splitlines()
        if not ln.strip().startswith("--") and ln.strip().upper() != "GO"
    ]
    clean = "\n".join(lines)
    stmts = clean.split(";")
    tables: dict[str, dict] = {}

    for stmt in stmts:
        stmt = stmt.strip()
        m = re.match(r"INSERT\s+INTO\s+(\w+)\s*\(([^)]+)\)\s*VALUES\s*(.*)", stmt, re.I | re.S)
        if not m:
            continue
        tbl = m.group(1).lower()
        cols = [c.strip() for c in m.group(2).split(",")]
        vals_str = m.group(3).strip()

        rows = []
        i = 0
        n = len(vals_str)
        while i < n:
            while i < n and vals_str[i] != "(":
                i += 1
            if i >= n:
                break
            i += 1
            row = []
            while i < n:
                while i < n and vals_str[i] in " \t\r\n":
                    i += 1
                if i < n and vals_str[i] == ")":
                    i += 1
                    break
                if vals_str[i : i + 2] in ("N'", "n'") or vals_str[i] == "'":
                    i += 2 if vals_str[i] in ("N", "n") else 1
                    buf = []
                    while i < n:
                        if vals_str[i] == "'":
                            if i + 1 < n and vals_str[i + 1] == "'":
                                buf.append("'")
                                i += 2
                            else:
                                i += 1
                                break
                        else:
                            buf.append(vals_str[i])
                            i += 1
                    row.append("".join(buf))
                else:
                    start = i
                    while i < n and vals_str[i] not in (",", ")"):
                        i += 1
                    tok = vals_str[start:i].strip()
                    if tok.upper() == "NULL":
                        row.append(None)
                    elif re.match(r"^-?\d+$", tok):
                        row.append(int(tok))
                    elif re.match(r"^-?\d+\.\d+$", tok):
                        row.append(float(tok))
                    else:
                        row.append(tok)
                while i < n and vals_str[i] in " \t\r\n":
                    i += 1
                if i < n and vals_str[i] == ",":
                    i += 1
            rows.append(row)

        if tbl not in tables:
            tables[tbl] = {"cols": cols, "rows": []}
        tables[tbl]["rows"].extend(rows)

    pk_map = {
        "regions": "region_id",
        "stores": "store_id",
        "categories": "category_id",
        "products": "product_id",
        "promotions": "promotion_id",
        "customers": "customer_id",
        "sales_orders": "order_id",
        "sales_order_items": "order_item_id",
        "payments": "payment_id",
        "suppliers": "supplier_id",
        "warehouses": "warehouse_id",
        "purchase_orders": "purchase_order_id",
        "purchase_order_items": "po_item_id",
        "goods_receipts": "receipt_id",
        "goods_receipt_items": "receipt_item_id",
        "stock_movements": "movement_id",
        "inventory_counts": "count_id",
        "inventory_count_items": "count_item_id",
    }

    dfs = {}
    for tbl, data in tables.items():
        df = pd.DataFrame(data["rows"], columns=data["cols"])
        if tbl in pk_map and pk_map[tbl] not in df.columns:
            df.insert(0, pk_map[tbl], range(1, len(df) + 1))
        dfs[tbl] = df
    return dfs


def build_all_dw_tables() -> dict[str, pd.DataFrame]:
    os.makedirs(DATA_OUT_DIR, exist_ok=True)
    ms = parse_sql_inserts(os.path.join(DB_DIR, "multichannel_sales_data.sql"))
    lp = parse_sql_inserts(os.path.join(DB_DIR, "logistics_purchasing_data.sql"))

    # 1. dim_date (2025-01-01 -> 2030-12-31)
    date_records = []
    curr = date(2025, 1, 1)
    end = date(2030, 12, 31)
    while curr <= end:
        q = (curr.month - 1) // 3 + 1
        date_records.append(
            {
                "date_dim_id": int(curr.strftime("%Y%m%d")),
                "full_date": curr.isoformat(),
                "day": curr.day,
                "day_of_week": curr.isoweekday(),
                "week": curr.isocalendar()[1],
                "month": curr.month,
                "month_label": f"Tháng {curr.month:02d}",
                "year_month": f"{curr.year}-{curr.month:02d}",
                "quarter": q,
                "quarter_label": f"Quý {q}",
                "year_quarter": f"{curr.year} - Q{q}",
                "year_quarter_sort": curr.year * 10 + q,
                "year": curr.year,
                "is_weekend": curr.isoweekday() in (6, 7),
                "is_holiday": (curr.month, curr.day) in FIXED_VIETNAM_HOLIDAYS,
            }
        )
        curr += timedelta(days=1)
    dim_date = pd.DataFrame(date_records)

    # 2. dim_time
    time_records = []
    for h in range(24):
        for m in range(60):
            if 5 <= h < 12:
                period = "Morning"
            elif 12 <= h < 17:
                period = "Afternoon"
            elif 17 <= h < 21:
                period = "Evening"
            else:
                period = "Night"
            time_records.append(
                {
                    "time_dim_id": h * 100 + m,
                    "hour": h,
                    "minute": m,
                    "time_label": f"{h:02d}:{m:02d}",
                    "time_period": period,
                    "is_peak_hour": (7 <= h <= 9) or (17 <= h <= 19),
                }
            )
    dim_time = pd.DataFrame(time_records)

    # 3. dim_store
    df_stores = ms["stores"][["store_id", "store_code", "store_name", "store_type", "region_id", "province", "district", "status"]].copy()
    df_regions = ms["regions"][["region_id", "region_name"]].copy()
    dim_store = df_stores.merge(df_regions, on="region_id", how="left")
    dim_store["region_name"] = dim_store["region_name"].fillna("Unknown")
    dim_store = dim_store.dropna(subset=["store_id"]).drop_duplicates(subset=["store_id"]).reset_index(drop=True)
    dim_store.insert(0, "store_dim_id", range(1, len(dim_store) + 1))
    dim_store["store_id"] = dim_store["store_id"].astype(str)
    dim_store["region_id"] = dim_store["region_id"].astype(str)
    dim_store["is_current"] = True

    # 4. dim_warehouse
    df_wh = lp["warehouses"][["warehouse_id", "warehouse_code", "warehouse_name", "region", "address", "province", "status"]].copy()
    dim_warehouse = df_wh.dropna(subset=["warehouse_id"]).drop_duplicates(subset=["warehouse_id"]).reset_index(drop=True)
    dim_warehouse["warehouse_type"] = dim_warehouse["region"].fillna("Kho tổng")
    dim_warehouse.insert(0, "warehouse_dim_id", range(1, len(dim_warehouse) + 1))
    dim_warehouse["warehouse_id"] = dim_warehouse["warehouse_id"].astype(str)

    # 5. dim_product (kèm cả parent_category_name để phân tích ngành hàng cấp 1 & cấp 2)
    df_prod = ms["products"][["product_id", "sku", "product_name", "brand", "category_id", "unit", "status"]].copy()
    df_cat = ms["categories"][["category_id", "parent_category_id", "category_name", "category_level"]].copy()
    df_parent_cat = df_cat[["category_id", "category_name"]].rename(
        columns={"category_id": "parent_category_id", "category_name": "parent_category_name"}
    )
    df_cat_full = df_cat.merge(df_parent_cat, on="parent_category_id", how="left")
    df_cat_full["industry_group"] = df_cat_full["parent_category_name"].fillna(df_cat_full["category_name"])

    dim_product = df_prod.merge(
        df_cat_full[["category_id", "category_name", "industry_group", "category_level"]],
        on="category_id",
        how="left",
    )
    dim_product["category_name"] = dim_product["category_name"].fillna("Chưa phân loại")
    dim_product["industry_group"] = dim_product["industry_group"].fillna(dim_product["category_name"])
    dim_product = dim_product.dropna(subset=["product_id"]).drop_duplicates(subset=["product_id"]).reset_index(drop=True)
    dim_product.insert(0, "product_dim_id", range(1, len(dim_product) + 1))
    dim_product["product_id"] = dim_product["product_id"].astype(str)
    dim_product["category_id"] = dim_product["category_id"].astype(str)

    # 6. dim_customer
    df_cust = ms["customers"][["customer_id", "full_name", "gender", "date_of_birth", "member_tier", "join_date", "registration_channel", "status"]].copy()
    dim_customer = df_cust.dropna(subset=["customer_id"]).drop_duplicates(subset=["customer_id"]).reset_index(drop=True)
    dim_customer = dim_customer.rename(
        columns={"full_name": "customer_name", "member_tier": "member_level", "join_date": "registration_date"}
    )
    dim_customer["member_level"] = dim_customer["member_level"].fillna("STANDARD")
    dim_customer.insert(0, "customer_dim_id", range(1, len(dim_customer) + 1))
    dim_customer["customer_id"] = dim_customer["customer_id"].astype(str)
    dim_customer["is_current"] = True

    # 7. dim_promotion
    df_promo = ms["promotions"][["promotion_id", "promotion_name", "promotion_type", "start_datetime", "end_datetime", "status"]].copy()
    dim_promotion = df_promo.dropna(subset=["promotion_id"]).drop_duplicates(subset=["promotion_id"]).reset_index(drop=True)
    dim_promotion["start_date"] = pd.to_datetime(dim_promotion["start_datetime"]).dt.strftime("%Y-%m-%d")
    dim_promotion["end_date"] = pd.to_datetime(dim_promotion["end_datetime"]).dt.strftime("%Y-%m-%d")
    dim_promotion = dim_promotion.rename(columns={"status": "promotion_status"})
    dim_promotion = dim_promotion[["promotion_id", "promotion_name", "promotion_type", "start_date", "end_date", "promotion_status"]]
    dim_promotion.insert(0, "promotion_dim_id", range(1, len(dim_promotion) + 1))
    dim_promotion["promotion_id"] = dim_promotion["promotion_id"].astype(str)

    # 8. dim_supplier
    df_supp = lp["suppliers"][["supplier_id", "supplier_code", "supplier_name", "phone", "email", "address", "province", "status"]].copy()
    dim_supplier = df_supp.dropna(subset=["supplier_id"]).drop_duplicates(subset=["supplier_id"]).reset_index(drop=True)
    dim_supplier["contact_name"] = None
    dim_supplier.insert(0, "supplier_dim_id", range(1, len(dim_supplier) + 1))
    dim_supplier["supplier_id"] = dim_supplier["supplier_id"].astype(str)

    # 9. dim_batch
    df_gri_b = lp["goods_receipt_items"][["batch_no", "product_id", "expiry_date"]].copy()
    df_gri_b["product_id"] = df_gri_b["product_id"].astype(str)
    df_inv_b = lp["inventory_balance"][["batch_no", "product_id", "expiry_date"]].copy()
    df_inv_b["product_id"] = df_inv_b["product_id"].astype(str)
    # Theo đúng load_dimensions.py (từ stg_goods_receipt_items)
    df_prod_sl = ms["products"][["product_id", "shelf_life_days"]].copy()
    df_prod_sl["product_id"] = df_prod_sl["product_id"].astype(str)

    df_batch = df_gri_b.dropna(subset=["batch_no", "product_id"]).merge(df_prod_sl, on="product_id", how="left")
    df_batch = df_batch.sort_values(by="expiry_date", ascending=False).drop_duplicates(subset=["product_id", "batch_no"]).reset_index(drop=True)
    exp_dt = pd.to_datetime(df_batch["expiry_date"])
    df_batch["manufacture_date"] = [
        (e - pd.Timedelta(days=int(s))).strftime("%Y-%m-%d") if pd.notna(e) and pd.notna(s) and s > 0 else None
        for e, s in zip(exp_dt, df_batch["shelf_life_days"])
    ]
    ref_today = pd.Timestamp("2026-12-05")
    df_batch["expiry_status"] = [
        "UNKNOWN" if pd.isna(e) else ("EXPIRED" if e < ref_today else ("NEAR_EXPIRY" if e <= ref_today + pd.Timedelta(days=30) else "VALID"))
        for e in exp_dt
    ]
    df_batch["expiry_date"] = exp_dt.dt.strftime("%Y-%m-%d")
    dim_batch = df_batch[["batch_no", "product_id", "manufacture_date", "expiry_date", "shelf_life_days", "expiry_status"]].copy()
    dim_batch.insert(0, "batch_dim_id", range(1, len(dim_batch) + 1))

    # =========================================================================
    # BẢNG FACT 1: fact_sales_transaction (Chuẩn Câu 11 FACT_TRANSACTION.py)
    # =========================================================================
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

    sales_joined = (
        sales.merge(dim_store[["store_id", "store_dim_id"]], on="store_id", how="left")
        .merge(dim_product[["product_id", "product_dim_id"]], on="product_id", how="left")
        .merge(dim_customer[["customer_id", "customer_dim_id", "member_level"]], on="customer_id", how="left")
        .merge(dim_promotion[["promotion_id", "promotion_dim_id"]], on="promotion_id", how="left")
    )

    fact_sales_transaction = pd.DataFrame(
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

    # =========================================================================
    # BẢNG FACT 2: fact_retail_daily (Chuẩn Câu 11 FACT_RETAIL_DAILY.py)
    # =========================================================================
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
    fact_retail_daily = (
        orders_valid.groupby(["date_dim_id", "store_dim_id"], as_index=False)
        .agg(
            total_orders_daily=("valid_orders_count", "sum"),
            total_revenue_daily=("valid_net_amount", "sum"),
            total_discount_daily=("valid_discount", "sum"),
            total_profit_daily=("total_profit_daily" if "total_profit_daily" in orders_valid else "valid_profit", "sum"),
            total_customers_daily=("customer_id", "nunique"),
            win_member_orders_daily=("valid_win_member", "sum"),
            cancelled_orders_daily=("is_cancelled", "sum"),
        )
    )
    fact_retail_daily["total_revenue_daily"] = fact_retail_daily["total_revenue_daily"].round(2)
    fact_retail_daily["total_discount_daily"] = fact_retail_daily["total_discount_daily"].round(2)
    fact_retail_daily["total_profit_daily"] = fact_retail_daily["total_profit_daily"].round(2)
    fact_retail_daily["avg_order_value_daily"] = np.where(
        fact_retail_daily["total_orders_daily"] > 0,
        (fact_retail_daily["total_revenue_daily"] / fact_retail_daily["total_orders_daily"]).round(2),
        0.0,
    )

    # =========================================================================
    # BẢNG FACT 3: fact_goods_receipt_line (Chuẩn Câu 11 FACT_GOODS_RECEIPT_LINE.py)
    # =========================================================================
    gr_hdr = lp["goods_receipts"].copy()
    gr_itm = lp["goods_receipt_items"].copy()
    po_hdr = lp["purchase_orders"].copy()

    gr_hdr["receipt_id"] = gr_hdr["receipt_id"].astype(str)
    gr_hdr["purchase_order_id"] = gr_hdr["purchase_order_id"].astype(str)
    gr_hdr["warehouse_id"] = gr_hdr["warehouse_id"].astype(str)
    gr_hdr = gr_hdr.rename(columns={"status": "receipt_status"})

    gr_itm["receipt_id"] = gr_itm["receipt_id"].astype(str)
    gr_itm["product_id"] = gr_itm["product_id"].astype(str)
    gr_itm["batch_no"] = gr_itm["batch_no"].astype(str)

    po_hdr["purchase_order_id"] = po_hdr["purchase_order_id"].astype(str)
    po_hdr["supplier_id"] = po_hdr["supplier_id"].astype(str)

    gr = (
        gr_itm.merge(gr_hdr[["receipt_id", "purchase_order_id", "warehouse_id", "receipt_number", "receipt_datetime", "receipt_status"]], on="receipt_id", how="left")
        .merge(po_hdr[["purchase_order_id", "supplier_id", "po_number", "order_date", "expected_delivery_date"]], on="purchase_order_id", how="left")
        .merge(dim_warehouse[["warehouse_id", "warehouse_dim_id"]], on="warehouse_id", how="left")
        .merge(dim_product[["product_id", "product_dim_id"]], on="product_id", how="left")
        .merge(dim_batch[["batch_no", "product_id", "batch_dim_id"]], on=["batch_no", "product_id"], how="left")
        .merge(dim_supplier[["supplier_id", "supplier_dim_id"]], on="supplier_id", how="left")
    )

    receipt_ts = pd.to_datetime(gr["receipt_datetime"], errors="coerce")
    order_ts = pd.to_datetime(gr["order_date"], errors="coerce")
    exp_deliv_ts = pd.to_datetime(gr["expected_delivery_date"], errors="coerce")
    rec_qty = gr["received_qty"].fillna(0).astype(float).round(3)
    u_cost = gr["unit_cost"].fillna(0).astype(float).round(2)

    fact_goods_receipt_line = pd.DataFrame(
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
            "received_qty": rec_qty,
            "accepted_qty": gr["accepted_qty"].fillna(0).astype(float).round(3),
            "rejected_qty": gr["rejected_qty"].fillna(0).astype(float).round(3),
            "unit_cost": u_cost,
            "received_amount": (rec_qty * u_cost).round(2),
            "has_rejected_flag": np.where(gr["rejected_qty"].fillna(0) > 0, 1, 0),
            "receipt_line_count": 1,
        }
    )

    # =========================================================================
    # BẢNG FACT 4: fact_inventory_daily_snapshot (Chuẩn Câu 11 FACT_INVENTORY_DAILY_SNAPSHOT.py)
    # =========================================================================
    inv = lp["inventory_balance"].copy()
    inv["warehouse_id"] = inv["warehouse_id"].astype(str)
    inv["product_id"] = inv["product_id"].astype(str)
    inv["batch_no"] = inv["batch_no"].astype(str)

    inv = (
        inv.merge(dim_warehouse[["warehouse_id", "warehouse_dim_id"]], on="warehouse_id", how="left")
        .merge(dim_product[["product_id", "product_dim_id"]], on="product_id", how="left")
        .merge(dim_batch[["batch_no", "product_id", "batch_dim_id"]], on=["batch_no", "product_id"], how="left")
    )

    on_hand = inv["on_hand_qty"].fillna(0).astype(float).round(3)
    reserved = inv["reserved_qty"].fillna(0).astype(float).round(3)
    available = (on_hand - reserved).round(3)
    reorder_pt = inv["reorder_point"].fillna(0).astype(float).round(3)
    inv_ucost = inv["unit_cost"].fillna(0).astype(float).round(2)

    fact_inventory_daily_snapshot = pd.DataFrame(
        {
            "snapshot_date_dim_id": 20260831,
            "product_dim_id": inv["product_dim_id"].fillna(-1).astype(int),
            "warehouse_dim_id": inv["warehouse_dim_id"].fillna(-1).astype(int),
            "batch_dim_id": inv["batch_dim_id"].fillna(-1).astype(int),
            "batch_no_raw": inv["batch_no"].astype(str),
            "expiry_date_raw": inv["expiry_date"].astype(str),
            "on_hand_qty": on_hand,
            "reserved_qty": reserved,
            "available_qty": available,
            "reorder_point": reorder_pt,
            "unit_cost": inv_ucost,
            "inventory_value": (on_hand * inv_ucost).round(2),
            "below_reorder_flag": np.where(available <= reorder_pt, 1, 0),
            "snapshot_count": 1,
        }
    )

    tables_out = {
        "dim_date": dim_date,
        "dim_time": dim_time,
        "dim_store": dim_store,
        "dim_warehouse": dim_warehouse,
        "dim_product": dim_product,
        "dim_customer": dim_customer,
        "dim_promotion": dim_promotion,
        "dim_supplier": dim_supplier,
        "dim_batch": dim_batch,
        "fact_sales_transaction": fact_sales_transaction,
        "fact_retail_daily": fact_retail_daily,
        "fact_goods_receipt_line": fact_goods_receipt_line,
        "fact_inventory_daily_snapshot": fact_inventory_daily_snapshot,
    }

    if os.path.exists(DUCKDB_OUT_PATH):
        os.remove(DUCKDB_OUT_PATH)
    con = duckdb.connect(DUCKDB_OUT_PATH)
    con.execute("CREATE SCHEMA IF NOT EXISTS dw;")
    for name, df in tables_out.items():
        csv_path = os.path.join(DATA_OUT_DIR, f"{name}.csv")
        df.to_csv(csv_path, index=False, encoding="utf-8-sig")
        con.register("tmp_df", df)
        con.execute(f"CREATE TABLE dw.{name} AS SELECT * FROM tmp_df")
        print(f" [OK] dw.{name:<30}: {len(df):>6,} dòng -> {csv_path}")
    con.close()
    return tables_out


if __name__ == "__main__":
    build_all_dw_tables()
