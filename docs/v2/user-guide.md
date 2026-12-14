# Sử dụng và xử lý sự cố

## Chọn chế độ

Bắt đầu bằng [bản ghi ngoại tuyến](T107-operator.md) để so sánh hai phương án. Với ứng dụng tương tác, theo [quy trình khởi động T108](local-deployment.md) rồi mở [Điều phối](http://127.0.0.1:3000/dispatch). Giao diện mặc định tiếng Việt. Nút EN đổi sang tiếng Anh và VI đưa về tiếng Việt.

| Chế độ | Nên kiểm tra | Giới hạn |
| --- | --- | --- |
| OBSERVE | Nguồn, quyền, thời điểm đo và độ mới | Chỉ đọc. Nguồn bị chặn có thể chỉ có liên kết. |
| REPLAY | Mã bản ghi, khung hình và thời gian trong clip | Dừng hoặc tua được. Không suy ra hiện trạng. |
| SIMULATION | Kịch bản, seed, thời gian SUMO và quyết định | Dùng khóa phiên cục bộ và dữ liệu mẫu. Không có đường điều khiển hạ tầng công cộng. |

## Thử một nhiệm vụ hai chặng

1. Chọn Mô phỏng, nhập khóa của phiên theo T108 và tạo nhiệm vụ mặc định. Ghi lại mã `disp-…`. Giữ khóa ngoài ảnh và nhật ký chia sẻ.
2. Bắt đầu chặng một. Kiểm tra tuyến, ETA và lý do từng đề xuất. Nếu không còn đường thoát, đọc cảnh báo và giữ kế hoạch an toàn.
3. Mô phỏng đến hiện trường. Thử cho bệnh viện ngừng tiếp nhận, chọn lại điểm đến và xác nhận. Làm mới vị trí dừng nếu GPS đã cũ.
4. Xác nhận đón người để bắt đầu chặng hai. Đọc riêng thời gian mỗi chặng và thời gian dừng. Đối chiếu [kịch bản T96](task-reports/T96.md).
5. Sau khi khởi động lại cùng cơ sở dữ liệu, dùng mã nhiệm vụ để tiếp tục và xác nhận lại vị trí hoặc điểm dừng. Xem [phục hồi T98](task-reports/T98.md).

## Câu hỏi thường gặp

### Vì sao bảng camera trống?

Mở [Camera](http://127.0.0.1:3000/cameras) và chọn clip tổng hợp. Kiểm tra trạng thái cấp quyền trước khi xem nguồn khác. `BLOCKED_EXTERNAL` nghĩa là chưa đáp ứng điều kiện truy cập. Không lấy luồng từ trang công khai. [Đối chiếu quyền T88](camera-source-report.md).

### Vì sao có nhãn FREE nhưng máy báo UNKNOWN?

Nhãn tay và kết quả tự động có nguồn riêng. YOLO11s không phát hiện xe trên clip T107. Thiếu phát hiện không đủ để kết luận đường trống. Bật lớp Quan sát trong [bản sao số](http://127.0.0.1:3000/digital-twin) và chọn lưới thử để xem [quỹ đạo mẫu](task-reports/T101.md).

### Vì sao lệnh bị từ chối?

Kiểm tra chế độ, khóa phiên và phiên bản tuyến. Tải lại trạng thái trước khi gửi quyết định mới. Nếu API không sẵn sàng, kiểm tra tiến trình, cấu hình và [chẩn đoán cục bộ](local-deployment.md). Không gửi lại lệnh cũ để vượt chốt an toàn.

### Vì sao video không chạy?

Nếu tệp MP4 chỉ chứa văn bản Git LFS, dùng sáu tệp demo đi cùng phiên bản hoặc ZIP ngoại tuyến. Giữ tab ở phía trước. Sau khi tua, bấm Phát để tiếp tục. Đồng hồ clip camera chạy độc lập với SUMO.
