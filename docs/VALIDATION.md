# Kiểm thử và tiêu chí bàn giao

Mở PowerShell ở gốc dự án. Dùng Python có cài thư viện dự án. Nếu dùng môi trường ảo, thay python bằng .\.venv\Scripts\python.exe.

## Bộ kiểm thử thường xuyên

```powershell
python -m pip install -r requirements-web-dev.txt
python -m pytest -q
```

Bộ kiểm thử bao gồm rule, đối chiếu điểm với mô hình CP-SAT, lịch khóa, OT, lưu cấu hình, dữ liệu theo năm, API, Excel, khởi động và nhập xuất lịch năm. Trong môi trường Python 3.14.2 đã thấy cảnh báo Starlette về httpx dùng cho TestClient. Kiểm tra lại tương thích khi nâng phiên bản thư viện thử nghiệm.

## Chạy bộ giải thật với dữ liệu giả lập

```powershell
python tests/run_v8_integration.py --generate
python tests/run_web_pipeline.py
```

Lệnh đầu lập lịch 2027 với 13 SHIFT và ba mục tiêu NIGHT_MONTH, WORK_MONTH, HOLIDAY_FAIR, giới hạn 2 giây mỗi bước. Đọc lại cả bối cảnh và lịch của kết quả trước khi kiểm định. Sau đó thử độc lập bốn luồng với danh mục mục tiêu đảo ngược. Cân năm và thay nhân sự mở tháng 12, repair thường và Tết mở tháng 1. Mỗi bước kiểm tra thứ tự đã mở rộng và có điểm trước/sau. Bỏ --generate để dùng lịch năm kèm bản giao.

Lệnh thứ hai tạo SQLite tạm, nhập lịch, thêm người từ tháng 12, chạy hai worker REPLAN rồi YEAR_BALANCE qua API, áp dụng từng phương án, đọc nhật ký và kiểm tra tháng 1–11. Tình huống này yêu cầu tháng 12/2027 vẫn là tương lai theo đồng hồ máy. Cần đổi bộ dữ liệu thử khi mốc này đã qua.

## Kiểm thử Chrome thật

Cần Chrome, giao diện đã build và thư viện kiểm thử. Dùng CSDL tạm để tạo tài khoản, lưu ngày công bố, sửa ORDER, tải lại trang, chạy repair, kiểm tra nhật ký, mở bảng điểm và kiểm tra chiều rộng màn hình cấu hình ở 390 px.

```powershell
python -m pip install playwright==1.66.0
python tests/browser_smoke.py
python tests/browser_operations.py
```

Lệnh thứ hai chạy đăng ký hai tháng, bắt buộc nội dung CT, Repair bằng worker thật, công bố tạm, xuất và nhập Excel, công bố chính thức, đổi ca, tải lại trang và đổi về mã gốc. Hai phiên Chrome độc lập kiểm tra việc thêm, sửa, xóa đăng ký trên màn hình Repair của quản lý, khóa công bố phương án cũ, nhân viên nhận lịch mới và quản lý nhìn thấy các lần đổi của nhân viên. Kiểm tra màu vàng trên từng ô, đổi về mã gốc ở chiều rộng 390 px. Dùng dữ liệu mẫu khi tháng 1/2027 còn ở tương lai.

## Đọc kết quả

- Thử nghiệm tháng 1 trong test_v8_policy.py có một đăng ký bắt buộc và một nguyện vọng nghỉ. STABILITY trước giữ mức 2 ô đổi và bỏ lỡ nguyện vọng. PREFERENCES trước đáp ứng nguyện vọng với 4 ô đổi.
- Cùng tệp kiểm tra mốc OT và quyền giảm công khi đảo ORDER, bật/tắt seed. Phần sử dụng đã đăng ký là 300 phút. Đây là kiểm tra hồi quy cụ thể. Thời gian tìm kiếm và dữ liệu khác vẫn có thể cho nghiệm khác.
- Trong lần chạy nhanh đủ năm và bốn luồng, lịch đều hợp lệ. Bốn luồng còn mục tiêu ngoài biên. Riêng REPLAN có bước EDIT_CLUSTER hết thời gian và dùng nghiệm đã xác minh. Khi cần so sánh chất lượng, nên chạy với thời gian thực tế và xem điểm từng mục tiêu.
- Chưa nghiệm thu trên dữ liệu nhân sự thật. Trước khi áp dụng thực tế cần đối chiếu đầu vào, ngày nghỉ, quota, định biên, thời điểm hiệu lực và sổ OT của đơn vị.

## Chuyển định biên từ ngày 01/07/2027

Chạy ba tình huống độc lập bằng tài khoản thử và cơ sở dữ liệu tạm. Cần đồng hồ hệ thống trước mốc hiệu lực 01/07/2027. Kết quả lần chạy mới cập nhật các tệp thử tương ứng trong `data/validation/midyear_*`.

```powershell
python tests/run_midyear_staffing.py
python tests/run_midyear_staffing.py --shift-only
python tests/run_midyear_staffing.py --count 13
```

Lệnh đầu thêm người số 14–16, giữ quyền hỗ trợ của ADMIN. Lệnh thứ hai cũng thêm ba người và tắt hỗ trợ ADMIN trong nửa cuối năm, kể cả ngày lễ. Lệnh cuối duy trì 13 SHIFT và quyền hỗ trợ ADMIN để so sánh. Mỗi lần dùng ORDER mặc định, 4 luồng xử lý và 5 giây mỗi bước tối ưu. Các tham số kèm trong tệp báo cáo. Nghiệm có thể khác nhau giữa các lần chạy.

Sau khi áp dụng REPLAN, cân lại từ tháng 7 và áp dụng YEAR_BALANCE, chọn người SHIFT có mã lớn nhất đang trực ngày 15/7 để đăng ký BKĐ và công bố tạm kết quả REPAIR. Từng kết quả được đọc lại từ API, kiểm định cả 365 ngày và đếm đủ 4 người mỗi ca trong 552 ca từ 01/07 đến 31/12. Kiểm tra toàn bộ ô trước ngày hiệu lực. Lịch mẫu đã có ca 2 ngày 15/03 cần 4 người. Sau REPAIR, đối chiếu cả 11 tháng ngoài tháng sửa và ô bắt buộc.

Số ca ADMIN bao gồm hỗ trợ lễ. Mục tiêu ADMIN_USE chỉ tính ca hỗ trợ ngoài lễ. Điểm EXCESS gộp phần vượt năm và vượt tháng, có thể trùng thời gian. Không dùng điểm này làm số giờ thanh toán.

## Lưu lịch vận hành

Chạy `python -m pytest -q tests/test_operations.py tests/test_web_official.py` để kiểm tra số bản tháng khi sửa, đổi, hoàn tác, chuyển đổi từ CSDL phiên bản 3, khôi phục khi ghi thất bại và tô vàng trên Excel. Khi thử nâng cấp trên dữ liệu thật, dùng bản sao SQLite, so sánh lịch từng ô, nguồn kế hoạch, lịch sử và kiểm tra khóa ngoại.

## Đối chiếu quy tắc vận hành

Chạy `python -m pytest -q tests/test_excel_checks.py tests/test_check_consistency.py tests/test_operations.py`. Trên Windows có Excel, đặt `$env:AUTOSHIFT_TEST_EXCEL="1"` trước khi chạy để Excel thực sự tính lại file thử trong thư mục tạm. Bài kiểm thử so sánh kết quả từng ngày với web trước và sau khi sửa ngày cuối tháng.
