# AutoShift v8

Bản bàn giao tại `C:\AuotShift_v8`. Lõi và API mang phiên bản 8.6. Dự án chạy độc lập với v7.

## Mở trên máy này

1. Bấm đúp **start_web.cmd**. Giữ cửa sổ máy chủ mở.
2. Vào [http://127.0.0.1:8008](http://127.0.0.1:8008) và tạo tài khoản quản lý lần đầu.
3. **Lịch chính thức** ban đầu để trống. Mở **Lịch dự kiến** để xem lịch nền demo 2027 và quản lý đăng ký.
4. Ở **Kế hoạch tháng**, chạy Repair, xem kết quả rồi bấm **Công bố tạm**. Tại **Lịch dự kiến**, có thể xuất Excel và nhập lại bản lãnh đạo sửa. Bấm **Công bố chính thức** để đưa lịch sang **Lịch chính thức**.
5. Dùng **Cấu hình** để điều chỉnh thứ tự mục tiêu của bộ giải và quy tắc kiểm tra lịch vận hành. Dừng máy chủ bằng Ctrl+C.

Dữ liệu ví dụ là giả lập. Bản bàn giao không chứa tài khoản hoặc cơ sở dữ liệu vận hành v7. Tệp JSON năm chứa lịch và bối cảnh, có thể chuyển qua màn hình năm. Xem [cách chuyển dữ liệu](docs/WEB.md) trước khi dùng lịch thật.

## Cài bản ZIP trên máy mới

Giải nén vào thư mục riêng. Cài Python 3.12 trở lên. Mở PowerShell tại thư mục chứa run_web.py và chạy

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-web.txt
.\start_web.cmd
```

Bản ZIP chứa frontend/dist đã biên dịch. Nếu lấy mã nguồn chưa build hoặc sửa giao diện, cần Node.js 22.18+ và npm. Chạy `python setup_web.py --build-only` rồi khởi động lại. CSDL mặc định nằm ở `data/web/autoshift.sqlite3`. Sao lưu riêng trước khi nâng cấp.

## Bàn giao

- [Kiến trúc và vị trí sửa mã](docs/ARCHITECTURE.md)
- [Hướng dẫn web, phân quyền, nhập xuất và giới hạn](docs/WEB.md)
- [ORDER, seed, ý nghĩa và phạm vi các mục tiêu](docs/OBJECTIVES.md)
- [Lệnh Python độc lập và ví dụ dữ liệu](docs/CLI.md)
- [Cách kiểm thử](docs/VALIDATION.md)

ORDER đặt ưu tiên cho các mục tiêu mềm. Đổi ORDER không cần sửa seed. Quyền ca, khóa, thời điểm, hạn mức OT và ngân sách sửa vẫn có hiệu lực. Hai ORDER khác nhau có thể chọn cùng một lịch. Kết quả khả thi chưa chứng minh được tối ưu.
