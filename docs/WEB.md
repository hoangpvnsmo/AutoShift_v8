# AutoShift Web v8

Xem [hướng dẫn khởi động](../README.md) để cài đặt.

Mở **http://127.0.0.1:8008**, tạo tài khoản quản lý ở lần đầu. Sau đó có thể
bấm `start_web.cmd` để chạy. Bản frontend đã build không cần Node khi vận hành;
chỉ cần Node khi cài đặt hoặc sửa/build giao diện.

Nếu bấm chạy lần nữa trong khi AutoShift đã mở, chương trình in địa chỉ đang
chạy rồi thoát bình thường. Mở địa chỉ đó để sử dụng; không cần chạy thêm server.
Muốn khởi động lại sau khi sửa Python: dừng cửa sổ server cũ bằng Ctrl+C rồi chạy
lại. Không mở hai server cùng một CSDL web.

`setup_web.py` cũng nhận Node portable trong `.tools/`. Không thay Execution Policy
của Windows. Nếu chỉ sửa giao diện: `python setup_web.py --build-only`.

Nếu vừa cài Node nhưng VS Code chưa nhận lệnh `node`, script còn dò trực tiếp
thư mục cài đặt Windows (`Program Files/nodejs` hoặc `LocalAppData/Programs/nodejs`).
Chạy lại `python setup_web.py`; dòng `Using Node.js` cho biết bản Node được dùng.
Nếu vẫn không tìm thấy, kiểm tra đã cài chương trình Node.js trên máy và đóng hẳn
VS Code rồi mở lại để nhận PATH mới.

Bấm **☰** ở góc trên bên trái để ẩn hoặc hiện menu. Trên máy tính, bảng lịch sẽ mở rộng khi ẩn menu và trình duyệt ghi nhớ lựa chọn khi tải lại trang. Trên điện thoại, menu mở phủ lên lịch và tự đóng khi chọn mục. Bạn cũng có thể nhấn **Esc** hoặc chạm ra ngoài để đóng.

### Xem lịch trên điện thoại

Vuốt ngang để xem các ngày và năm cột tổng cuối tháng. Khi cuộn, tên điều độ viên và tiêu đề ngày đứng yên. Cột ID được ẩn. Bấm **Chú thích** để xem mã ca và màu sắc.

Trên **Lịch chính thức**, **Lịch dự kiến** và **Kế hoạch tháng**, nút mở rộng ở góc trên bên phải dành phần lớn màn hình cho bảng. Khi đổi ca, bấm **Đổi ca** trước rồi mở rộng nếu cần. Có thể xoay điện thoại giữa lúc chọn hai ô. Bấm **Thu nhỏ** để hiện lại các công cụ.

## Hồ sơ điều độ viên

Tại **Nhân sự → Sửa**, quản lý có thể đổi tên và email, để trống email hoặc tìm theo email. ID đã có được khóa. Hồ sơ áp dụng cho mọi tháng cùng năm và ID, kể cả các tháng đã công bố. Đổi tên không chuyển tài khoản đăng nhập. Nếu thay người, cần kiểm tra riêng quyền tài khoản. Lịch, công, CT, ĐT và giờ làm thêm của ID vẫn giữ nguyên. Tệp đã tải xuống không tự cập nhật.

Tại **Nhân sự → Thêm nhân sự**, nhập chức danh tùy ý. Giữ **Không tham gia đi ca** cho người chỉ cần lưu trong danh sách phòng. Họ không vào lịch hoặc thống kê công. Chức danh không cấp quyền. Để đưa một người vào danh sách nhận mọi thông báo đổi ca chính thức, nhập email và tích ô nhận thông báo. Người có ca bị thay đổi sẽ được đưa vào danh sách nếu có email, kể cả khi không tích ô này.

Chỉ sửa hồ sơ thì lưu ngay, kể cả khi đang xem tháng đã qua. Nếu đổi cả quyền xếp lịch hợp lệ, hồ sơ cập nhật ngay và quyền mới chờ Replan khi năm đã có lịch. Hủy thay đổi quyền không hủy hồ sơ đã lưu của ID hiện có. Email chỉ hiển thị cho quản lý.

