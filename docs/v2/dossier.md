# Hồ sơ thuyết minh kỹ thuật

## Bài toán và phạm vi

Một xe ưu tiên có thể gặp đường ra bị chặn dù đèn trước mặt đã xanh. ClearWay AI thử lập lịch xả phía hạ lưu và hoãn dòng rẽ vào hành lang. Câu hỏi đánh giá là xe đến hiện trường sớm bao nhiêu và người đi đường nhánh phải chờ thêm bao lâu. [T105](task-reports/T105.md) đo cả hai trên hành lang SUMO rút gọn.

## Kiến trúc và vòng đời

| Thành phần | Đầu vào và đầu ra | Cách kiểm tra |
| --- | --- | --- |
| Web và FastAPI | Tuyến mẫu, chế độ, mã nhiệm vụ, phiên bản và lệnh có chữ ký | [Hợp đồng V1/V2](contracts.md) và [API](api.md) |
| GIS và dự báo | Đồ thị địa phương, vị trí và độ mới → tuyến, khoảng ETA và dự báo giải phóng | [Dự báo T92](task-reports/T92.md) và [đổi tuyến T93](task-reports/T93.md) |
| Điều phối | ETA, hàng chờ, khả năng thoát → đề xuất pha, thời hạn và lý do | [Bộ tối ưu T94](task-reports/T94.md) |
| Signal Safety Gateway | Kiểm tra ràng buộc trước khi áp dụng trong SUMO. Từ chối hoặc phục hồi khi mất điều kiện | [Giới hạn an toàn](safety.md) |
| WebSocket và SQLite | Phát sự kiện theo thứ tự, lưu trạng thái để xác minh khi tiếp tục | [Phục hồi T98](task-reports/T98.md) |

Tạo nhiệm vụ → xuất phát → đến hiện trường → dừng đón → xác nhận đón người → tới viện. Khi đổi đích phải kiểm tra lại tuyến. Sau mất kết nối, đọc trạng thái hiện tại trước khi xử lý sự kiện tiếp theo. Tên trạng thái, điều kiện chuyển, khóa chống lặp và ví dụ payload nằm trong [schema API](api.md). [Kiến trúc ban đầu](architecture.md) mô tả mốc T83. [ADR 0007](../adr/0007-source-clocks.md) ghi quyết định tách nguồn và đồng hồ.

## GIS và dữ liệu đầu vào

Trên [hành lang 3D T100](task-reports/T100.md), dữ liệu địa lý dùng kinh độ rồi vĩ độ WGS84. Chuyển sang UTM 48N và áp dụng độ lệch mạng SUMO trước khi dựng cảnh. Trong Three.js, X hướng đông, Y hướng lên, Z hướng nam. [Quy ước chiếu và hướng xe](../../simulation/README.md) khác sơ đồ đã nén nhánh trong bản demo.

Hai ETA thông thoáng trên đồ thị T107 là 229,9 và 129,4 giây. Hành lang SUMO có hình học khác nên hai thời gian trên không phải mốc so sánh cho số đo SUMO. Nhà và cảnh quan chỉ minh họa. Lưới camera tổng hợp chưa được hiệu chỉnh tọa độ thực địa.

## Nguồn và thời gian

Mỗi lần đối chiếu cần mã nguồn, chế độ, dấu thời gian và đơn vị. Dùng thời điểm quan sát để kiểm tra độ mới của dữ liệu có quyền, thời gian phương tiện truyền thông cho replay và giây mô phỏng cho SUMO. Phân biệt `null` (thiếu số đo), `UNKNOWN` (chưa phân loại được) và số 0 đo được. [Sổ nguồn](source_audit.md) và [quy trình xin quyền](shadow-pilot.md) tách quyền xem, xử lý và lưu dữ liệu.

## Kết luận để trình bày

Ở [chín nhóm chính](reproduction.md), B3 và B4 cùng đạt 37,96 giây tới hiện trường. B4 làm tăng thời gian chờ ở nhánh. Vì vậy cần báo cáo chi phí cho xe thường cùng với thời gian xe ưu tiên. [Storyboard và ảnh đối chiếu](T107-operator.md) minh họa một seed riêng. [Giới hạn và câu hỏi mở](readiness.md) quy định phạm vi kết luận.
