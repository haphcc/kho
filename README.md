# Kho Dữ Liệu WinCommerce (WinCommerce Data Warehouse)

Dự án triển khai kho dữ liệu phân tích cho chuỗi bán lẻ WinCommerce, phân chia cấu trúc mã nguồn theo đúng thứ tự các câu:

## Cấu trúc thư mục theo thứ tự các câu

- **`c9_scd/` (Câu 9)**: Triển khai Slowly Changing Dimensions (SCD Type 1 & SCD Type 2)
  - Hiện thực hóa 4 kịch bản nghiệp vụ: `DIM_STORE`, `DIM_CUSTOMER`, `DIM_PRODUCT`, `DIM_SUPPLIER`.
  - Thiết kế chuẩn 5 cột metadata Kimball: `effective_from`, `effective_to`, `is_current`, `version_num`, `row_hash`.
  - Phép toán Roll-up, Drill-down, Time-travel Query và so sánh đối chứng rủi ro sai lệch số liệu nếu áp dụng sai SCD Type 1.
  - Hướng dẫn & Báo cáo: [c9_scd/README_SCD.md](c9_scd/README_SCD.md)

- **`c10_11/` (Câu 10 & Câu 11)**: Quy trình ETL Data Warehouse (`wincommerce_dw`)
  - **Câu 10**: Quy trình ETL trích xuất, làm sạch và nạp dữ liệu vào 9 bảng Dimension (`dw.dim_*`) kèm cấp phát Surrogate Key.
  - **Câu 11**: Quy trình ETL nạp dữ liệu vào các bảng Fact (`dw.fact_*`) tra cứu Surrogate Key theo thời gian giao dịch.
  - Hướng dẫn & Báo cáo: [c10_11/README_FACT_DIM_DWH.md](c10_11/README_FACT_DIM_DWH.md)

- **`c12_olap/` (Câu 12)**: Thiết kế báo cáo phân tích thống kê & thao tác OLAP trên Power BI
  - Bộ 8 hình ảnh báo cáo phân tích bán hàng, sản phẩm, tồn kho, nhà cung cấp và minh họa 4 thao tác `Roll-Up`, `Drill-Down`, `Slice`, `Dice` từ dữ liệu thực tế `wincommerce_dw`.
  - Dự án Power BI tương tác (`WinCommerce_C12.pbip`) kết nối trực tiếp PostgreSQL `wincommerce_dw` (hỗ trợ chuyển sang CSV cho máy chưa cài DB).
  - Hướng dẫn mở Power BI & nạp dữ liệu: [c12_olap/README.md](c12_olap/README.md)

- **`database/`**: Kịch bản DDL và dữ liệu mẫu của 2 CSDL nghiệp vụ nguồn OLTP:
  - `multichannel_sales`: Bán lẻ đa kênh (Microsoft SQL Server).
  - `logistics_purchasing`: Chuỗi cung ứng, kho vận và mua hàng (PostgreSQL).

- **`baocao.sql`**: Báo cáo các câu truy vấn phân tích nghiệp vụ OLAP (Câu 3 & Câu 4).
- **`db_connect.py`**: Module kết nối CSDL tập trung (SQL Server, PostgreSQL, DuckDB).