### Thông báo email

1. Trong **Nhân sự**, kiểm tra email theo năm và tích nhận mọi thay đổi cho người cần theo dõi. Người có ô thay đổi tự động được chọn nếu có email.
2. Trên máy chủ Windows, mở web qua localhost hoặc HTTPS bằng tài khoản quản lý. Tại **Cấu hình → Thông báo email**, nhập Gmail gửi, tên hiển thị và mật khẩu ứng dụng 16 ký tự. Địa chỉ web tùy chọn là địa chỉ gốc mà người nhận truy cập được. Lưu khi còn tắt và gửi thử về chính Gmail gửi.
3. Sau khi kiểm tra thư thử, bật gửi tự động và lưu. Để trống mật khẩu để giữ nguyên khi dùng cùng Gmail. Khi đổi máy hoặc tài khoản Windows chạy web, nhập lại mật khẩu. Máy chủ có thể dùng biến môi trường AUTOSHIFT_GMAIL_PASSWORD thay cho mật khẩu trên giao diện.
4. **Lịch sử → Email đổi ca → Làm mới** hiển thị 200 mục, ưu tiên lỗi. Mở số địa chỉ để xem ai chưa được gửi. Trạng thái đã gửi nghĩa là Gmail đã nhận thư để chuyển tiếp. Khi gặp lỗi, hệ thống thử lại sau 30 giây, 2 phút rồi 10 phút. Nếu bị gián đoạn khi đang gửi, kiểm tra thư đã gửi theo mã sự kiện trước khi bấm Gửi lại.
5. Khi tắt, các thư đang chờ tạm dừng và tiếp tục khi bật lại. Thư đang chuyển có thể vẫn hoàn tất. Thay đổi phát sinh trong thời gian tắt sẽ không gửi bù. Không gửi lịch dự kiến, công bố, yêu cầu đang chờ xác nhận hoặc thao tác xem trước.

## Quy trình tháng

| Màn hình | Người dùng | Công việc |
|---|---|---|
| Lịch dự kiến | Nhân viên | Đăng ký cho mình khi mở đợt, xem bản công bố tạm, đổi ca trước khi công bố chính thức |
| Kế hoạch tháng | Quản lý | Xem đăng ký, chạy Repair thường hoặc Tết, xem các phương án, công bố tạm hoặc thu hồi |
| Lịch dự kiến | Quản lý | Mở nhiều tháng, đặt hạn, xuất Excel, nhập bản lãnh đạo, công bố chính thức hoặc thu hồi |
| Lịch chính thức | Mọi tài khoản | Xem tháng đã phát hành. Nhân viên và quản lý được đổi ca. Tài khoản chỉ xem không được sửa |

### 1. Đăng ký

Ở **Lịch dự kiến → Quản lý đăng ký**, chọn một hoặc nhiều tháng có lịch nền. Hạn tùy chọn tính đến hết ngày đã chọn. Quản lý có thể nhập hộ cả khi đóng đăng ký, trừ tháng đã công bố chính thức.

Bấm **Đăng ký** và chọn ô trên hàng nhân sự. Có thể chọn khoảng ngày trong cùng tháng. BKĐ (bất khả dụng) không cần lý do. CT (công tác) và ĐT (đào tạo) bắt buộc nhập một dòng nội dung, tối đa 300 ký tự. Chọn ô đã đăng ký để thay thế hoặc xóa. Đăng ký chưa thay đổi ca trực. Nội dung đăng ký xuất hiện trên lịch dự kiến và trong tệp Excel dự kiến, nên chỉ nhập thông tin cần cho phân ca.

### 2. Chọn phương án Repair

