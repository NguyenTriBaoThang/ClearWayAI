# ClearWay AI 2.0 · Ghi chú nghiệm thu T110

**Chưa đề nghị phát hành.** Mã phiên bản trong công cụ đóng gói là `v0.2.0`. Tên `v0.2.0-rc.1` dành cho việc xem xét sau khi các điều kiện được đáp ứng. Chưa tạo tag hay bản phát hành GitHub.

## Bản chạy được trên máy cá nhân

- Chạy `npm run demo` và mở [trình phát](http://127.0.0.1:4174/). Có thể mở trực tiếp `apps/web/public/demo/index.html` cùng năm tệp đi kèm.
- Để mang sang máy khác, chạy `python -X utf8 scripts/package_release.py --offline-demo` rồi `python -X utf8 scripts/package_release.py --offline-demo --verify-only`. Giải nén toàn bộ `dist/ClearWayAI-v0.2.0-offline.zip` và mở `index.html`. [Hướng dẫn trình diễn](T107-operator.md) có các mốc đối chiếu.
- Muốn thử điều phối, chọn [cấu hình T108](local-deployment.md). Dùng OBSERVE hoặc REPLAY để chỉ đọc, SIMULATION với khóa phiên riêng để thử trong SUMO. Không đưa khóa vào trình phát hay Git.

Gói ZIP mang theo là bản phát lại hai lượt cùng seed 84, clip tổng hợp và LED giả lập. Gói này không kèm API, trọng số, video MP4 hay SUMO. [Manifest](../../release_manifest.json) mô tả gói hồ sơ duyệt và ghi riêng mã băm ZIP trình phát.

## Phạm vi đánh giá

Ứng dụng tương tác hỗ trợ lập tuyến trên đồ thị địa phương, khóa điều phối, vùng hiện trường, xác nhận đón người và thay đổi nơi tiếp nhận. Có thể thử đổi tuyến, điều phối nhiều xe và phục hồi nhiệm vụ. Bộ điều phối kiểm tra khả năng thoát trước khi đề xuất pha. Cảnh báo và V2X chỉ hoạt động trong môi trường thử.

[T105](task-reports/T105.md) có 840 dòng chính sách trên 120 khối, với 372 kết quả SUMO riêng biệt. B3 và B4 cùng đạt trung bình 37,96 giây tới hiện trường ở 9 nhóm chính. B4 làm tăng trung bình P95 chờ nhánh 3,27 giây so với B3. [Tái lập](reproduction.md) nêu cách tính. Không dùng số đo này để dự báo hiệu quả ngoài đường.

## Điều kiện còn mở và trách nhiệm

| Hạng mục | Trạng thái | Phụ trách và bước tiếp theo |
| --- | --- | --- |
| Hiệu năng 3D và đối chiếu ảnh | FAIL | Nhóm web giảm lệnh vẽ và thời gian dựng khung, chụp lại cùng kích thước và kiểm tra theo ngân sách T20. Người phụ trách giao diện duyệt ảnh. |
| Phụ thuộc web | FAIL | Người bảo trì web xử lý các cảnh báo mức cao của [T106](task-reports/T106.md), kiểm tra tương thích, build lại, kiểm toán và chạy E2E. |
| Nghiệm thu trình phát | BLOCKED_EXTERNAL | Người duyệt độc lập xác nhận [phiếu T107](T107-operator.md) trên máy đích. |
| Camera TP.HCM và ảnh huấn luyện | BLOCKED_EXTERNAL | Đầu mối dữ liệu xin quyền theo mục đích. Nhóm AI kiểm tra nhãn, rò rỉ tập và hiệu năng trên tập kiểm thử riêng. |
| Phần cứng | BLOCKED_EXTERNAL | Nhóm phần cứng kiểm tra sa bàn LED cách ly, ánh xạ pha và tình huống mất tín hiệu. |
| Thí điểm thực địa | BLOCKED_EXTERNAL | Đơn vị vận hành phê duyệt [quan sát thụ động](shadow-pilot.md), xác minh thời gian và chất lượng nguồn. |
| Cài đặt Linux | BLOCKED_RESOURCE | Nhóm vận hành thử cài mới, sao lưu và phục hồi trên máy Linux trước khi tuyên bố hỗ trợ đã kiểm chứng. |

Xem [quyền dữ liệu, giấy phép và giới hạn](readiness.md) cùng [danh sách các phụ thuộc bên ngoài](task-reports/T110/review.json). Các vai trò là đề xuất phân công trong dự án. Chưa có xác nhận của người nghiệm thu.

Nếu cần quay lại phiên cũ, dừng phiên chạy, giữ nhật ký đã loại thông tin nhạy cảm và dùng gói đã duyệt gần nhất. Với API, khôi phục bản sao SQLite đúng cấu hình và kiểm tra `/ready` trước khi tiếp tục.
