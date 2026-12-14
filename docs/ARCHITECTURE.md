# Kiến trúc AutoShift v8

## Theo dõi một lần chạy

1. Vue lấy danh mục mục tiêu và cấu hình qua `/api/config`. Danh mục được lọc theo luồng. Mặc định nằm trong `autoshift/domain/objective_policy.py` và `settings.py`. Web lưu cấu hình riêng trong SQLite.
2. `autoshift_web/jobs.py` chụp cấu hình, dữ liệu ưu tiên đúng phạm vi, mốc phiên bản và tùy chọn của tác vụ. Worker chạy riêng để giao diện tiếp tục phản hồi.
3. `worker.py` đọc lịch nguồn và gọi luồng Python. Lõi không phụ thuộc FastAPI hay Vue. Lập mới tháng FRESH là lệnh Python và là bước con của ANNUAL. Web cung cấp ANNUAL, YEAR_BALANCE, REPLAN, REPAIR, TET_REPAIR.
4. Luồng tạo mô hình theo phạm vi, tìm lịch khả thi, kiểm tra gợi ý và chạy các bước theo ORDER. Mục tiêu ghép STABILITY mở rộng thành ba bước. Các bước ưu tiên sau phải giữ giới hạn đã đạt trước đó theo chính sách của luồng.
5. Worker kiểm tra độc lập lịch với đúng bối cảnh trả về, kiểm tra thay đổi dữ liệu trong lúc chạy rồi lưu phương án chờ. Quản lý xem trước và áp dụng. Nhật ký chi tiết và bảng điểm giúp kiểm tra quyết định.

## Cây thư mục

| Vị trí | Trách nhiệm |
|---|---|
| autoshift/domain | Đối tượng nghiệp vụ, đơn vị thời gian, tùy chọn, ORDER mặc định |
| autoshift/rules | Điều kiện tham gia, kiểm định lịch, kiểm định seed |
| autoshift/solver | Mô hình CP-SAT, registry mục tiêu, biểu thức điểm, engine tuần tự, ngân sách thời gian và mốc OT |
| autoshift/metrics | Tính lại chỉ số từ lịch để đối soát độc lập |
| autoshift/seeds | Tạo, so sánh và thử cải thiện lịch gợi ý |
| autoshift/workflows | Phạm vi giải, chuẩn bị đầu vào và phối hợp từng luồng |
| autoshift/storage, reporting | Đọc dữ liệu nguồn và xuất báo cáo lõi |
| autoshift_web/routes | HTTP theo nhóm tài khoản, danh mục, cấu hình, tháng, tác vụ, chuyển lịch năm |
| autoshift_web | Khởi tạo API, phân quyền, dịch vụ, SQLite, worker, báo cáo và Excel |
| frontend/src/views | Màn hình nghiệp vụ |
| frontend/src/components | Bảng lịch, dữ liệu ưu tiên, tiến độ và báo cáo từng mục tiêu |
| frontend/src/api.ts, types.ts, state.ts | Gọi API, hợp đồng dữ liệu và trạng thái dùng chung |
| config, data | Tệp lịch lễ mặc định và dữ liệu phát sinh. Chỉ có lịch giả lập đi cùng mã |
| tests, docs | Kiểm thử tự động, tình huống dài và tài liệu |
| run_*.py | Các điểm khởi chạy được giữ ở gốc để chạy trực tiếp từ VS Code |

## Tách kế hoạch và lịch vận hành

- `Store.compose()` ghép kế hoạch năm với `month_states.published_id` của từng tháng. Chỉ công bố tạm hoặc thu hồi tạm trong `operations/planning.py` thay đổi nguồn Repair. Worker so sánh đăng ký hiện tại với lần áp dụng trước để chuyển cả yêu cầu hủy.
- Phiên bản 6 thêm `job_title`, `notify_all_swaps` và `standalone` vào `employee_profiles` theo năm và ID. Hồ sơ độc lập được giữ khi hủy đề xuất đưa người vào lịch. `profiles.swap_recipients` lọc email trùng của những người bị ảnh hưởng và người nhận mọi thông báo. `Service.context` phục vụ tính toán, `display_context` dùng tên hồ sơ để hiển thị. Khi xem một phương án, áp dụng tên sau khi nạp thay đổi của phương án. Email chỉ lấy ở API quản lý nhân sự. Đổi hồ sơ không tăng `years.generation`.
- Từ SQLite web phiên bản 4, `proposal` và `proposal_baseline` tham chiếu cùng bản Repair công bố tạm hoặc Excel lãnh đạo. `current` và `baseline` tham chiếu cùng bản công bố chính thức. Khi chưa có bản tạm, trang dự kiến dùng lịch nền để nhận đăng ký.
- `operations/deltas.py` ghép mốc với `proposal_changes_json` hoặc `official_changes_json` theo ngày và ID nhân sự. Chỉ lưu mã khác mốc. Dùng hàm `load` cả khi đọc biên tháng. Không dùng riêng `version_id` làm khóa bộ nhớ đệm của lịch vận hành, vì ID chỉ mốc gốc. Dùng tháng, loại lịch và `revision`.
- Khi sửa, đổi hoặc hoàn tác, `operations/swaps.py` ghi phần chênh và nhật ký trong một giao dịch. `operation_events.changes` lưu mã trước và sau của từng ô. Các sự kiện này để trống `before_id` và `after_id`. Lọc lịch sử theo tháng và loại lịch, sắp xếp theo ID. Mỗi sự kiện công bố tạm đánh dấu đầu một đợt, thu hồi kết thúc đợt. Không dùng riêng `epoch` để phân biệt các đợt tạm.
- Khi công bố chính thức, lưu bản dự kiến đã ghép làm mốc, dùng lại phiên bản trùng nội dung. Thu hồi có thể giữ các thay đổi hoặc lấy lại mốc chính thức, sau đó tính lại chênh lệch dự kiến. Các bản lịch cũ và nhật ký trước nâng cấp được giữ nguyên.
- `operations/codes.py` định nghĩa riêng mã ca vận hành. `DUTIES` tách ca kép để tính công và kiểm tra, `ALTERNATIVES` cung cấp phương án cùng ngày cho giao diện và kiểm tra lại ở máy chủ. Cặp đổi nguyên ô gửi `[a,b]`, gộp hoặc tách gửi `[a,b,mã mới của a]`. Máy chủ tự xác định mã của b. Không thêm mã kép vào miền giá trị của bộ giải.
- `schedule_checks/` kiểm tra lịch vận hành. `policy.py` định nghĩa hai cấu hình độc lập và thứ tự `CHECK_RULES`. `requirements.py` chuẩn bị định biên, ID phụ trách theo ngày và lịch giáp tháng. Khi thêm tiêu chí dạng đạt/thiếu, khai báo chế độ trong `RuleSet`, thêm nhãn vào `CHECK_RULES`, bổ sung hàm vào `messages` trong `checker.py` và công thức vào `formulas` trong `excel.py`. Web tự nhận nhãn và thứ tự. Tham số số học mới cần thêm ô nhập trong `OperationalPolicy.vue`. Kiểm thử cả hai cách tính trong `tests/test_check_consistency.py`.
- `operation_events` ghi thay đổi và giữ tệp nhập. `operation_requests` lưu các đề nghị cần xác nhận. API kiểm tra phiên bản tháng khi lưu và từ chối ghi đè thay đổi của người khác.
- Hai màn hình Vue dùng chung `components/operations/CalendarBoard.vue`. Các hộp thoại đăng ký, lịch sử, quản lý đợt và kiểm tra trước khi lưu nằm trong cùng thư mục. Hợp đồng HTTP ở `autoshift_web/routes/operations.py`.