Trong **Kế hoạch tháng → Lịch nguồn**, ô có thay đổi hiển thị ca gốc phía trên và mã đăng ký phía dưới. Rê chuột hoặc bấm vào ô đăng ký để đọc nội dung. Dòng tổng đếm số ô theo ngày và loại. Bấm **Xem chi tiết** để mở danh sách. Sửa hoặc xóa đăng ký tại **Lịch dự kiến**. Lịch nguồn, tổng công và tệp Excel của lịch nguồn vẫn giữ dữ liệu gốc cho tới khi chọn một phương án Repair.

Màn hình kiểm tra thay đổi đăng ký khoảng 5 giây một lần. Nếu đang xem **Kết quả Repair**, bảng vẫn so sánh trước và sau lần chạy đã chọn. Cuối mỗi hàng ở **Kết quả Repair**, năm cột Công, Đêm, Ngày, Chiều và Lễ hiển thị số trước Repair phía trên và số sau Repair phía dưới. Nền xanh nhạt ở dòng dưới đánh dấu số đã thay đổi. Khi có đăng ký thay đổi, nút công bố tạm bị khóa. Bấm **Xem đăng ký mới** để chuyển về nguồn và kiểm tra trước khi chạy lại.

Ở **Kế hoạch tháng**, chạy Repair, kiểm tra thay đổi và chọn **Công bố tạm**. Hệ thống đóng đăng ký tháng đó và mở **Lịch dự kiến**. Nếu có đăng ký thay đổi sau lần chạy, phải chạy lại. Đăng ký đã áp dụng rồi bị xóa sẽ được chuyển thành yêu cầu hủy trong lần Repair tiếp theo.

**Thu hồi công bố tạm** phục hồi nguồn tính trước đó nếu vẫn hợp lệ. Khi lịch dự kiến đã được chỉnh bằng tay hoặc đã nhập Excel, cần thu hồi trước khi thay bằng phương án khác. Kiểm tra và lưu bản đang làm trước khi thu hồi. Nếu đã công bố chính thức, thu hồi bản chính thức trước.

Nguồn của Repair tiếp theo, Replan, cân bằng năm và báo cáo kế hoạch là bản Repair đã chọn cho tháng đó, hoặc kế hoạch năm khi chưa chọn Repair. File lãnh đạo và các lần đổi ca chỉ tác động tới lịch vận hành. Ở cuối mỗi hàng trên Lịch dự kiến và Lịch chính thức có năm cột Công, Đêm, Ngày, Chiều, Lễ. Các tổng trên màn hình và Excel tính theo lịch hiện hành của từng tab. Đăng ký đang chờ xử lý chưa được tính vào các tổng này.

Trên **Lịch dự kiến**, **Lịch chính thức** và file Excel xuất từ hai tab này, cả hai nhóm điều độ viên đều được tính 1 công cho mỗi ngày có mã 1, 2, 3, T, CT hoặc ĐT. OFF và BKĐ tính 0 công. Cột Lễ chỉ đếm ca 1, 2, 3 vào ngày lễ. Khi nhập lại Excel, hệ thống tính lại từ các ô ngày, bỏ qua số tổng trong file. Bộ lập lịch tự động vẫn chỉ cho phép T với nhóm đi ca bán phần.

### 3. Duyệt và công bố

Tại **Lịch dự kiến**, xuất Excel để gửi lãnh đạo. Dùng **Nhập lịch lãnh đạo** với tệp .xlsx tối đa 5 MB, giữ nguyên ID, tháng và các cột ngày. Ô trống là OFF. Không dùng công thức trong vùng mã ca. So sánh các ô thay đổi và kết quả kiểm tra trước khi lưu. Có thể tải lại tệp gốc từ **Lịch sử**. Có thể bỏ qua bước nhập nếu lịch dự kiến đã phù hợp.

Sau khi anh em đổi ca xong, quản lý chọn **Công bố chính thức**. Hệ thống kiểm tra theo quy tắc của lịch chính thức và lưu bản mốc. **Lịch chính thức** mở tháng đã công bố mới nhất. Tháng chưa công bố để trống. Nếu nhầm, vào **Lịch dự kiến → Thu hồi công bố** để giữ các lần đổi sau công bố hoặc trở về đúng bản lúc công bố. Lần phát hành kế tiếp tạo mốc mới.

