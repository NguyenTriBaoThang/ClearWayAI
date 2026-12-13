# T88 · Báo cáo nguồn camera TP.HCM

**Ngày 13/12/2026 · BLOCKED_EXTERNAL cho quan sát thực địa.** Hành lang được chọn là [Điện Biên Phủ T79](task-reports/T79.md). Chưa có bằng chứng hai ứng viên trong [registry](../../data/cameras/registry.json) quan sát được hành lang này. Cả hai thiếu giấy cấp quyền thu ảnh tự động. Máy kiểm tra tắt kết nối camera ngoài và không có tệp cấp quyền được cấu hình. Không gửi yêu cầu đến camera TP.HCM.

| Mã nguồn | Mức kiểm chứng | Kết quả tại lần lấy mẫu |
| --- | --- | --- |
| CAM_ITS_HCMC_0104 | Nguyễn Thị Minh Khai – Pasteur, tham chiếu danh mục | BLOCKED_EXTERNAL, chưa lấy ảnh |
| CAM_ITS_HCMC_0522 | Nguyễn Tri Phương – An Dương Vương, tham chiếu danh mục | BLOCKED_EXTERNAL, chưa lấy ảnh |
| clearway-road-replay | Clip tổng hợp do dự án sở hữu, 64 × 32, 6 FPS | DEMO_FIXTURE, OK, thời điểm chụp ngoài thực địa không có, freshness UNKNOWN |

Hai tham chiếu trên dùng chung một nguồn dự phòng. Chỉ có **một** nguồn được phát thử. Bản ghi độc lập với đồng hồ SUMO và không đo mật độ giao thông thực tế tại hai địa điểm. [Mẫu JSON đã lọc](task-reports/T88-sample.json) ghi lần đọc lúc 11:34:12 UTC, tức 18:34:12 giờ TP.HCM. Khung 0 ở mốc 0 giây của clip. Các lần chạy khác có thể ở khung khác.

## Xem và kiểm tra

1. Chạy `npm run dev:all` theo [hướng dẫn cục bộ](operations.md). Mở Dispatch → OBSERVE hoặc Dashboard → Camera sources & frame preview. Mặc định chọn replay.
2. Xem **Source health**. Chọn từng hàng để xem thông tin nguồn. Khi chưa được cấp quyền, bảng ghi BLOCKED và chi tiết ghi BLOCKED_EXTERNAL. Bấm **Open offline replay** để mở nguồn dự phòng có mã và nhãn riêng.
3. **Check status** chỉ đọc metadata từ API. **Refresh observation** yêu cầu mẫu mới nếu đã qua thời gian chờ. Trạng thái là ảnh chụp tại mốc Reported. Cần kiểm tra lại để cập nhật tuổi mẫu. Đối chiếu với [Dispatch trên máy tính](task-reports/T88-dispatch.png) và [Dashboard trên màn hình hẹp](task-reports/T88-dashboard.png).
4. Chạy `python -m scripts.camera_source_report` tại thư mục gốc để tái lập phép thử ngoại tuyến. Công cụ tạo catalog riêng không có cấp quyền từ môi trường, đọc đúng replay theo fallback_id và chỉ xuất các trường metadata đã chọn.

## Diễn giải dữ liệu

- reported_at là giờ máy chủ lập báo cáo. checked_at là lần đọc nguồn gần nhất hoặc phản hồi lỗi. Nguồn chưa từng được đọc có checked_at bằng null. Không dùng giờ báo cáo làm bằng chứng đã lấy ảnh.
- captured_at lấy từ dấu thời gian nguồn có múi giờ. Thời gian không hợp lệ, ở tương lai hoặc thiếu được giữ là null. ingested_at là giờ máy chủ nhận khung đã giải mã. media_time_s thuộc đồng hồ phát lại. replay_frame là chỉ số trong clip lặp.
- last_successful_frame lưu metadata của khung mới nhất được giải mã với trạng thái OK. Mẫu có thể thiếu thời gian chụp. OK không xác nhận độ mới, độ phủ ROI hay độ chính xác nhận diện. Lỗi, ảnh trùng và ảnh đã cũ khi nhận không ghi đè lần thành công trước. Khởi động lại API sẽ mất lịch sử trong RAM.
- TIMEOUT và OFFLINE có tối đa một lần thử lại ngay nếu khoảng chờ cho phép. RATE_LIMITED tôn trọng Retry-After. retry_after_s là thời gian còn lại làm tròn lên khi lập báo cáo. FORBIDDEN dừng đọc sau HTTP 401 hoặc 403 đến khi khởi động lại. Kiểm tra quyền trước khi khởi động lại.
- STALE đánh dấu ảnh quá tuổi hoặc ảnh trùng kéo dài. API không trả preview đã cũ. Không lấy số liệu thiếu làm 0. GRANT_EXPIRED và CREDENTIAL_UNAVAILABLE chặn đọc và vô hiệu hóa preview. REMOTE_CONFIG_INVALID giữ catalog ngoại tuyến khi hồ sơ cấu hình không hợp lệ.

## Điều kiện thử nguồn được cấp quyền

Cần chủ nguồn xác nhận vị trí, hướng, thời gian hiệu lực, chu kỳ lấy mẫu, định dạng và phạm vi xem trước theo [kiểm kê quyền](source_audit.md) và [quy trình chỉ đọc](field-pilot.md). Dùng ID được duyệt riêng trong danh mục cấp quyền, cấu hình máy chủ HTTPS và IP công khai đã xét. Tách bí mật API khỏi tệp cấp quyền. [Cấu hình API](../../apps/api/README.md) mô tả các trường và giới hạn.

Chỉ mở 1–3 nguồn có bằng chứng phù hợp sau phê duyệt. Dùng cùng API health và observation, ghi riêng mã nguồn, thời gian chụp, tuổi mẫu và lỗi. Nếu quyền không còn hiệu lực hoặc nguồn không sẵn sàng, dừng phiên theo quy trình, giữ trạng thái lỗi và chuyển sang nguồn phát lại có nhãn. Chưa kiểm chứng khả năng tương thích với một API đối tác cụ thể.