- `MonthlyView.vue` kiểm tra số phiên bản tháng qua `/api/operations/index` và chỉ tải lại khi có thay đổi. `view=planning` ưu tiên kết quả Repair chưa áp dụng còn hợp lệ, còn lại hiển thị nguồn. Thành phần `RepairRegistrations.vue` dùng chung cách dựng ô đăng ký trong `components/operations/registrations.ts` với Lịch dự kiến. Chỉ lịch nguồn hiển thị yêu cầu chờ trên ô, kết quả đã chạy giữ nguyên so sánh trước và sau.

## Chỉnh gì ở đâu

- Đổi ưu tiên đang sử dụng trên web trong **Cấu hình**. Ưu tiên mặc định trong mã chỉ cấp giá trị ban đầu và phục vụ CLI. Cấu hình web đã lưu có hiệu lực riêng.
- Đổi cách tính điểm cần cập nhật biểu thức trong solver, cách tính độc lập trong metrics và kiểm thử đối chiếu. Đăng ký mã mới tại solver/objective_registry.py, khai báo đầu vào và phạm vi, bổ sung nhãn trong autoshift_web/config.py. Kiểm tra cả khi chọn và bỏ mục tiêu.
- Đổi rule cứng cần cập nhật cả mô hình và bộ kiểm định độc lập. Thêm ca kiểm thử vi phạm tại biên ngày, tháng và phạm vi sửa.
- Thêm trường web cần kiểm tra kiểu đầu vào, cách lưu, bản chụp gửi cho worker, kiểu TypeScript và cách hiển thị. Nếu thay schema, viết đường nâng cấp cho CSDL đang dùng.
- Khi sửa bước gợi ý, so sánh với trường hợp tắt seed. Kiểm tra mốc OT, lịch khóa, số ô được sửa và điểm theo ORDER. Tránh ghi ràng buộc thử nghiệm vào mô hình chính.

## Đọc báo cáo

Cột trước là điểm lịch ứng viên khi bắt đầu tối ưu chính. Số ô đổi so trực tiếp với lịch tham chiếu. OPTIMAL chỉ chứng minh tối ưu cho bước trong mô hình và phạm vi đó. FEASIBLE là đã có nghiệm. TIMEOUT_WITH_INCUMBENT giữ nghiệm đã kiểm tra khi hết thời gian. NOT_RUN cho biết bước chưa chạy. Với ANNUAL cần đọc từng khối tháng, kể cả khối lễ liên tháng. Không suy ra tối ưu toàn năm từ tối ưu từng khối.

## Thông báo đổi ca (schema 7)

- Chạy một tiến trình web. `operations/swaps._commit` ghi `operation_events` và `mail_outbox` trong cùng giao dịch SQLite. Mỗi sự kiện chính thức có tối đa một mục thư. Chỉ chốt tên người bị ảnh hưởng và email tại thời điểm lưu. Mã ca lấy từ log, không sao chép lịch tháng hoặc nội dung CT/ĐT vào thư.
- `notifications/outbox.py` chạy nền theo vòng đời API. Mở kết nối SMTP sau khi đóng giao dịch SQLite. Chỉ thử lại các địa chỉ chưa được chấp nhận. SMTP có thể trả kết quả không rõ khi mất mạng sau DATA nên không bảo đảm chống trùng tuyệt đối.
- `notifications/templates.py` dựng thư văn bản. `notifications/mailer.py` dùng Gmail SMTP qua TLS cổng 465, ẩn danh sách địa chỉ nhận, mã hóa mật khẩu bằng Windows DPAPI. `web_meta.gmail` lưu cấu hình. Biến môi trường máy chủ được ưu tiên. API quản lý ở `routes/notifications.py`. Kiểm thử ngoại tuyến trong `tests/test_mail.py`.