### 4. Đổi ca

Bấm **Đổi ca**, chọn từng cặp ô trong tháng rồi xem trước. Cho phép đổi hộ hai đồng nghiệp và chọn nhiều cặp. Có thể đổi nguyên ô giữa ca 1, 2, 3, ca kép `1,3` và ngày nghỉ. Nhân viên được sửa từ hôm nay trở đi. Quản lý có thể sửa ngày đã qua, sửa mã trực tiếp hoặc hoàn tác lần đổi gần nhất trong lịch sử. Khi lịch đã được người khác cập nhật, tải lại tháng trước khi thao tác lại.

Cả hai lịch tô **vàng nhạt** toàn bộ ô đã đổi, kể cả trong file Excel xuất ra. Lịch dự kiến so với bản công bố tạm hoặc bản Excel lãnh đạo vừa nhập gần nhất. Lịch chính thức so với thời điểm công bố chính thức. Khi công bố, các lần đổi đã thống nhất ở lịch dự kiến trở thành một phần của mốc chính thức. Đổi về đúng mã ban đầu sẽ hết màu. Bấm vào ô để xem chi tiết. Lịch tự cập nhật sau khoảng 5 giây khi không có thao tác đang mở.

**Ca kép 1,3** áp dụng cho Lịch dự kiến sau công bố tạm và Lịch chính thức đang phát hành. Chọn hai người trong cùng ngày. Với ca 1 và 3, chọn gộp cho một người, người còn lại nghỉ. Với ca kép và ô nghỉ, chọn chuyển riêng ca 1 hoặc 3. Mặc định luôn là đổi nguyên ô. Các lựa chọn áp dụng riêng cho từng cặp trước khi bấm **Xem trước**. Quản lý cũng có thể chọn `1,3` trong **Sửa ô**.

Một ô `1,3` được tính hai công, một đêm và một chiều. Ngày lễ tính hai công lễ. Đủ người và phụ trách xét riêng từng ca. Khi xét gối ca hôm sau, người đã đi ca kép chỉ được tính một lần trong mỗi ca. Không có kiểm tra khoảng nghỉ giữa hai ngày trong bộ kiểm tra vận hành. Nhập đúng `1,3` trong Excel, giữ định dạng văn bản của ô. Năm cột tổng bên phải là số liệu lúc xuất. Khi nhập lại, hệ thống tính lại theo các ô lịch. Ca kép không phải mã đăng ký và không truyền về Repair.

## Kiểm tra lịch vận hành

Trong **Cấu hình → Kiểm tra lịch vận hành**, thiết lập riêng cho dự kiến và chính thức. Mỗi tiêu chí có ba mức **Bắt buộc**, **Cảnh báo**, **Tắt**.

- Số người mỗi ca theo định biên từng ngày hoặc số chính xác do quản lý nhập.
- Số điều độ viên phụ trách theo từng ca hoặc ngưỡng tối thiểu đã chọn.
- Số người trong ca đã trực một ca bất kỳ vào ngày trước. Kiểm tra cả biên tháng nếu có lịch liên quan. Khi thiếu lịch hôm trước, giao diện cảnh báo chưa đủ dữ liệu và yêu cầu xác nhận nếu đang bật kiểm tra.

Năm dòng dưới lịch trên web và Excel giúp đối chiếu ba tiêu chí. Quyền phụ trách được tính theo từng ngày. Khi bật gối ca và đã có lịch ngày đầu tháng sau, Excel xuất từ lịch dự kiến hoặc chính thức có thêm dòng kiểm tra gối ca của ngày đó ở cột cuối tháng. Excel dùng dữ liệu giáp tháng và cấu hình tại thời điểm tải. Nếu có thay đổi bên ngoài file, hãy xuất lại để cập nhật. Kiểm tra khi lưu chạy trên máy chủ. Các thao tác vận hành không chạy bộ kiểm định của bộ giải, nên quản lý cần tự xem xét các điều kiện khác như nghỉ giữa ca hay hạn mức OT. Lập kế hoạch vẫn dùng đầy đủ điều kiện của lõi.

