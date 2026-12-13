# Web Động Quản lý Hoá đơn gốc, Tờ khai & Đọc XML (FastAPI + NTD UI)

Ứng dụng web động đầy đủ, **không cần Chrome Extension**, cho phép đăng nhập **1 chỗ duy nhất ngay trên trình duyệt** để kết nối:
- `hoadondientu.gdt.gov.vn` (Đồng bộ & tải hàng loạt XML hoá đơn gốc, xuất Excel)
- `dichvucong.gdt.gov.vn` (Hồ sơ, tờ khai nộp từ 01/07/2025)
- `thuedientu.gdt.gov.vn` (Hồ sơ, tờ khai & giấy nộp tiền trước 01/07/2025 và giai đoạn 07–12/2025)
- Bộ đọc mọi định dạng tệp XML (Hoá đơn TT78, Tờ khai HTKK, Giấy nộp tiền) + In/Lưu PDF.

## 1. Chạy trực tiếp trên máy tính
```bash
pip install -r requirements.txt
uvicorn server:app --host 0.0.0.0 --port 8000
```
Mở trình duyệt vào `http://localhost:8000`.

## 2. Đưa lên mạng miễn phí (Render / Railway / VPS)
Đẩy thư mục này lên GitHub và tạo dịch vụ Web Service dùng `Dockerfile` có sẵn. Sau khi có tên miền (ví dụ `https://hoadon-ntd.onrender.com`), bạn chỉ cần trỏ link nút **Dùng Online** của Sản phẩm #03 trên `danh.zya.me` sang địa chỉ đó.
