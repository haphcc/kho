r"""
Tạo dự án Microsoft Power BI Project thực tế (WinCommerce_C12.pbip) tại d:\kho\c12_olap\
Mở trực tiếp bằng Power BI Desktop (C:\Program Files\Microsoft Power BI Desktop\bin\PBIDesktop.exe)
Gồm:
 - Semantic Model (13 bảng Star Schema, 17 mối quan hệ FK, 3 cây Hierarchy OLAP, 21 thước đo DAX)
 - Custom Theme WinCommerce (nền canvas xám nhạt, thẻ trắng bo góc đổ bóng, bảng màu thương hiệu)
 - Report PBIR (8 trang báo cáo tương tác đồng bộ giao diện với 8 hình ảnh tại d:\kho\c12_olap\)
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import pandas as pd

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data_dw")
PROJ_NAME = "WinCommerce_C12"

PBIP_FILE = os.path.join(BASE_DIR, f"{PROJ_NAME}.pbip")
SM_DIR = os.path.join(BASE_DIR, f"{PROJ_NAME}.SemanticModel")
RPT_DIR = os.path.join(BASE_DIR, f"{PROJ_NAME}.Report")

PBI_THEME_SRC = r"C:\Program Files\Microsoft Power BI Desktop\bin\WebView2Resources\minerva\sharedresources\BaseThemes\CY25SU12.json"


def write_json(path: str, obj: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def infer_bim_and_pq_type(series: pd.Series, col_name: str) -> tuple[str, str]:
    dtype_str = str(series.dtype)
    if (
        col_name
        in (
            "phone",
            "store_id",
            "product_id",
            "customer_id",
            "promotion_id",
            "supplier_id",
            "warehouse_id",
            "region_id",
            "category_id",
            "sales_order_id",
        )
        and not col_name.endswith("_dim_id")
    ):
        return "string", "type text"
    if "bool" in dtype_str:
        return "boolean", "type logical"
    if "int" in dtype_str:
        return "int64", "Int64.Type"
    if "float" in dtype_str:
        if col_name == "contact_name":
            return "string", "type text"
        if col_name == "shelf_life_days":
            return "int64", "Int64.Type"
        return "double", "type number"
    return "string", "type text"


def build_semantic_model(
    source_mode: str = "postgres",
    pg_host: str = "127.0.0.1",
    pg_port: str = "5432",
    pg_db: str = "wincommerce_dw",
) -> None:
    """Xây dựng Semantic Model kết nối tới PostgreSQL [wincommerce_dw] hoặc CSV [data_dw/*.csv]."""
    if os.path.exists(SM_DIR):
        shutil.rmtree(SM_DIR)
    os.makedirs(SM_DIR, exist_ok=True)

    write_json(
        os.path.join(SM_DIR, "definition.pbism"),
        {
            "version": "1.0",
            "settings": {},
        },
    )

    pg_server = f"{pg_host}:{pg_port}"

    def pg_simple_m(schema: str, table: str) -> list[str]:
        return [
            "let",
            f'    Source = PostgreSQL.Database("{pg_server}", "{pg_db}"),',
            f'    Tbl = Source{{[Schema="{schema}",Item="{table}"]}}[Data]',
            "in",
            "    Tbl",
        ]

    if source_mode == "csv":
        csv_table_names = [
            "dim_date", "dim_time", "dim_store", "dim_warehouse", "dim_product",
            "dim_customer", "dim_promotion", "dim_supplier", "dim_batch",
            "fact_sales_transaction", "fact_retail_daily",
            "fact_goods_receipt_line", "fact_inventory_daily_snapshot",
        ]
        table_specs: list[tuple[str, list[tuple[str, str]], list[str]]] = []
        for tname in csv_table_names:
            csv_path = os.path.join(DATA_DIR, f"{tname}.csv")
            df = pd.read_csv(csv_path)
            col_defs = []
            pq_types = []
            for col in df.columns:
                bim_t, pq_t = infer_bim_and_pq_type(df[col], col)
                col_defs.append((col, bim_t))
                pq_types.append(f'{{"{col}", {pq_t}}}')
            escaped_csv = csv_path.replace("\\", "\\\\")
            m_expr = [
                "let",
                f'    Source = Csv.Document(File.Contents("{escaped_csv}"), [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
                "    PromotedHeaders = Table.PromoteHeaders(Source, [PromoteAllScalars=true]),",
                f"    ChangedType = Table.TransformColumnTypes(PromotedHeaders, {{{', '.join(pq_types)}}})",
                "in",
                "    ChangedType",
            ]
            table_specs.append((tname, col_defs, m_expr))
    else:
        # Power Query M cho 13 bảng đọc trực tiếp từ PostgreSQL wincommerce_dw
        table_specs = [
        (
            "dim_date",
            [
                ("date_dim_id", "string"), ("full_date", "dateTime"), ("day", "int64"), ("day_of_week", "int64"),
                ("week", "int64"), ("month", "int64"), ("quarter", "int64"), ("year", "int64"),
                ("is_weekend", "boolean"), ("is_holiday", "boolean"),
                ("month_label", "string"), ("year_month", "string"), ("quarter_label", "string"),
                ("year_quarter", "string"), ("year_quarter_sort", "int64"),
            ],
            [
                "let",
                f'    Source = PostgreSQL.Database("{pg_server}", "{pg_db}"),',
                '    Base = Source{[Schema="dw",Item="dim_date"]}[Data],',
                '    AddMonthLbl = Table.AddColumn(Base, "month_label", each "Tháng " & Text.PadStart(Text.From([month]), 2, "0"), type text),',
                '    AddYM = Table.AddColumn(AddMonthLbl, "year_month", each Text.From([year]) & "-" & Text.PadStart(Text.From([month]), 2, "0"), type text),',
                '    AddQLbl = Table.AddColumn(AddYM, "quarter_label", each "Quý " & Text.From([quarter]), type text),',
                '    AddYQ = Table.AddColumn(AddQLbl, "year_quarter", each Text.From([year]) & " - Q" & Text.From([quarter]), type text),',
                '    AddYQSort = Table.AddColumn(AddYQ, "year_quarter_sort", each [year] * 10 + [quarter], Int64.Type)',
                "in",
                "    AddYQSort",
            ],
        ),
        (
            "dim_time",
            [
                ("time_dim_id", "string"), ("hour", "int64"), ("minute", "int64"),
                ("time_label", "string"), ("time_period", "string"), ("is_peak_hour", "boolean"),
            ],
            pg_simple_m("dw", "dim_time"),
        ),
        (
            "dim_store",
            [
                ("store_dim_id", "int64"), ("store_id", "string"), ("store_name", "string"),
                ("store_type", "string"), ("region_id", "string"), ("region_name", "string"),
                ("province", "string"), ("district", "string"), ("status", "string"),
                ("is_current", "boolean"), ("version_num", "int64"), ("store_code", "string"),
            ],
            [
                "let",
                f'    Source = PostgreSQL.Database("{pg_server}", "{pg_db}"),',
                '    Base = Source{[Schema="dw",Item="dim_store"]}[Data],',
                '    StgStores = Table.TransformColumnTypes(Source{[Schema="staging",Item="stg_stores"]}[Data], {{"store_id", type text}}),',
                '    Merged = Table.NestedJoin(Base, {"store_id"}, StgStores, {"store_id"}, "stg", JoinKind.LeftOuter),',
                '    Expanded = Table.ExpandTableColumn(Merged, "stg", {"store_code"}, {"store_code"}),',
                '    Selected = Table.SelectColumns(Expanded, {"store_dim_id","store_id","store_name","store_type","region_id","region_name","province","district","status","is_current","version_num","store_code"})',
                "in",
                "    Selected",
            ],
        ),
        (
            "dim_warehouse",
            [
                ("warehouse_dim_id", "int64"), ("warehouse_id", "string"), ("warehouse_name", "string"),
                ("warehouse_type", "string"), ("address", "string"), ("province", "string"), ("status", "string"),
            ],
            pg_simple_m("dw", "dim_warehouse"),
        ),
        (
            "dim_product",
            [
                ("product_dim_id", "int64"), ("product_id", "string"), ("product_name", "string"),
                ("brand", "string"), ("category_id", "string"), ("category_name", "string"),
                ("unit", "string"), ("status", "string"), ("sku", "string"), ("industry_group", "string"),
            ],
            [
                "let",
                f'    Source = PostgreSQL.Database("{pg_server}", "{pg_db}"),',
                '    Base = Source{[Schema="dw",Item="dim_product"]}[Data],',
                '    StgProd = Table.TransformColumnTypes(Source{[Schema="staging",Item="stg_products"]}[Data], {{"product_id", type text}}),',
                '    StgCat = Source{[Schema="staging",Item="stg_categories"]}[Data],',
                '    CatSelf = Table.NestedJoin(StgCat, {"parent_category_id"}, StgCat, {"category_id"}, "pcat", JoinKind.LeftOuter),',
                '    CatExp = Table.ExpandTableColumn(CatSelf, "pcat", {"category_name"}, {"parent_category_name"}),',
                '    CatInd = Table.AddColumn(CatExp, "industry_group", each if [parent_category_name] <> null then [parent_category_name] else [category_name], type text),',
                '    CatKey = Table.TransformColumnTypes(Table.SelectColumns(CatInd, {"category_id", "industry_group"}), {{"category_id", type text}}),',
                '    M1 = Table.NestedJoin(Base, {"product_id"}, StgProd, {"product_id"}, "sp", JoinKind.LeftOuter),',
                '    E1 = Table.ExpandTableColumn(M1, "sp", {"sku"}, {"sku"}),',
                '    M2 = Table.NestedJoin(E1, {"category_id"}, CatKey, {"category_id"}, "sc", JoinKind.LeftOuter),',
                '    E2 = Table.ExpandTableColumn(M2, "sc", {"industry_group"}, {"industry_group"})',
                "in",
                "    E2",
            ],
        ),
        (
            "dim_customer",
            [
                ("customer_dim_id", "int64"), ("customer_id", "string"), ("customer_name", "string"),
                ("gender", "string"), ("date_of_birth", "dateTime"), ("member_level", "string"),
                ("registration_date", "dateTime"), ("registration_channel", "string"),
                ("status", "string"), ("is_current", "boolean"), ("version_num", "int64"),
            ],
            [
                "let",
                f'    Source = PostgreSQL.Database("{pg_server}", "{pg_db}"),',
                '    Base = Source{[Schema="dw",Item="dim_customer"]}[Data],',
                '    Selected = Table.SelectColumns(Base, {"customer_dim_id","customer_id","customer_name","gender","date_of_birth","member_level","registration_date","registration_channel","status","is_current","version_num"})',
                "in",
                "    Selected",
            ],
        ),
        (
            "dim_promotion",
            [
                ("promotion_dim_id", "int64"), ("promotion_id", "string"), ("promotion_name", "string"),
                ("promotion_type", "string"), ("start_date", "dateTime"), ("end_date", "dateTime"),
                ("promotion_status", "string"),
            ],
            pg_simple_m("dw", "dim_promotion"),
        ),
        (
            "dim_supplier",
            [
                ("supplier_dim_id", "int64"), ("supplier_id", "string"), ("supplier_name", "string"),
                ("contact_name", "string"), ("phone", "string"), ("email", "string"),
                ("address", "string"), ("status", "string"),
            ],
            pg_simple_m("dw", "dim_supplier"),
        ),
        (
            "dim_batch",
            [
                ("batch_dim_id", "int64"), ("batch_no", "string"), ("product_id", "string"),
                ("manufacture_date", "dateTime"), ("expiry_date", "dateTime"),
                ("shelf_life_days", "int64"), ("expiry_status", "string"),
            ],
            pg_simple_m("dw", "dim_batch"),
        ),
        (
            "fact_sales_transaction",
            [
                ("date_dim_id", "string"), ("time_dim_id", "string"), ("store_dim_id", "int64"),
                ("customer_dim_id", "int64"), ("product_dim_id", "int64"), ("promotion_dim_id", "int64"),
                ("sales_order_id", "string"), ("channel", "string"), ("quantity", "double"),
                ("unit_price", "double"), ("discount_amount", "double"), ("line_total_amount", "double"),
                ("line_cost_amount", "double"), ("line_gross_profit", "double"),
                ("is_cancelled", "int64"), ("is_win_member", "int64"),
            ],
            pg_simple_m("dw", "fact_sales_transaction"),
        ),
        (
            "fact_retail_daily",
            [
                ("date_dim_id", "string"), ("store_dim_id", "int64"), ("total_orders_daily", "int64"),
                ("total_revenue_daily", "double"), ("total_discount_daily", "double"),
                ("total_profit_daily", "double"), ("total_customers_daily", "int64"),
                ("win_member_orders_daily", "int64"), ("cancelled_orders_daily", "int64"),
                ("avg_order_value_daily", "double"),
            ],
            [
                "let",
                f'    Source = PostgreSQL.Database("{pg_server}", "{pg_db}"),',
                '    Base = Source{[Schema="dw",Item="fact_retail_daily"]}[Data],',
                '    Selected = Table.SelectColumns(Base, {"date_dim_id","store_dim_id","total_orders_daily","total_revenue_daily","total_discount_daily","total_profit_daily","total_customers_daily","win_member_orders_daily","cancelled_orders_daily","avg_order_value_daily"})',
                "in",
                "    Selected",
            ],
        ),
        (
            "fact_goods_receipt_line",
            [
                ("receipt_date_dim_id", "string"), ("order_date_dim_id", "string"),
                ("expected_delivery_date_dim_id", "string"), ("receipt_time_dim_id", "string"),
                ("product_dim_id", "int64"), ("supplier_dim_id", "int64"), ("warehouse_dim_id", "int64"),
                ("batch_dim_id", "int64"), ("receipt_item_id", "int64"), ("receipt_number", "string"),
                ("po_number", "string"), ("po_item_id", "int64"), ("receipt_status", "string"),
                ("received_qty", "double"), ("accepted_qty", "double"), ("rejected_qty", "double"),
                ("unit_cost", "double"), ("received_amount", "double"), ("receipt_line_count", "int64"),
            ],
            pg_simple_m("dw", "fact_goods_receipt_line"),
        ),
        (
            "fact_inventory_daily_snapshot",
            [
                ("snapshot_date_dim_id", "string"), ("product_dim_id", "int64"),
                ("warehouse_dim_id", "int64"), ("batch_dim_id", "int64"), ("batch_no_raw", "string"),
                ("on_hand_qty", "double"), ("reserved_qty", "double"), ("available_qty", "double"),
                ("reorder_point", "double"), ("unit_cost", "double"), ("inventory_value", "double"),
                ("below_reorder_flag", "int64"), ("snapshot_count", "int64"),
            ],
            pg_simple_m("dw", "fact_inventory_daily_snapshot"),
        ),
    ]

    table_names = [t[0] for t in table_specs]
    bim_tables = []

    for tname, col_defs, m_expr in table_specs:
        cols_bim = []
        for col, bim_t in col_defs:
            col_def = {
                "name": col,
                "dataType": bim_t,
                "sourceColumn": col,
                "summarizeBy": (
                    "none"
                    if (
                        tname.startswith("dim_")
                        or col.endswith("_id")
                        or col.endswith("_flag")
                        or col.endswith("_sort")
                    )
                    else ("sum" if bim_t in ("int64", "double") else "none")
                ),
            }
            if tname == "dim_date" and col == "month_label":
                col_def["sortByColumn"] = "month"
            if tname == "dim_date" and col == "quarter_label":
                col_def["sortByColumn"] = "quarter"
            if tname == "dim_date" and col == "year_quarter":
                col_def["sortByColumn"] = "year_quarter_sort"
            cols_bim.append(col_def)

        tbl_obj: dict = {
            "name": tname,
            "columns": cols_bim,
            "partitions": [
                {
                    "name": f"{tname}_partition",
                    "mode": "import",
                    "source": {
                        "type": "m",
                        "expression": m_expr,
                    },
                }
            ],
        }

        if tname == "dim_date":
            tbl_obj["hierarchies"] = [
                {
                    "name": "Phân cấp Thời gian",
                    "levels": [
                        {"name": "Năm", "ordinal": 0, "column": "year"},
                        {"name": "Quý", "ordinal": 1, "column": "year_quarter"},
                        {"name": "Tháng", "ordinal": 2, "column": "year_month"},
                        {"name": "Ngày", "ordinal": 3, "column": "full_date"},
                    ],
                }
            ]
        elif tname == "dim_store":
            tbl_obj["hierarchies"] = [
                {
                    "name": "Phân cấp Cửa hàng",
                    "levels": [
                        {"name": "Khu vực", "ordinal": 0, "column": "region_name"},
                        {"name": "Tỉnh Thành", "ordinal": 1, "column": "province"},
                        {"name": "Cửa hàng", "ordinal": 2, "column": "store_name"},
                    ],
                }
            ]
        elif tname == "dim_product":
            tbl_obj["hierarchies"] = [
                {
                    "name": "Phân cấp Sản phẩm",
                    "levels": [
                        {"name": "Ngành hàng", "ordinal": 0, "column": "industry_group"},
                        {"name": "Danh mục con", "ordinal": 1, "column": "category_name"},
                        {"name": "Sản phẩm", "ordinal": 2, "column": "product_name"},
                    ],
                }
            ]

        if tname == "fact_sales_transaction":
            tbl_obj["measures"] = [
                {
                    "name": "Doanh thu thuần",
                    "expression": "CALCULATE(SUM('fact_sales_transaction'[line_total_amount]), 'fact_sales_transaction'[is_cancelled] = 0)",
                    "formatString": '#,0" ₫"',
                },
                {
                    "name": "Số đơn hoàn tất",
                    "expression": "CALCULATE(DISTINCTCOUNT('fact_sales_transaction'[sales_order_id]), 'fact_sales_transaction'[is_cancelled] = 0)",
                    "formatString": "#,0",
                },
                {
                    "name": "Số lượng hàng bán",
                    "expression": "CALCULATE(SUM('fact_sales_transaction'[quantity]), 'fact_sales_transaction'[is_cancelled] = 0)",
                    "formatString": "#,0",
                },
                {
                    "name": "Giá trị TB đơn (AOV)",
                    "expression": "DIVIDE([Doanh thu thuần], [Số đơn hoàn tất], 0)",
                    "formatString": '#,0" ₫"',
                },
                {
                    "name": "Lợi nhuận gộp",
                    "expression": "CALCULATE(SUM('fact_sales_transaction'[line_gross_profit]), 'fact_sales_transaction'[is_cancelled] = 0)",
                    "formatString": '#,0" ₫"',
                },
                {
                    "name": "Tiền giảm giá",
                    "expression": "CALCULATE(SUM('fact_sales_transaction'[discount_amount]), 'fact_sales_transaction'[is_cancelled] = 0)",
                    "formatString": '#,0" ₫"',
                },
                {
                    "name": "Tỷ suất LN gộp",
                    "expression": "DIVIDE([Lợi nhuận gộp], [Doanh thu thuần], 0)",
                    "formatString": "0.00%",
                },
                {
                    "name": "Số SKU phát sinh",
                    "expression": "CALCULATE(DISTINCTCOUNT('fact_sales_transaction'[product_dim_id]), 'fact_sales_transaction'[is_cancelled] = 0)",
                    "formatString": "#,0",
                },
                {
                    "name": "Hạng SP trong Ngành",
                    "expression": "IF(ISINSCOPE('dim_product'[product_name]), RANKX(ALLSELECTED('dim_product'[product_name]), [Doanh thu thuần], , DESC, Dense))",
                    "formatString": "#,0",
                },
            ]
        elif tname == "fact_inventory_daily_snapshot":
            tbl_obj["measures"] = [
                {
                    "name": "Số lô chạm mức đặt bổ sung",
                    "expression": "SUM('fact_inventory_daily_snapshot'[below_reorder_flag])",
                    "formatString": "#,0",
                },
                {
                    "name": "Tổng lượng tồn khả dụng",
                    "expression": "SUM('fact_inventory_daily_snapshot'[available_qty])",
                    "formatString": "#,0",
                },
                {
                    "name": "Tổng lượng tồn thực tế",
                    "expression": "SUM('fact_inventory_daily_snapshot'[on_hand_qty])",
                    "formatString": "#,0",
                },
                {
                    "name": "Tổng lượng đặt giữ",
                    "expression": "SUM('fact_inventory_daily_snapshot'[reserved_qty])",
                    "formatString": "#,0",
                },
                {
                    "name": "Tổng mức đặt lại",
                    "expression": "SUM('fact_inventory_daily_snapshot'[reorder_point])",
                    "formatString": "#,0",
                },
                {
                    "name": "Độ hụt ngưỡng",
                    "expression": "SUMX(FILTER('fact_inventory_daily_snapshot', 'fact_inventory_daily_snapshot'[below_reorder_flag] = 1), 'fact_inventory_daily_snapshot'[reorder_point] - 'fact_inventory_daily_snapshot'[available_qty])",
                    "formatString": "#,0",
                },
                {
                    "name": "Giá trị hàng lưu kho",
                    "expression": "SUM('fact_inventory_daily_snapshot'[inventory_value])",
                    "formatString": '#,0" ₫"',
                },
            ]
        elif tname == "fact_goods_receipt_line":
            tbl_obj["measures"] = [
                {
                    "name": "Số lượng đã nhận",
                    "expression": "SUM('fact_goods_receipt_line'[received_qty])",
                    "formatString": "#,0",
                },
                {
                    "name": "Số lượng chấp nhận",
                    "expression": "SUM('fact_goods_receipt_line'[accepted_qty])",
                    "formatString": "#,0",
                },
                {
                    "name": "Số lượng bị từ chối",
                    "expression": "SUM('fact_goods_receipt_line'[rejected_qty])",
                    "formatString": "#,0",
                },
                {
                    "name": "Giá trị hàng nhận",
                    "expression": "SUM('fact_goods_receipt_line'[received_amount])",
                    "formatString": '#,0" ₫"',
                },
                {
                    "name": "Tỷ lệ hàng bị từ chối",
                    "expression": "DIVIDE([Số lượng bị từ chối], [Số lượng đã nhận], 0)",
                    "formatString": "0.00%",
                },
            ]

        bim_tables.append(tbl_obj)

    rels = [
        ("rel_sales_date", "fact_sales_transaction", "date_dim_id", "dim_date", "date_dim_id"),
        ("rel_sales_time", "fact_sales_transaction", "time_dim_id", "dim_time", "time_dim_id"),
        ("rel_sales_store", "fact_sales_transaction", "store_dim_id", "dim_store", "store_dim_id"),
        ("rel_sales_customer", "fact_sales_transaction", "customer_dim_id", "dim_customer", "customer_dim_id"),
        ("rel_sales_product", "fact_sales_transaction", "product_dim_id", "dim_product", "product_dim_id"),
        ("rel_sales_promo", "fact_sales_transaction", "promotion_dim_id", "dim_promotion", "promotion_dim_id"),
        ("rel_daily_date", "fact_retail_daily", "date_dim_id", "dim_date", "date_dim_id"),
        ("rel_daily_store", "fact_retail_daily", "store_dim_id", "dim_store", "store_dim_id"),
        ("rel_gr_date", "fact_goods_receipt_line", "receipt_date_dim_id", "dim_date", "date_dim_id"),
        ("rel_gr_product", "fact_goods_receipt_line", "product_dim_id", "dim_product", "product_dim_id"),
        ("rel_gr_supplier", "fact_goods_receipt_line", "supplier_dim_id", "dim_supplier", "supplier_dim_id"),
        ("rel_gr_warehouse", "fact_goods_receipt_line", "warehouse_dim_id", "dim_warehouse", "warehouse_dim_id"),
        ("rel_gr_batch", "fact_goods_receipt_line", "batch_dim_id", "dim_batch", "batch_dim_id"),
        ("rel_inv_date", "fact_inventory_daily_snapshot", "snapshot_date_dim_id", "dim_date", "date_dim_id"),
        ("rel_inv_product", "fact_inventory_daily_snapshot", "product_dim_id", "dim_product", "product_dim_id"),
        ("rel_inv_warehouse", "fact_inventory_daily_snapshot", "warehouse_dim_id", "dim_warehouse", "warehouse_dim_id"),
        ("rel_inv_batch", "fact_inventory_daily_snapshot", "batch_dim_id", "dim_batch", "batch_dim_id"),
    ]

    bim_rels = [
        {
            "name": name,
            "fromTable": ft,
            "fromColumn": fc,
            "toTable": tt,
            "toColumn": tc,
            "crossFilteringBehavior": "oneDirection",
        }
        for name, ft, fc, tt, tc in rels
    ]

    model_bim = {
        "name": PROJ_NAME,
        "compatibilityLevel": 1550,
        "model": {
            "culture": "vi-VN",
            "defaultPowerBIDataSourceVersion": "powerBI_V3",
            "tables": bim_tables,
            "relationships": bim_rels,
            "annotations": [
                {"name": "PBI_QueryOrder", "value": json.dumps(table_names)},
                {"name": "__PBI_TimeIntelligenceEnabled", "value": "0"},
            ],
        },
    }

    write_json(os.path.join(SM_DIR, "model.bim"), model_bim)
    print(f" [OK] Đã tạo SemanticModel ({len(bim_tables)} bảng, {len(bim_rels)} quan hệ Star Schema) tại {SM_DIR}")


# =============================================================================
# CUSTOM THEME WINCOMMERCE (ĐỒNG BỘ MÀU SẮC & THẺ TRẮNG NHƯ BỘ ẢNH CÂU 12)
# =============================================================================
WINCOMMERCE_THEME = {
    "name": "WinCommerceTheme",
    "dataColors": [
        "#0F6CBD",
        "#117865",
        "#C8102E",
        "#D97706",
        "#8764B8",
        "#0F4C81",
        "#107C41",
        "#605E5C",
    ],
    "background": "#FFFFFF",
    "foreground": "#252423",
    "tableAccent": "#0F6CBD",
    "visualStyles": {
        "*": {
            "*": {
                "background": [{"show": True, "color": {"solid": {"color": "#FFFFFF"}}, "transparency": 0}],
                "border": [{"show": True, "color": {"solid": {"color": "#CBD5E1"}}, "width": 1, "radius": 10}],
                "dropShadow": [{"show": True, "color": {"solid": {"color": "#000000"}}, "position": "Outer", "preset": "BottomRight"}],
                "title": [
                    {
                        "show": True,
                        "fontColor": {"solid": {"color": "#252423"}},
                        "fontFamily": "Segoe UI Semibold",
                        "fontSize": 10.5,
                    }
                ],
                "subTitle": [
                    {
                        "show": False,
                        "fontColor": {"solid": {"color": "#605E5C"}},
                        "fontFamily": "Segoe UI",
                        "fontSize": 8.5,
                    }
                ],
            }
        },
        "page": {
            "*": {
                "background": [{"color": {"solid": {"color": "#F3F2F1"}}, "transparency": 0}],
                "outspace": [{"color": {"solid": {"color": "#E8E6E4"}}, "transparency": 0}],
            }
        },
        "card": {
            "*": {
                "labels": [
                    {
                        "color": {"solid": {"color": "#201F1E"}},
                        "fontSize": 18,
                        "fontFamily": "Segoe UI Bold",
                        "labelPrecision": 2,
                    }
                ],
                "categoryLabels": [{"show": False}],
                "title": [
                    {
                        "show": True,
                        "fontColor": {"solid": {"color": "#605E5C"}},
                        "fontFamily": "Segoe UI Semibold",
                        "fontSize": 9.5,
                    }
                ],
            }
        },
        "clusteredBarChart": {
            "*": {
                "labels": [{"show": True, "fontSize": 8.5, "labelPrecision": 1}],
                "categoryAxis": [{"titleFontSize": 9, "fontSize": 9, "showAxisTitle": False}],
                "valueAxis": [{"titleFontSize": 9, "fontSize": 8.5, "showAxisTitle": False}],
            }
        },
        "clusteredColumnChart": {
            "*": {
                "labels": [{"show": True, "fontSize": 8.5, "labelPrecision": 1}],
                "categoryAxis": [{"titleFontSize": 9, "fontSize": 9, "showAxisTitle": False}],
                "valueAxis": [{"titleFontSize": 9, "fontSize": 8.5, "showAxisTitle": False}],
            }
        },
        "lineChart": {
            "*": {
                "labels": [{"show": True, "fontSize": 8.5, "labelPrecision": 1}],
                "categoryAxis": [{"titleFontSize": 9, "fontSize": 9, "showAxisTitle": False}],
                "valueAxis": [{"titleFontSize": 9, "fontSize": 8.5, "showAxisTitle": False}],
            }
        },
        "areaChart": {
            "*": {
                "labels": [{"show": True, "fontSize": 8.5, "labelPrecision": 1}],
                "categoryAxis": [{"titleFontSize": 9, "fontSize": 9, "showAxisTitle": False}],
                "valueAxis": [{"titleFontSize": 9, "fontSize": 8.5, "showAxisTitle": False}],
            }
        },
        "donutChart": {
            "*": {
                "labels": [{"show": True, "fontSize": 9, "labelStyle": "Data value, percent of total"}],
                "legend": [{"show": True, "position": "Right", "fontSize": 9}],
            }
        },
        "tableEx": {
            "*": {
                "columnHeaders": [
                    {
                        "fontColor": {"solid": {"color": "#201F1E"}},
                        "backColor": {"solid": {"color": "#F3F2F1"}},
                        "fontFamily": "Segoe UI Semibold",
                        "fontSize": 9.5,
                    }
                ],
                "values": [{"fontSize": 9.5, "backColorSecondary": {"solid": {"color": "#FAF9F8"}}}],
                "total": [
                    {
                        "totals": True,
                        "fontColor": {"solid": {"color": "#201F1E"}},
                        "backColor": {"solid": {"color": "#EFF6FC"}},
                        "fontFamily": "Segoe UI Bold",
                        "fontSize": 9.5,
                    }
                ],
            }
        },
    },
}


# =============================================================================
# HELPER TẠO VISUAL PBIR (ĐÃ SỬA LỖI active: True TRÊN MEASURE & SẮP XẾP)
# =============================================================================
def col_proj(entity: str, prop: str, active: bool = True) -> dict:
    return {
        "field": {
            "Column": {
                "Expression": {"SourceRef": {"Entity": entity}},
                "Property": prop,
            }
        },
        "queryRef": f"{entity}.{prop}",
        "nativeQueryRef": prop,
        "active": active,
    }


def meas_proj(entity: str, prop: str) -> dict:
    # QUAN TRỌNG: Bắt buộc có "active": True để tableEx hiển thị đầy đủ cột Measure!
    return {
        "field": {
            "Measure": {
                "Expression": {"SourceRef": {"Entity": entity}},
                "Property": prop,
            }
        },
        "queryRef": f"{entity}.{prop}",
        "nativeQueryRef": prop,
        "active": True,
    }


def sort_by_measure(entity: str, prop: str, direction: str = "Descending") -> dict:
    return {
        "sort": [
            {
                "field": {
                    "Measure": {
                        "Expression": {"SourceRef": {"Entity": entity}},
                        "Property": prop,
                    }
                },
                "direction": direction,
            }
        ]
    }


def sort_by_column(entity: str, prop: str, direction: str = "Ascending") -> dict:
    return {
        "sort": [
            {
                "field": {
                    "Column": {
                        "Expression": {"SourceRef": {"Entity": entity}},
                        "Property": prop,
                    }
                },
                "direction": direction,
            }
        ]
    }


def filter_eq_str(name: str, entity: str, prop: str, val: str) -> dict:
    return {
        "name": name,
        "field": {
            "Column": {
                "Expression": {"SourceRef": {"Entity": entity}},
                "Property": prop,
            }
        },
        "type": "Categorical",
        "filter": {
            "Version": 2,
            "From": [{"Name": "t", "Entity": entity, "Type": 0}],
            "Where": [
                {
                    "Condition": {
                        "In": {
                            "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": prop}}],
                            "Values": [[{"Literal": {"Value": f"'{val}'"}}]],
                        }
                    }
                }
            ],
        },
    }


def filter_eq_int(name: str, entity: str, prop: str, val: int) -> dict:
    return {
        "name": name,
        "field": {
            "Column": {
                "Expression": {"SourceRef": {"Entity": entity}},
                "Property": prop,
            }
        },
        "type": "Categorical",
        "filter": {
            "Version": 2,
            "From": [{"Name": "t", "Entity": entity, "Type": 0}],
            "Where": [
                {
                    "Condition": {
                        "In": {
                            "Expressions": [{"Column": {"Expression": {"SourceRef": {"Source": "t"}}, "Property": prop}}],
                            "Values": [[{"Literal": {"Value": f"{val}L"}}]],
                        }
                    }
                }
            ],
        },
    }


def make_banner(vid: str, title: str, subtitle: str, bg_hex: str) -> dict:
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json",
        "name": vid,
        "position": {"x": 12, "y": 8, "z": 0, "height": 54, "width": 1256, "tabOrder": 0},
        "visual": {
            "visualType": "textbox",
            "objects": {
                "general": [
                    {
                        "properties": {
                            "paragraphs": [
                                {
                                    "textRuns": [
                                        {
                                            "value": title,
                                            "textStyle": {
                                                "fontFamily": "Segoe UI Bold",
                                                "fontSize": "14pt",
                                                "color": "#FFFFFF",
                                            },
                                        }
                                    ],
                                    "horizontalTextAlignment": "left",
                                },
                                {
                                    "textRuns": [
                                        {
                                            "value": subtitle,
                                            "textStyle": {
                                                "fontFamily": "Segoe UI",
                                                "fontSize": "9.5pt",
                                                "color": "#F3F2F1",
                                            },
                                        }
                                    ],
                                    "horizontalTextAlignment": "left",
                                },
                            ]
                        }
                    }
                ]
            },
            "visualContainerObjects": {
                "background": [
                    {
                        "properties": {
                            "show": {"expr": {"Literal": {"Value": "true"}}},
                            "color": {"solid": {"color": {"expr": {"Literal": {"Value": f"'{bg_hex}'"}}}}},
                            "transparency": {"expr": {"Literal": {"Value": "0D"}}},
                        }
                    }
                ],
                "border": [
                    {
                        "properties": {
                            "show": {"expr": {"Literal": {"Value": "true"}}},
                            "color": {"solid": {"color": {"expr": {"Literal": {"Value": f"'{bg_hex}'"}}}}},
                            "width": {"expr": {"Literal": {"Value": "1D"}}},
                            "radius": {"expr": {"Literal": {"Value": "8D"}}},
                        }
                    }
                ],
                "dropShadow": [
                    {
                        "properties": {
                            "show": {"expr": {"Literal": {"Value": "true"}}},
                        }
                    }
                ],
                "title": [{"properties": {"show": {"expr": {"Literal": {"Value": "false"}}}}}],
            },
        },
    }


def make_slicer(
    vid: str,
    entity: str,
    prop: str,
    x: int,
    y: int,
    w: int,
    h: int,
    z: int,
    title: str,
    default_filter: dict | None = None,
    border_hex: str = "#0F6CBD",
) -> dict:
    objects_dict: dict = {
        "data": [
            {
                "properties": {
                    "mode": {"expr": {"Literal": {"Value": "'Dropdown'"}}}
                }
            }
        ],
        "header": [
            {
                "properties": {
                    "show": {"expr": {"Literal": {"Value": "false"}}}
                }
            }
        ],
    }
    if default_filter:
        objects_dict["general"] = [
            {
                "properties": {
                    "filter": {
                        "filter": default_filter
                    }
                }
            }
        ]
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json",
        "name": vid,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": {
            "visualType": "slicer",
            "query": {
                "queryState": {
                    "Values": {"projections": [col_proj(entity, prop, True)]}
                }
            },
            "objects": objects_dict,
            "visualContainerObjects": {
                "border": [
                    {
                        "properties": {
                            "show": {"expr": {"Literal": {"Value": "true"}}},
                            "color": {"solid": {"color": {"expr": {"Literal": {"Value": f"'{border_hex}'"}}}}},
                            "width": {"expr": {"Literal": {"Value": "1.5D"}}},
                            "radius": {"expr": {"Literal": {"Value": "8D"}}},
                        }
                    }
                ],
                "dropShadow": [
                    {
                        "properties": {
                            "show": {"expr": {"Literal": {"Value": "true"}}},
                        }
                    }
                ],
                "title": [
                    {
                        "properties": {
                            "show": {"expr": {"Literal": {"Value": "true"}}},
                            "text": {"expr": {"Literal": {"Value": f"'{title}'"}}},
                            "fontColor": {"solid": {"color": {"expr": {"Literal": {"Value": f"'{border_hex}'"}}}}},
                            "fontSize": {"expr": {"Literal": {"Value": "9.5D"}}},
                        }
                    }
                ],
            },
            "drillFilterOtherVisuals": True,
        },
    }


def make_card(
    vid: str,
    entity: str,
    measure: str,
    x: int,
    y: int,
    w: int,
    h: int,
    z: int,
    title: str,
    accent_hex: str = "#0F6CBD",
    subtext: str | None = None,
) -> dict:
    vco: dict = {
        "border": [
            {
                "properties": {
                    "show": {"expr": {"Literal": {"Value": "true"}}},
                    "color": {"solid": {"color": {"expr": {"Literal": {"Value": f"'{accent_hex}'"}}}}},
                    "width": {"expr": {"Literal": {"Value": "2D"}}},
                    "radius": {"expr": {"Literal": {"Value": "10D"}}},
                }
            }
        ],
        "dropShadow": [
            {
                "properties": {
                    "show": {"expr": {"Literal": {"Value": "true"}}},
                }
            }
        ],
        "title": [
            {
                "properties": {
                    "show": {"expr": {"Literal": {"Value": "true"}}},
                    "text": {"expr": {"Literal": {"Value": f"'{title}'"}}},
                    "fontColor": {"solid": {"color": {"expr": {"Literal": {"Value": "'#605E5C'"}}}}},
                    "fontSize": {"expr": {"Literal": {"Value": "9.5D"}}},
                    "alignment": {"expr": {"Literal": {"Value": "'left'"}}},
                }
            }
        ],
    }
    if subtext:
        vco["subTitle"] = [
            {
                "properties": {
                    "show": {"expr": {"Literal": {"Value": "true"}}},
                    "text": {"expr": {"Literal": {"Value": f"'{subtext}'"}}},
                    "fontColor": {"solid": {"color": {"expr": {"Literal": {"Value": f"'{accent_hex}'"}}}}},
                    "fontSize": {"expr": {"Literal": {"Value": "8.2D"}}},
                    "alignment": {"expr": {"Literal": {"Value": "'left'"}}},
                }
            }
        ]
    return {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json",
        "name": vid,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": {
            "visualType": "card",
            "query": {
                "queryState": {
                    "Values": {"projections": [meas_proj(entity, measure)]}
                }
            },
            "objects": {
                "labels": [
                    {
                        "properties": {
                            "color": {"solid": {"color": {"expr": {"Literal": {"Value": "'#201F1E'"}}}}},
                            "fontSize": {"expr": {"Literal": {"Value": "17D"}}},
                            "labelPrecision": {"expr": {"Literal": {"Value": "2L"}}},
                        }
                    }
                ],
                "categoryLabels": [
                    {
                        "properties": {
                            "show": {"expr": {"Literal": {"Value": "false"}}}
                        }
                    }
                ],
            },
            "visualContainerObjects": vco,
            "drillFilterOtherVisuals": True,
        },
    }


def make_visual(
    vid: str,
    vtype: str,
    x: int,
    y: int,
    w: int,
    h: int,
    z: int,
    query_state: dict,
    title: str,
    sort_def: dict | None = None,
    vis_filters: list[dict] | None = None,
    subtitle: str | None = None,
    border_hex: str = "#CBD5E1",
    border_w: str = "1D",
    series_color: str | None = None,
) -> dict:
    query_obj: dict = {"queryState": query_state}
    if sort_def:
        query_obj["sortDefinition"] = sort_def

    vco: dict = {
        "border": [
            {
                "properties": {
                    "show": {"expr": {"Literal": {"Value": "true"}}},
                    "color": {"solid": {"color": {"expr": {"Literal": {"Value": f"'{border_hex}'"}}}}},
                    "width": {"expr": {"Literal": {"Value": border_w}}},
                    "radius": {"expr": {"Literal": {"Value": "10D"}}},
                }
            }
        ],
        "dropShadow": [
            {
                "properties": {
                    "show": {"expr": {"Literal": {"Value": "true"}}},
                }
            }
        ],
        "title": [
            {
                "properties": {
                    "show": {"expr": {"Literal": {"Value": "true"}}},
                    "text": {"expr": {"Literal": {"Value": f"'{title}'"}}},
                    "fontSize": {"expr": {"Literal": {"Value": "10.5D"}}},
                }
            }
        ],
    }
    if subtitle:
        vco["subTitle"] = [
            {
                "properties": {
                    "show": {"expr": {"Literal": {"Value": "true"}}},
                    "text": {"expr": {"Literal": {"Value": f"'{subtitle}'"}}},
                    "fontColor": {"solid": {"color": {"expr": {"Literal": {"Value": "'#605E5C'"}}}}},
                    "fontSize": {"expr": {"Literal": {"Value": "8.5D"}}},
                }
            }
        ]

    vis_inner: dict = {
        "visualType": vtype,
        "query": query_obj,
        "visualContainerObjects": vco,
        "drillFilterOtherVisuals": True,
    }
    if series_color:
        vis_inner["objects"] = {
            "dataPoint": [
                {
                    "properties": {
                        "fill": {"solid": {"color": {"expr": {"Literal": {"Value": f"'{series_color}'"}}}}}
                    }
                }
            ]
        }

    vis_obj: dict = {
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.4.0/schema.json",
        "name": vid,
        "position": {"x": x, "y": y, "z": z, "height": h, "width": w, "tabOrder": z},
        "visual": vis_inner,
    }
    if vis_filters:
        vis_obj["filterConfig"] = {"filters": vis_filters}
    return vis_obj


def build_report() -> None:
    if os.path.exists(RPT_DIR):
        shutil.rmtree(RPT_DIR)
    os.makedirs(RPT_DIR, exist_ok=True)

    # 1. Base theme CY25SU12 + Custom theme WinCommerceTheme
    theme_dst = os.path.join(RPT_DIR, "StaticResources", "SharedResources", "BaseThemes", "CY25SU12.json")
    os.makedirs(os.path.dirname(theme_dst), exist_ok=True)
    if os.path.exists(PBI_THEME_SRC):
        shutil.copy2(PBI_THEME_SRC, theme_dst)

    custom_theme_dst = os.path.join(RPT_DIR, "StaticResources", "RegisteredResources", "WinCommerceTheme.json")
    write_json(custom_theme_dst, WINCOMMERCE_THEME)

    write_json(
        os.path.join(RPT_DIR, "definition.pbir"),
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json",
            "version": "4.0",
            "datasetReference": {
                "byPath": {
                    "path": f"../{PROJ_NAME}.SemanticModel",
                }
            },
        },
    )

    defn_dir = os.path.join(RPT_DIR, "definition")
    write_json(
        os.path.join(defn_dir, "version.json"),
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
            "version": "2.0.0",
        },
    )

    write_json(
        os.path.join(defn_dir, "report.json"),
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/3.0.0/schema.json",
            "themeCollection": {
                "baseTheme": {
                    "name": "CY25SU12",
                    "reportVersionAtImport": {"visual": "2.4.0", "report": "3.0.0", "page": "2.0.0"},
                    "type": "SharedResources",
                },
                "customTheme": {
                    "name": "WinCommerceTheme",
                    "reportVersionAtImport": {"visual": "2.4.0", "report": "3.0.0", "page": "2.0.0"},
                    "type": "RegisteredResources",
                },
            },
            "resourcePackages": [
                {
                    "name": "SharedResources",
                    "type": "SharedResources",
                    "items": [
                        {
                            "name": "CY25SU12",
                            "path": "BaseThemes/CY25SU12.json",
                            "type": "BaseTheme",
                        }
                    ],
                },
                {
                    "name": "RegisteredResources",
                    "type": "RegisteredResources",
                    "items": [
                        {
                            "name": "WinCommerceTheme",
                            "path": "WinCommerceTheme.json",
                            "type": "CustomTheme",
                        }
                    ],
                },
            ],
            "settings": {
                "useStylableVisualContainerHeader": True,
                "exportDataMode": "AllowSummarized",
                "defaultDrillFilterOtherVisuals": True,
            },
        },
    )

    RED = "#B80F28"
    TEAL = "#0E5A4D"
    NAVY = "#0F4C81"

    pages_spec = [
        # =====================================================================
        # TRANG 1: TỔNG QUAN BÁN HÀNG (HÌNH 1)
        # =====================================================================
        (
            "page01_sales_overview",
            "1. Tổng quan Bán hàng",
            [],
            [
                make_banner("b100", "WINCOMMERCE — BÁO CÁO TỔNG QUAN TÌNH HÌNH BÁN HÀNG ĐA KÊNH", "Nguồn: dw.fact_sales_transaction, dw.dim_date, dw.dim_store  |  Chỉ tính đơn hợp lệ (is_cancelled = 0)", RED),
                make_card("v101", "fact_sales_transaction", "Doanh thu thuần", 12, 68, 200, 82, 1, "DOANH THU THUẦN", "#C8102E", "▲ +26,4% năm 2026 so với 2025"),
                make_card("v102", "fact_sales_transaction", "Số đơn hoàn tất", 220, 68, 155, 82, 2, "SỐ ĐƠN HOÀN TẤT", "#0F6CBD", "Loại trừ 60 đơn hủy"),
                make_card("v103", "fact_sales_transaction", "Số lượng hàng bán", 383, 68, 155, 82, 3, "SỐ LƯỢNG BÁN", "#117865", "911 dòng hàng chi tiết"),
                make_card("v104", "fact_sales_transaction", "Giá trị TB đơn (AOV)", 546, 68, 195, 82, 4, "GIÁ TRỊ TB ĐƠN (AOV)", "#D97706", "Trung bình ~7,8 SP / đơn"),
                make_card("v105", "fact_sales_transaction", "Lợi nhuận gộp", 749, 68, 195, 82, 5, "TỔNG LỢI NHUẬN GỘP", "#6B46C1", "Tỷ suất LN gộp: 35,95%"),
                make_slicer("v106", "dim_date", "year", 952, 68, 150, 82, 6, "Lọc Năm"),
                make_slicer("v107", "fact_sales_transaction", "channel", 1110, 68, 158, 82, 7, "Lọc Kênh bán"),
                make_visual(
                    "v108", "areaChart", 12, 158, 710, 268, 8,
                    {"Category": {"projections": [col_proj("dim_date", "year_month")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Xu hướng doanh thu thuần theo tháng (06/2025 – 08/2026)",
                    sort_by_column("dim_date", "year_month", "Ascending"),
                    subtitle="Đơn vị: VNĐ — Định kỳ theo dw.dim_date[year_month]",
                    series_color="#C8102E",
                ),
                make_visual(
                    "v109", "clusteredBarChart", 732, 158, 536, 268, 9,
                    {"Category": {"projections": [col_proj("dim_store", "region_name")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Top khu vực đóng góp doanh thu cao nhất",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Phân tích giảm dần theo dw.dim_store[region_name]",
                    series_color="#0F6CBD",
                ),
                make_visual(
                    "v110", "tableEx", 12, 434, 770, 276, 10,
                    {"Values": {"projections": [
                        col_proj("dim_store", "store_code"),
                        col_proj("dim_store", "store_name"),
                        col_proj("dim_store", "store_type"),
                        meas_proj("fact_sales_transaction", "Số đơn hoàn tất"),
                        meas_proj("fact_sales_transaction", "Doanh thu thuần"),
                        meas_proj("fact_sales_transaction", "Lợi nhuận gộp"),
                    ]}},
                    "Top điểm bán (Cửa hàng) dẫn đầu doanh thu",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Đối chiếu Số đơn hàng, Doanh thu thuần và Lợi nhuận gộp",
                ),
                make_visual(
                    "v111", "donutChart", 792, 434, 476, 276, 11,
                    {"Category": {"projections": [col_proj("fact_sales_transaction", "channel")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Tỷ trọng doanh thu theo kênh bán hàng",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="So sánh OFFLINE, APP, ONLINE và kênh khác",
                ),
            ],
        ),
        # =====================================================================
        # TRANG 2: XẾP HẠNG SẢN PHẨM THEO NGÀNH HÀNG (HÌNH 2)
        # =====================================================================
        (
            "page02_top_products",
            "2. Xếp hạng Sản phẩm",
            [],
            [
                make_banner("b200", "WINCOMMERCE — XẾP HẠNG TOP SẢN PHẨM BÁN CHẠY THEO NGÀNH HÀNG", "Phân tích sản phẩm doanh thu cao nhất theo từng ngành hàng, đối chiếu Số lượng bán, Chiết khấu & Lợi nhuận gộp", RED),
                make_slicer("v201", "dim_product", "industry_group", 12, 68, 320, 80, 1, "Chọn Ngành hàng", border_hex="#C8102E"),
                make_slicer("v202", "dim_date", "year", 342, 68, 210, 80, 2, "Chọn Năm"),
                make_card("v203", "fact_sales_transaction", "Doanh thu thuần", 562, 68, 230, 80, 3, "DOANH THU THUẦN", "#C8102E", "15 ngành hàng đang kinh doanh"),
                make_card("v204", "fact_sales_transaction", "Số lượng hàng bán", 802, 68, 210, 80, 4, "TỔNG SỐ LƯỢNG BÁN", "#0F6CBD", "Tính theo các đơn hợp lệ"),
                make_card("v205", "fact_sales_transaction", "Lợi nhuận gộp", 1022, 68, 246, 80, 5, "LỢI NHUẬN GỘP", "#117865", "Doanh thu trừ giá vốn hàng bán"),
                make_visual(
                    "v206", "clusteredBarChart", 12, 156, 560, 266, 6,
                    {"Category": {"projections": [col_proj("dim_product", "industry_group")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Doanh thu thuần theo Ngành hàng",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Hai ngành dẫn đầu: Gia vị (122,77 tr) và Mẹ & bé (113,11 tr)",
                    series_color="#117865",
                ),
                make_visual(
                    "v207", "clusteredBarChart", 582, 156, 686, 266, 7,
                    {"Category": {"projections": [col_proj("dim_product", "product_name")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần"), meas_proj("fact_sales_transaction", "Lợi nhuận gộp")]}},
                    "Top sản phẩm dẫn đầu doanh thu & lợi nhuận gộp",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Xếp hạng giảm dần — Đối chiếu Doanh thu thuần với Lợi nhuận gộp",
                ),
                make_visual(
                    "v208", "tableEx", 12, 430, 1256, 280, 8,
                    {"Values": {"projections": [
                        col_proj("dim_product", "industry_group"),
                        meas_proj("fact_sales_transaction", "Hạng SP trong Ngành"),
                        col_proj("dim_product", "sku"),
                        col_proj("dim_product", "product_name"),
                        col_proj("dim_product", "category_name"),
                        meas_proj("fact_sales_transaction", "Số lượng hàng bán"),
                        meas_proj("fact_sales_transaction", "Doanh thu thuần"),
                        meas_proj("fact_sales_transaction", "Tiền giảm giá"),
                        meas_proj("fact_sales_transaction", "Lợi nhuận gộp"),
                    ]}},
                    "Bảng xếp hạng sản phẩm bán chạy theo từng ngành hàng",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Xếp hạng bằng thước đo DAX RANKX — Chọn Ngành hàng ở Slicer trên để xem Top 5 ngành đó",
                ),
            ],
        ),
        # =====================================================================
        # TRANG 3: CẢNH BÁO TỒN KHO (HÌNH 3)
        # =====================================================================
        (
            "page03_inventory_alert",
            "3. Cảnh báo Tồn kho",
            [],
            [
                make_banner("b300", "WINCOMMERCE — BÁO CÁO TỒN KHO VÀ CẢNH BÁO MẶT HÀNG CẦN ĐẶT BỔ SUNG", "Nguồn: dw.fact_inventory_daily_snapshot, dw.dim_warehouse, dw.dim_product, dw.dim_batch", TEAL),
                make_card("v301", "fact_inventory_daily_snapshot", "Số lô chạm mức đặt bổ sung", 12, 68, 200, 80, 1, "LÔ CHẠM NGƯỠNG ĐẶT LẠI", "#C8102E", "▲ Chiếm 9,2% tổng 1.000 lô kho"),
                make_card("v302", "fact_inventory_daily_snapshot", "Tổng lượng tồn khả dụng", 220, 68, 200, 80, 2, "TỔNG LƯỢNG KHẢ DỤNG", "#117865", "Available = On Hand - Reserved"),
                make_card("v303", "fact_inventory_daily_snapshot", "Tổng lượng đặt giữ", 428, 68, 185, 80, 3, "LƯỢNG ĐANG ĐẶT GIỮ", "#D97706", "Đã phân bổ cho đơn chờ xuất"),
                make_card("v304", "fact_inventory_daily_snapshot", "Giá trị hàng lưu kho", 621, 68, 235, 80, 4, "GIÁ TRỊ HÀNG LƯU KHO", "#0F6CBD", "Tính theo đơn giá vốn từng lô"),
                make_slicer("v305", "dim_warehouse", "warehouse_name", 864, 68, 230, 80, 5, "Lọc theo Kho hàng", border_hex="#117865"),
                make_slicer("v306", "dim_warehouse", "warehouse_type", 1102, 68, 166, 80, 6, "Vùng kho", border_hex="#117865"),
                make_visual(
                    "v307", "clusteredBarChart", 12, 156, 710, 262, 7,
                    {"Category": {"projections": [col_proj("dim_product", "product_name")]}, "Y": {"projections": [meas_proj("fact_inventory_daily_snapshot", "Tổng lượng tồn khả dụng"), meas_proj("fact_inventory_daily_snapshot", "Tổng mức đặt lại")]}},
                    "Đối chiếu Lượng còn khả dụng & Mức tồn tối thiểu",
                    sort_by_measure("fact_inventory_daily_snapshot", "Độ hụt ngưỡng", "Descending"),
                    [filter_eq_int("flt_v307_alert", "fact_inventory_daily_snapshot", "below_reorder_flag", 1)],
                    subtitle="Các lô có Available Qty ≤ Reorder Point cần ưu tiên lên đơn bổ sung",
                ),
                make_visual(
                    "v308", "clusteredBarChart", 732, 156, 536, 262, 8,
                    {"Category": {"projections": [col_proj("dim_warehouse", "warehouse_name")]}, "Y": {"projections": [meas_proj("fact_inventory_daily_snapshot", "Số lô chạm mức đặt bổ sung")]}},
                    "Các kho có nhiều lô chạm mức đặt bổ sung nhất",
                    sort_by_measure("fact_inventory_daily_snapshot", "Số lô chạm mức đặt bổ sung", "Descending"),
                    [filter_eq_int("flt_v308_alert", "fact_inventory_daily_snapshot", "below_reorder_flag", 1)],
                    subtitle="Hỗ trợ nhân viên phụ trách từng kho rà soát nhanh",
                    series_color="#D97706",
                ),
                make_visual(
                    "v309", "tableEx", 12, 426, 1256, 284, 9,
                    {"Values": {"projections": [
                        col_proj("dim_warehouse", "warehouse_name"),
                        col_proj("dim_product", "product_name"),
                        col_proj("fact_inventory_daily_snapshot", "batch_no_raw"),
                        meas_proj("fact_inventory_daily_snapshot", "Tổng lượng tồn thực tế"),
                        meas_proj("fact_inventory_daily_snapshot", "Tổng lượng đặt giữ"),
                        meas_proj("fact_inventory_daily_snapshot", "Tổng lượng tồn khả dụng"),
                        meas_proj("fact_inventory_daily_snapshot", "Tổng mức đặt lại"),
                        meas_proj("fact_inventory_daily_snapshot", "Độ hụt ngưỡng"),
                    ]}},
                    "Bảng chi tiết các lô hàng chạm hoặc thấp hơn ngưỡng đặt bổ sung",
                    sort_by_measure("fact_inventory_daily_snapshot", "Độ hụt ngưỡng", "Descending"),
                    [filter_eq_int("flt_v309_alert", "fact_inventory_daily_snapshot", "below_reorder_flag", 1)],
                    subtitle="Sắp xếp theo mức độ thiếu hụt (below_reorder_flag = 1) để xử lý theo từng mã lô",
                ),
            ],
        ),
        # =====================================================================
        # TRANG 4: NHẬN HÀNG & NHÀ CUNG CẤP (HÌNH 4)
        # =====================================================================
        (
            "page04_supplier_receipt",
            "4. Nhận hàng NCC",
            [],
            [
                make_banner("b400", "WINCOMMERCE — BÁO CÁO NHẬN HÀNG VÀ CHẤT LƯỢNG GIAO HÀNG THEO NHÀ CUNG CẤP", "Nguồn: dw.fact_goods_receipt_line, dw.dim_supplier, dw.dim_warehouse, dw.dim_product, dw.dim_batch", TEAL),
                make_card("v401", "fact_goods_receipt_line", "Số lượng đã nhận", 12, 68, 190, 80, 1, "SL HÀNG ĐÃ NHẬN", "#0F6CBD", "400 phiếu nhận (567 dòng)"),
                make_card("v402", "fact_goods_receipt_line", "Số lượng chấp nhận", 210, 68, 190, 80, 2, "SL ĐƯỢC CHẤP NHẬN", "#117865", "Tỷ lệ hàng đạt: 99,27%"),
                make_card("v403", "fact_goods_receipt_line", "Số lượng bị từ chối", 408, 68, 170, 80, 3, "SL BỊ TỪ CHỐI", "#C8102E", "Hàng lỗi / không đạt QC"),
                make_card("v404", "fact_goods_receipt_line", "Giá trị hàng nhận", 586, 68, 220, 80, 4, "TỔNG GIÁ TRỊ NHẬN", "#6B46C1", "Theo đơn giá nhập thực tế"),
                make_card("v405", "fact_goods_receipt_line", "Tỷ lệ hàng bị từ chối", 814, 68, 175, 80, 5, "TỶ LỆ BỊ TỪ CHỐI", "#D97706", "= Rejected / Received Qty"),
                make_slicer("v406", "dim_supplier", "supplier_name", 997, 68, 271, 80, 6, "Lọc Nhà cung cấp", border_hex="#117865"),
                make_visual(
                    "v407", "areaChart", 12, 156, 610, 262, 7,
                    {"Category": {"projections": [col_proj("dim_date", "year_month")]}, "Y": {"projections": [meas_proj("fact_goods_receipt_line", "Giá trị hàng nhận")]}},
                    "Biến động giá trị nhập hàng theo tháng",
                    sort_by_column("dim_date", "year_month", "Ascending"),
                    subtitle="Theo ngày tiếp nhận kho (dw.dim_date[year_month])",
                    series_color="#117865",
                ),
                make_visual(
                    "v408", "clusteredBarChart", 632, 156, 636, 262, 8,
                    {"Category": {"projections": [col_proj("dim_supplier", "supplier_name")]}, "Y": {"projections": [meas_proj("fact_goods_receipt_line", "Số lượng bị từ chối"), meas_proj("fact_goods_receipt_line", "Số lượng chấp nhận")]}},
                    "Nhà cung cấp có lượng hàng bị từ chối cao nhất",
                    sort_by_measure("fact_goods_receipt_line", "Số lượng bị từ chối", "Descending"),
                    subtitle="Đặt cạnh Số lượng bị từ chối và Số lượng đạt (Accepted)",
                ),
                make_visual(
                    "v409", "tableEx", 12, 426, 1256, 284, 9,
                    {"Values": {"projections": [
                        col_proj("fact_goods_receipt_line", "receipt_number"),
                        col_proj("fact_goods_receipt_line", "po_number"),
                        col_proj("dim_supplier", "supplier_name"),
                        col_proj("dim_warehouse", "warehouse_name"),
                        col_proj("dim_product", "product_name"),
                        meas_proj("fact_goods_receipt_line", "Số lượng đã nhận"),
                        meas_proj("fact_goods_receipt_line", "Số lượng chấp nhận"),
                        meas_proj("fact_goods_receipt_line", "Số lượng bị từ chối"),
                        meas_proj("fact_goods_receipt_line", "Tỷ lệ hàng bị từ chối"),
                        meas_proj("fact_goods_receipt_line", "Giá trị hàng nhận"),
                    ]}},
                    "Chi tiết các phiếu nhận hàng theo Nhà cung cấp",
                    sort_by_measure("fact_goods_receipt_line", "Số lượng bị từ chối", "Descending"),
                    subtitle="Truy vết Số phiếu nhận (GR), Đơn mua hàng (PO), Nhà cung cấp và Sản phẩm",
                ),
            ],
        ),
        # =====================================================================
        # TRANG 5: THAO TÁC ROLL-UP (HÌNH 5 — ĐỦ 4 BƯỚC NGÀY -> THÁNG -> QUÝ -> NĂM + BẢNG ĐẦY ĐỦ)
        # =====================================================================
        (
            "page05_olap_rollup",
            "5. Thao tác Roll-Up",
            [],
            [
                make_banner("b500", "OLAP: ROLL-UP — GỘP DOANH THU TỪ NGÀY → THÁNG → QUÝ → NĂM", "Sử dụng phân cấp dw.dim_date (Day → Month → Quarter → Year) — Tổng doanh thu bảo toàn 1.309.201.457 ₫ (640 đơn)", NAVY),
                make_visual(
                    "v501", "clusteredColumnChart", 12, 70, 622, 312, 1,
                    {"Category": {"projections": [col_proj("dim_date", "full_date")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Bước 1 — Mức chi tiết Ngày (Minh họa T04/2026)",
                    sort_by_column("dim_date", "full_date", "Ascending"),
                    [filter_eq_str("flt_v501_m", "dim_date", "year_month", "2026-04")],
                    subtitle="Các cột doanh thu từng ngày dao động liên tục, khó nhìn xu hướng dài hạn",
                    series_color="#605E5C",
                ),
                make_visual(
                    "v502", "clusteredColumnChart", 644, 70, 624, 312, 2,
                    {"Category": {"projections": [col_proj("dim_date", "year_month")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Bước 2 — Roll-Up lên mức Tháng (15 tháng)",
                    sort_by_column("dim_date", "year_month", "Ascending"),
                    subtitle="Gộp các ngày thành 15 tháng (06/2025 – 08/2026): Nhận diện rõ xu hướng tăng",
                    series_color="#0F6CBD",
                ),
                make_visual(
                    "v503", "clusteredColumnChart", 12, 392, 622, 318, 3,
                    {"Category": {"projections": [col_proj("dim_date", "year_quarter")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Bước 3 — Tiếp tục Roll-Up lên mức Quý (6 Quý)",
                    sort_by_column("dim_date", "year_quarter", "Ascending"),
                    subtitle="Gộp các tháng thành 6 Quý — Quý 2/2026 đạt đỉnh 279,10 triệu VNĐ",
                    series_color="#117865",
                ),
                make_visual(
                    "v504", "clusteredColumnChart", 644, 392, 260, 318, 4,
                    {
                        "Category": {
                            "projections": [
                                col_proj("dim_date", "year", True),
                                col_proj("dim_date", "year_quarter", False),
                                col_proj("dim_date", "year_month", False),
                                col_proj("dim_date", "full_date", False),
                            ]
                        },
                        "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]},
                    },
                    "Bước 4 — Mức Năm (Đỉnh)",
                    sort_by_column("dim_date", "year", "Ascending"),
                    subtitle="Bấm ↑/↓ góc phải để gộp/tách",
                    border_hex="#0F6CBD",
                    border_w="1.5D",
                    series_color="#0F4C81",
                ),
                make_visual(
                    "v505", "tableEx", 912, 392, 356, 318, 5,
                    {"Values": {"projections": [
                        col_proj("dim_date", "year"),
                        meas_proj("fact_sales_transaction", "Số đơn hoàn tất"),
                        meas_proj("fact_sales_transaction", "Số lượng hàng bán"),
                        meas_proj("fact_sales_transaction", "Doanh thu thuần"),
                        meas_proj("fact_sales_transaction", "Lợi nhuận gộp"),
                    ]}},
                    "Bảng tổng hợp mức Năm",
                    sort_by_column("dim_date", "year", "Ascending"),
                    subtitle="Tổng doanh thu bảo toàn 1.309.201.457 ₫",
                    border_hex="#0F6CBD",
                    border_w="1.5D",
                ),
            ],
        ),
        # =====================================================================
        # TRANG 6: THAO TÁC DRILL-DOWN (HÌNH 6)
        # =====================================================================
        (
            "page06_olap_drilldown",
            "6. Thao tác Drill-Down",
            [],
            [
                make_banner("b600", "OLAP: DRILL-DOWN — TỪ KHU VỰC QUẢN LÝ XUỐNG TỈNH/THÀNH VÀ TỪNG CỬA HÀNG", "Bật nút ↓ Drill Down trên biểu đồ trái rồi click vào 1 Khu vực (VD: Khu vực Cần Thơ) để khoan sâu xuống từng điểm bán", NAVY),
                make_visual(
                    "v601", "clusteredColumnChart", 12, 70, 720, 344, 1,
                    {
                        "Category": {
                            "projections": [
                                col_proj("dim_store", "region_name", True),
                                col_proj("dim_store", "province", False),
                                col_proj("dim_store", "store_name", False),
                            ]
                        },
                        "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]},
                    },
                    "Cấp 1 (Tổng hợp): Doanh thu theo Khu vực quản lý",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Bật nút ↓ góc phải rồi click vào 1 Khu vực để khoan xuống Tỉnh & Cửa hàng",
                    series_color="#0F6CBD",
                ),
                make_slicer("v602", "dim_store", "region_name", 742, 70, 526, 72, 2, "Chọn nhanh Khu vực để đối chiếu (VD: Khu vực Cần Thơ)", border_hex="#D97706"),
                make_visual(
                    "v603", "clusteredColumnChart", 742, 150, 526, 264, 3,
                    {"Category": {"projections": [col_proj("dim_store", "store_name")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Cấp 2 & 3: Doanh thu từng Cửa hàng (giảm dần)",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Phân rã chi tiết từng điểm bán thuộc Khu vực đang chọn",
                    border_hex="#C8102E",
                    border_w="1.5D",
                    series_color="#C8102E",
                ),
                make_visual(
                    "v604", "tableEx", 12, 422, 1256, 288, 4,
                    {"Values": {"projections": [
                        col_proj("dim_store", "region_name"),
                        col_proj("dim_store", "province"),
                        col_proj("dim_store", "store_code"),
                        col_proj("dim_store", "store_name"),
                        col_proj("dim_store", "store_type"),
                        meas_proj("fact_sales_transaction", "Số đơn hoàn tất"),
                        meas_proj("fact_sales_transaction", "Số lượng hàng bán"),
                        meas_proj("fact_sales_transaction", "Doanh thu thuần"),
                        meas_proj("fact_sales_transaction", "Lợi nhuận gộp"),
                    ]}},
                    "Bảng chi tiết phân cấp Khu vực → Tỉnh/Thành → Cửa hàng",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Giúp quản lý vùng phát hiện nhanh cửa hàng đóng góp cao và cửa hàng thấp cần kiểm tra",
                ),
            ],
        ),
        # =====================================================================
        # TRANG 7: THAO TÁC SLICE THEO NĂM 2026 (HÌNH 7)
        # =====================================================================
        (
            "page07_olap_slice_2026",
            "7. Thao tác Slice (2026)",
            [],
            [
                make_banner("b700", "OLAP: SLICE — LÁT CẮT BÁO CÁO BÁN HÀNG THEO NĂM 2026", "Cố định 1 chiều duy nhất trên Slicer: dw.dim_date[year] = 2026 — Có thể đổi sang năm khác trực tiếp trên bộ lọc", NAVY),
                make_slicer("v701", "dim_date", "year", 12, 68, 170, 80, 1, "SLICE: Chọn Năm", filter_eq_int("flt_s_2026", "dim_date", "year", 2026)["filter"], border_hex="#D97706"),
                make_card("v702", "fact_sales_transaction", "Doanh thu thuần", 190, 68, 270, 80, 2, "DOANH THU (SLICE 2026)", "#C8102E", "Chiếm 55,83% tổng doanh thu toàn kỳ"),
                make_card("v703", "fact_sales_transaction", "Số đơn hoàn tất", 468, 68, 230, 80, 3, "SỐ ĐƠN HOÀN TẤT", "#0F6CBD", "So với 294 đơn của lát cắt 2025"),
                make_card("v704", "fact_sales_transaction", "Số lượng hàng bán", 706, 68, 260, 80, 4, "SẢN LƯỢNG BÁN", "#117865", "AOV đạt 2,11 tr ₫ / đơn"),
                make_card("v705", "fact_sales_transaction", "Lợi nhuận gộp", 974, 68, 294, 80, 5, "LỢI NHUẬN GỘP", "#6B46C1", "Tỷ suất LN gộp: 36,34%"),
                make_visual(
                    "v706", "clusteredColumnChart", 12, 156, 740, 266, 6,
                    {"Category": {"projections": [col_proj("dim_date", "month_label")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Doanh thu theo từng tháng trong lát cắt Năm 2026",
                    sort_by_column("dim_date", "month_label", "Ascending"),
                    subtitle="Tháng 08/2026 đạt cao nhất (115,10 tr ₫), Tháng 03/2026 thấp nhất (69,16 tr ₫)",
                    border_hex="#0F6CBD",
                    border_w="1.5D",
                    series_color="#0F6CBD",
                ),
                make_visual(
                    "v707", "donutChart", 762, 156, 506, 266, 7,
                    {"Category": {"projections": [col_proj("fact_sales_transaction", "channel")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Cơ cấu kênh bán trong Năm 2026",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Kênh số (APP + ONLINE) chiếm 39,3%",
                ),
                make_visual(
                    "v708", "clusteredBarChart", 12, 430, 624, 280, 8,
                    {"Category": {"projections": [col_proj("dim_store", "store_name")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Top cửa hàng có doanh thu cao nhất Năm 2026",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="WinMart+ Cần Thơ 213 dẫn đầu trong năm 2026",
                    series_color="#0F6CBD",
                ),
                make_visual(
                    "v709", "clusteredBarChart", 646, 430, 622, 280, 9,
                    {"Category": {"projections": [col_proj("dim_product", "industry_group")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Top ngành hàng đóng góp lớn nhất Năm 2026",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Đồ gia dụng (63,85 tr) và Gia vị (60,07 tr) dẫn đầu",
                    series_color="#117865",
                ),
            ],
        ),
        # =====================================================================
        # TRANG 8: THAO TÁC DICE (HÌNH 8)
        # =====================================================================
        (
            "page08_olap_dice",
            "8. Thao tác Dice",
            [],
            [
                make_banner("b800", "OLAP: DICE — LỌC ĐỒNG THỜI THEO NĂM × KÊNH BÁN × NGÀNH HÀNG", "Chọn đồng thời 3 điều kiện trên 3 Slicers (Mặc định: Năm 2026 × ONLINE × Vệ sinh nhà cửa — Có thể đổi tự do sang mọi giá trị khác)", NAVY),
                make_slicer("v801", "dim_date", "year", 12, 68, 140, 80, 1, "1. Năm", filter_eq_int("flt_d_y", "dim_date", "year", 2026)["filter"], border_hex="#D97706"),
                make_slicer("v802", "fact_sales_transaction", "channel", 160, 68, 155, 80, 2, "2. Kênh bán", filter_eq_str("flt_d_c", "fact_sales_transaction", "channel", "ONLINE")["filter"], border_hex="#D97706"),
                make_slicer("v803", "dim_product", "industry_group", 323, 68, 210, 80, 3, "3. Ngành hàng", filter_eq_str("flt_d_i", "dim_product", "industry_group", "Vệ sinh nhà cửa")["filter"], border_hex="#D97706"),
                make_card("v804", "fact_sales_transaction", "Doanh thu thuần", 541, 68, 195, 80, 4, "DOANH THU KHỐI DICE", "#C8102E", "Chính xác: 13.816.719 ₫"),
                make_card("v805", "fact_sales_transaction", "Số lượng hàng bán", 744, 68, 155, 80, 5, "TỔNG SL BÁN", "#D97706", "Trên 7 đơn trực tuyến"),
                make_card("v806", "fact_sales_transaction", "Số SKU phát sinh", 907, 68, 150, 80, 6, "SỐ MẶT HÀNG", "#0F6CBD", "Nhóm Vệ sinh nhà cửa"),
                make_card("v807", "fact_sales_transaction", "Lợi nhuận gộp", 1065, 68, 203, 80, 7, "LỢI NHUẬN GỘP DICE", "#6B46C1", "Biên LN gộp đạt 38,91%"),
                make_visual(
                    "v808", "clusteredBarChart", 12, 156, 760, 262, 8,
                    {"Category": {"projections": [col_proj("dim_product", "product_name")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Xếp hạng sản phẩm theo Doanh thu thuần trong khối Dice",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="Sub-cube 3 chiều: Năm = 2026 ∧ Kênh = ONLINE ∧ Ngành = Vệ sinh nhà cửa",
                    border_hex="#0F6CBD",
                    border_w="1.5D",
                    series_color="#0F6CBD",
                ),
                make_visual(
                    "v809", "clusteredColumnChart", 782, 156, 486, 262, 9,
                    {"Category": {"projections": [col_proj("dim_date", "month_label")]}, "Y": {"projections": [meas_proj("fact_sales_transaction", "Doanh thu thuần")]}},
                    "Phân bổ doanh thu khối Dice theo tháng",
                    sort_by_column("dim_date", "month_label", "Ascending"),
                    subtitle="Tập trung cao vào Tháng 07 & Tháng 08/2026",
                    series_color="#117865",
                ),
                make_visual(
                    "v810", "tableEx", 12, 426, 1256, 284, 10,
                    {"Values": {"projections": [
                        col_proj("dim_product", "sku"),
                        col_proj("dim_product", "product_name"),
                        col_proj("dim_product", "category_name"),
                        col_proj("dim_product", "brand"),
                        meas_proj("fact_sales_transaction", "Số lượng hàng bán"),
                        meas_proj("fact_sales_transaction", "Doanh thu thuần"),
                        meas_proj("fact_sales_transaction", "Lợi nhuận gộp"),
                    ]}},
                    "Bảng chi tiết các mặt hàng thuộc khối dữ liệu Dice",
                    sort_by_measure("fact_sales_transaction", "Doanh thu thuần", "Descending"),
                    subtitle="WinEco Nước lau sàn dẫn đầu doanh thu (4,45 tr ₫), Omachi Túi rác dẫn đầu SL (10 SP)",
                ),
            ],
        ),
    ]

    page_ids = []
    for pid, disp_name, page_filters, visuals in pages_spec:
        page_ids.append(pid)
        p_dir = os.path.join(defn_dir, "pages", pid)
        page_obj: dict = {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.0.0/schema.json",
            "name": pid,
            "displayName": disp_name,
            "displayOption": "FitToPage",
            "height": 720,
            "width": 1280,
        }
        if page_filters:
            page_obj["filterConfig"] = {"filters": page_filters}
        write_json(os.path.join(p_dir, "page.json"), page_obj)

        for vis in visuals:
            v_dir = os.path.join(p_dir, "visuals", vis["name"])
            write_json(os.path.join(v_dir, "visual.json"), vis)

    write_json(
        os.path.join(defn_dir, "pages", "pages.json"),
        {
            "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json",
            "pageOrder": page_ids,
            "activePageName": page_ids[0],
        },
    )

    write_json(
        PBIP_FILE,
        {
            "version": "1.0",
            "artifacts": [
                {
                    "report": {
                        "path": f"{PROJ_NAME}.Report",
                    }
                }
            ],
            "settings": {
                "enableAutoRecovery": True,
            },
        },
    )
    print(f" [OK] Đã tạo Power BI Project nâng cấp gồm {len(page_ids)} trang + Custom Theme tại: {PBIP_FILE}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sinh dự án Power BI WinCommerce_C12.pbip")
    parser.add_argument(
        "--source",
        choices=["postgres", "csv"],
        default="postgres",
        help="Nguồn dữ liệu cho Power BI: 'postgres' (mặc định, kết nối PostgreSQL wincommerce_dw) hoặc 'csv' (đọc trực tiếp c12_olap/data_dw/*.csv, không cần cài DB).",
    )
    parser.add_argument("--pg-host", default=os.getenv("PG_HOST", "127.0.0.1"))
    parser.add_argument("--pg-port", default=os.getenv("PG_PORT", "5432"))
    parser.add_argument("--pg-db", default=os.getenv("DW_DATABASE", "wincommerce_dw"))
    args = parser.parse_args()

    print(f"Chế độ nguồn dữ liệu: {args.source.upper()}")
    build_semantic_model(
        source_mode=args.source,
        pg_host=args.pg_host,
        pg_port=args.pg_port,
        pg_db=args.pg_db,
    )
    build_report()