Mặc định đổi trực tiếp. Nếu bật yêu cầu xác nhận, mỗi người bị thay đổi ngoài người đề nghị cần có tài khoản gắn đúng ID để đồng ý. Lịch chỉ thay đổi sau xác nhận cuối. Hủy đề nghị còn chờ trước khi công bố nếu chưa đủ người đồng ý.

## Nâng cấp từ phiên bản web trước

Sao lưu SQLite trước khi chạy. Khi mở lần đầu, hệ thống nâng cấu trúc web lên phiên bản 7 với bảng mail_outbox. Cấu hình gửi email mặc định tắt. Hệ thống giữ tên và email đã có ở phiên bản 5, bổ sung chức danh trống và mặc định tắt nhận mọi thông báo. Khi nâng từ bản cũ hơn, tên được sao chép theo năm và ID, email để trống. Bản nâng cấp giữ các phiên bản tháng cũ. Từ đây, đổi ca, sửa ô và hoàn tác chỉ ghi các ô khác mốc cùng nhật ký. Công bố chính thức lưu một mốc nếu lịch chưa từng tồn tại. Không chạy mã cũ với CSDL đã nâng cấp. Lịch thực hiện đã lưu được chuyển sang chính thức. File lãnh đạo cũ chưa phát hành nằm ở lịch dự kiến để quản lý rà soát. Giữ bản Repair cũ làm nguồn kế hoạch. Các tích hợp gọi API tháng cũ cần chuyển sang nhóm /api/operations cho lịch vận hành.

## Thống kê

Nhân viên và quản lý đều xem được số liệu của tất cả điều độ viên và xuất Excel ba trang tính. Năm và điều độ viên áp dụng cho cả ba bảng. Bộ lọc tháng, nhóm chỉ áp dụng cho hai bảng lịch chính thức. Bộ lọc loại chỉ áp dụng cho chi tiết. Khi xuất, các bộ lọc đang hiển thị được áp dụng theo phạm vi trên.

- **Tổng hợp công** dùng chung phép tính và bảng với Kế hoạch năm. Tháng đã chốt lấy bản Repair, tháng còn lại lấy kế hoạch năm. Việc sửa lịch của lãnh đạo và đổi ca không làm thay đổi bảng này.
- **Tổng hợp CT và ĐT** dùng lịch chính thức đang công bố, gồm cả chỉnh sửa mới nhất. Tháng thu hồi được loại khỏi báo cáo. Nhóm đi ca xét theo từng ngày. Bấm tiêu đề để sắp xếp và bấm tên để xem chi tiết. Tổng CT + ĐT tính theo ngày, loại trừ BKĐ.
- **Chi tiết** gộp các ngày liên tiếp cùng người, loại và nội dung trong phạm vi lọc thành một đợt. Một đợt qua hai tháng có thể được tính ở cả hai khi xem từng tháng riêng lẻ. Sửa ô CT, ĐT yêu cầu nhập nội dung. Báo cáo ưu tiên nội dung sửa trực tiếp, sau đó lấy từ đăng ký trùng người, ngày và loại. Nếu thiếu sẽ hiện “Chưa cập nhật”.

## Thêm giờ

Nhân viên và quản lý xem được giờ, nội dung công việc, trạng thái và thống kê của tất cả điều độ viên. Nhân viên chỉ nhập giờ cho chính mình, kể cả khi đang lọc theo tên đồng nghiệp. Chọn **Thêm giờ → Nhập thêm giờ**, chọn ngày, nhập thời lượng và nội dung rồi lưu. Nhập 1,5 hoặc 1.5 để ghi nhận 90 phút. Hệ thống làm tròn đến phút gần nhất và hiển thị số phút trước khi lưu. Dữ liệu mới được tính ngay. Bản nháp cũ chỉ được cộng khi quản lý bấm **Ghi nhận**.

