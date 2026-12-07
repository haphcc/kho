# Hướng dẫn mở Power BI & nạp dữ liệu (Câu 12)

## 1. Mới tải dự án từ Git về (Mặc định — không cần cài CSDL)

1. Cài **Power BI Desktop** và **Python** (đảm bảo đã có thư viện `pandas`: `pip install pandas`).
2. Mở terminal tại thư mục gốc của repo (`d:\kho` hoặc thư mục bạn vừa `git clone`) và chạy:
   ```powershell
   python c12_olap/create_pbip_project.py --source csv
   ```
   *(Lệnh này cấu hình file Power BI đọc trực tiếp từ 13 file CSV chuẩn Star Schema trong `c12_olap/data_dw/`.)*
3. Mở file **`c12_olap/WinCommerce_C12.pbip`** bằng Power BI Desktop.
4. Nếu được hỏi quyền truy cập file, chọn **Connect** → bấm **`Refresh`** trên thanh công cụ để nạp dữ liệu.

---

## 2. Dành cho thành viên đã có sẵn PostgreSQL `wincommerce_dw`

Nếu máy bạn đã có database `wincommerce_dw` (schema `dw` gồm 9 bảng `dim_*` từ các câu trước):

1. Cài driver Python nếu chưa có: `pip install psycopg2-binary pandas`
2. Nạp 4 bảng Fact vào PostgreSQL (thay `"1"` bằng mật khẩu PostgreSQL của bạn):
   ```powershell
   $env:PG_PASSWORD="1"
   python c12_olap/load_facts_to_postgres.py
   ```
3. Chuyển nguồn Power BI sang PostgreSQL:
   ```powershell
   python c12_olap/create_pbip_project.py --source postgres
   ```
4. Mở **`c12_olap/WinCommerce_C12.pbip`** → bấm **`Refresh`**.
5. Khi Power BI hỏi đăng nhập, chọn tab **Database** → nhập User `postgres` và mật khẩu máy bạn → bấm **Connect** (chọn **OK** nếu có cảnh báo SSL localhost).