Chỉ quản lý được nhập hộ và hủy mục nhập trên web. Cả hai nhóm tài khoản đều có thể lọc theo tháng và điều độ viên. Tổng trên danh sách chỉ tính các mục đã ghi nhận trong bộ lọc. Bảng tổng hợp cả năm có tùy chọn chỉ hiện người có giờ ngoài ca. Bấm **Làm mới** để lấy các mục vừa được người khác nhập.

Nhóm đi ca của ngày thực hiện quyết định cách tính. Giờ của nhóm bán phần chỉ xuất hiện ở tab Thêm giờ. Giờ của nhóm toàn phần được chuyển sang dữ liệu kế hoạch như trước, tính bằng phút. Khi dữ liệu kế hoạch thay đổi, kết quả chạy từ dữ liệu cũ có thể cần chạy lại.

## Dữ liệu và quyền

- Web dùng **`data/web/autoshift.sqlite3`**, tách khỏi CSDL đầu vào của lõi.
- Khi DATABASE=None, lần đầu nhập một annual JSON đầy đủ, hợp lệ có sẵn trong `settings.DATA`.
  File nguồn được giữ nguyên. Khi khai báo `settings.DATABASE`, luôn ưu tiên CSDL
  đầu vào thật. Khi không có nguồn nào, dùng **demo 2027**, ghi nhãn rõ trên web.
- Tạo năm thật cần DATABASE đã có nhân sự, định biên, giờ ca, quota và lịch sử biên.
- Tài khoản: quản lý, nhân viên liên kết ID nhân sự, chỉ xem. Quyền ứng dụng tách
  với SHIFT/ADMIN. Mật khẩu băm PBKDF2; cookie phiên HttpOnly, SameSite; API ghi
  yêu cầu CSRF. Không có mật khẩu mặc định.
- Web mặc định chỉ nghe localhost. Ứng dụng chạy **một tiến trình Uvicorn và một solver
  cùng lúc**. Dùng máy chủ nội bộ/HTTPS nếu triển khai cho nhiều máy; bật
  `AUTOSHIFT_COOKIE_SECURE=1` sau khi có HTTPS. Không công khai trực tiếp bản localhost.

Biến môi trường `AUTOSHIFT_WEB_DATABASE` đổi nơi lưu CSDL web. Sao lưu bằng
SQLite backup khi đang chạy, hoặc dừng ứng dụng rồi sao chép CSDL. Không chỉ sao
chép file chính trong lúc WAL còn đang ghi. Xóa năm yêu cầu gõ `XOA <năm>`;
xóa lịch, đăng ký, thay đổi nhân sự chờ và task của năm, giữ cấu hình/nhân sự
  hiện hành. Nhật ký chi tiết của lần giải cũng bị xóa. Lịch sử tháng và file chính thức của năm cũng bị xóa.
  Chỉ dùng khi chắc chắn muốn xóa.

## Sửa ở đâu?

| Muốn sửa | File |
|---|---|
| Màu, kích thước, bố cục | `frontend/src/style.css` |
| Menu, khung ứng dụng | `frontend/src/App.vue` |
| Một màn hình | `frontend/src/views/*View.vue` |
| Ô lịch, chia đôi trước/sau | `frontend/src/components/ScheduleGrid.vue` |
| Tên mã, trạng thái, điều hướng | `frontend/src/state.ts` |
| Hợp đồng API TypeScript | `frontend/src/types.ts` |
| HTTP, kiểm tra quyền | `autoshift_web/api.py`, `autoshift_web/routes/` |
| Lịch dự kiến, lịch chính thức, hộp thoại | `frontend/src/components/operations/` |
| Đăng ký, công bố tạm và thu hồi tạm | `autoshift_web/operations/planning.py` |
| Lịch vận hành, Excel và công bố chính thức | `autoshift_web/operations/schedules.py`, `autoshift_web/excel/reader.py` |
| Đổi ca, phiên bản | `autoshift_web/operations/swaps.py`, `state.py` |
| Nhân sự, lễ, task ngoài giờ | `autoshift_web/catalog.py` |
| SQL, đọc/ghi phiên bản | `autoshift_web/schema.sql`, `store.py` |
| Chạy CP-SAT ở tiến trình riêng | `autoshift_web/jobs.py`, `worker.py` |
| Thông số và danh mục mục tiêu web | `autoshift_web/config.py` |
| Màu, cột của Excel | `autoshift_web/excel/styles.py`, `writer.py` |
| Quy tắc vận hành | `autoshift_web/schedule_checks/` gồm `policy.py` (cấu hình và thứ tự), `requirements.py` (dữ liệu), `checker.py` (web), `excel.py` (công thức) |
| Thuật toán, rule cứng, validator | `autoshift/` như trước |

FastAPI chỉ gọi các dịch vụ Python. `autoshift/` không import web hay frontend.
Các lệnh `python run_annual.py`, `run_repair.py`, `run_year_balance.py`,
`run_replan.py` tiếp tục hoạt động với `settings.py` như trước; không cần Node,
FastAPI hay web đang mở. Thay đổi trên web không tự viết lại `settings.py`.

Các runner CLI vẫn xuất JSON/HTML riêng, chưa tự công bố kết quả vào CSDL web.
Mỗi lần chạy từ web gọi trực tiếp workflow Python chung, kiểm định lại rồi lưu
phương án. Để chuyển một lịch năm hoàn chỉnh, dùng chức năng nhập JSON ở màn hình năm.
Chọn đúng năm và tệp có cả context lẫn schedule. Web kiểm định trước khi lưu.
Tệp tối đa 32 MB. Web từ chối ghi đè năm đã dùng. Với năm demo trùng năm thật,
hãy sao lưu trước, kiểm tra liên kết tài khoản mẫu và chỉ xóa năm mẫu khi chắc chắn.
Tệp xuất lịch năm chứa thông tin nhân sự. Chỉ chia sẻ với người có quyền.
Đây là bản chuyển lịch, chưa bao gồm tài khoản, các phương án chờ, cấu hình và lịch sử.

## Đặt ưu tiên

1. Chọn đúng năm. Trong cấu hình, chọn luồng cần sửa, thêm hoặc bỏ mục tiêu, chuyển lên hoặc xuống rồi lưu. Cấu hình áp dụng cho các lần chạy sau của luồng đó trên mọi năm.
2. Dữ liệu bổ sung được lưu riêng theo năm. Nhập ngày đã công bố cho ANNOUNCED_KEEP, nguyện vọng cho PREFERENCES. Định mức dùng OT theo tháng của REPLAN tính bằng phút. Nhấn **Lưu dữ liệu năm** trước khi chạy.
3. Trở lại lịch và tạo phương án mới. Việc lưu cấu hình không tự chạy lại tác vụ cũ. Kiểm tra bảng điểm từng bước, số ô thay đổi và lịch trước/sau trước khi áp dụng.
4. Trong lịch sử, quản lý có thể tải JSON chi tiết lần giải. Nếu hai người sửa dữ liệu ưu tiên cùng lúc, tải lại khi được báo xung đột rồi kiểm tra trước khi lưu lại.

## Tăng định biên từ đầu tháng

Ví dụ tăng từ 13 lên 16 nhân viên trực và yêu cầu 4 người ở mỗi ca từ ngày 01/07.

1. Trong Nhân sự, thêm ba người có hiệu lực từ 01/07, kiểm tra quyền trực từng ca và vai trò phụ trách. Lưu thành thay đổi chờ.
2. Chọn **Kế hoạch năm → Lập lại kế hoạch năm**, nhập 01/07 và điền **4** tại ô **Số người mỗi ca từ ngày hiệu lực**. Mốc áp dụng là đầu tháng. Nếu để trống, từng ca giữ định biên cũ. Có thể chỉ thay đổi định biên khi nhân sự đã đủ.
3. Sau khi chạy, kiểm tra phương án trước khi áp dụng. Số nhập áp dụng chính xác cho cả ba ca mọi ngày tới hết năm, kể cả ngày lễ. Mọi ngoại lệ số lượng trước đó trong phạm vi này sẽ được thay thế. Số phụ trách tối thiểu vẫn giữ theo từng ca. ADMIN có quyền hỗ trợ vẫn có thể được xếp vào định biên.
4. Sau khi áp dụng, chạy Cân bằng năm từ tháng 7. Repair từng tháng tiếp tục dùng định biên đã lưu. Trỏ vào tiêu đề ngày để xem yêu cầu từng ca. Khi xuất Excel, các ô đếm sử dụng quy tắc của từng ngày.

## Giới hạn nghiệp vụ cần biết

- Lõi hỗ trợ thay đổi vai trò/nhân sự **đầu tháng**; web lưu các thay đổi chờ
  rồi dùng Replan. Ngừng tham gia giữ lịch sử người đó.
- Sau khi áp dụng Replan, Cân bằng năm dùng đúng nhân sự theo ngày hiệu lực,
  kể cả người mới tham gia giữa năm. Người mới chỉ có công chuẩn và phần chia
  công/đêm từ khi tham gia; lịch sử trước tháng bắt đầu cân được giữ nguyên.
  Nếu còn thay đổi nhân sự đang chờ, phải Replan và áp dụng trước khi cân năm.
- Ngày hỗ trợ ADMIN theo lịch hiệu lực và quyền thường/lễ của lõi; chưa có
  cấu hình tùy ý từng thứ trong tuần cho riêng một người.
- Sửa lễ và quy tắc bị từ chối nếu làm lịch đang dùng không hợp lệ. Giờ ca,
  quota chi tiết lấy từ CSDL đầu vào, chưa có trình biên tập trên web.
- Mục tiêu mới trên web phải có trong registry Python. Công thức mới cần
  thêm compiler, scorer và kiểm thử ở lõi trước.
- “Lịch chính thức” là lịch anh em đi ca; chưa thay thế hệ thống chấm công.
- Khi xem lịch cũ khác cơ cấu nhân sự hiện tại, web giữ ô lịch và báo không
  tính lại thống kê theo cơ cấu mới. Không lưu toàn bộ bối cảnh cho từng bản lịch.
- Annual/balance/replan tạo phương án chờ áp dụng. Không ghi đè các tháng
  vận hành đã công bố; chọn phạm vi tương lai phù hợp.

## Phát triển và kiểm thử

```powershell
python -m pip install -r requirements-web-dev.txt
python -m pytest -q
python run_web.py
# Terminal thứ hai, dùng npm.cmd trên Windows:
cd frontend
npm.cmd ci
npm.cmd run dev
```

Mở URL Vite in ra; `/api` được proxy sang 8008. Build kiểm tra TypeScript trước
khi đóng gói. Có thể định dạng frontend bằng `npm.cmd exec prettier -- --write src`.
Sau khi sửa Python, khởi động lại `run_web.py`. Không cần sửa worker để đổi HTML/CSS.

Kiểm tra YEAR BALANCE nối tiếp REPLAN trên một annual JSON hợp lệ, không ghi
vào CSDL web đang dùng:

```powershell
python tests/run_year_balance_scenarios.py --source path/to/annual_seed.json --output data/validation/year_balance
python tests/run_year_balance_web_scenario.py --source path/to/annual_seed.json --replan data/validation/year_balance/replan_add.json --output data/validation/year_balance_web
```

Lệnh đầu giải và đối soát lịch sử/công/đêm/OT qua tám trường hợp; lệnh sau dùng
CSDL thử riêng để kiểm tra áp dụng REPLAN, worker YEAR BALANCE và áp dụng phương
án. Nguồn kiểm tra là lịch năm 2027 chưa có ID 22/23. Trạng thái
`RESIDUAL_REMAINS` vẫn là lịch hợp lệ nhưng còn mục tiêu mềm chưa đạt; không
đồng nghĩa đã cân hết mọi chỉ tiêu.
