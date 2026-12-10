# T65 — Quyền sử dụng nguồn camera giao thông TP.HCM

Ngày rà soát **10/12/2026**. Số camera thực địa có bằng chứng cho phép ClearWayAI thu thập ảnh tự động là **0**. Hai vị trí trong manifest của dự án được giữ làm ứng viên để đối chiếu. Cả hai có trạng thái `BLOCKED_EXTERNAL` và cùng tham chiếu một video kiểm thử cục bộ. [Registry](../../data/cameras/registry.json)

## Cơ chế cung cấp và phạm vi sử dụng

Trang chủ có mục xem camera trên bản đồ. Mục 5 của hướng dẫn mô tả cách chọn camera, theo dõi ảnh và xem thời gian cập nhật ảnh. Đây là bằng chứng về cách người dùng xem ảnh cập nhật định kỳ trên giao diện. Tài liệu đã xem chưa xác nhận giao thức truyền ảnh, dịch vụ HLS/video cho ứng dụng ngoài, API cho nhà phát triển hoặc chu kỳ polling được cấp cho dự án. [Trang chủ](https://giaothong.hochiminhcity.gov.vn/) · [Hướng dẫn sử dụng](https://giaothong.hochiminhcity.gov.vn/Userguide/)

Mục 4 của điều khoản giới hạn việc xem, tải và in vào mục đích cá nhân với các điều kiện kèm theo. Việc sao chép, chỉnh sửa hoặc tái sử dụng ngoài phạm vi được nêu cần có đồng ý trước bằng văn bản. Kho mã chưa có văn bản bao phủ việc lấy ảnh định kỳ và xử lý bằng thị giác máy tính. Danh mục của bên thứ ba chỉ có giá trị tham khảo metadata. [Điều khoản của Cổng TTGT](https://giaothong.hochiminhcity.gov.vn/TermOfUse/)

## Danh mục và nguồn thay thế

| ID trong registry | Nguồn đối chiếu | Quyết định |
|---|---|---|
| `CAM_ITS_HCMC_0104` | [Manifest Nguyễn Thị Minh Khai – Pasteur](../../data/manifests/manifest_hcmc_d1_peak.json) | ID và tọa độ lấy từ manifest. Danh tính camera trên cổng, hướng nhìn và tình trạng hoạt động chưa được xác minh. |
| `CAM_ITS_HCMC_0522` | [Manifest Nguyễn Tri Phương – An Dương Vương](../../data/manifests/manifest_hcmc_d5_rain.json) | Cùng giới hạn nguồn gốc. Nhãn ẩn danh trong manifest chưa chứng minh quyền truy cập hoặc tái sử dụng ảnh. |
| `clearway-road-replay` | [Trình tạo video](../../data/cameras/generate_fixture.py) · [Video Y4M](../../data/cameras/traffic_replay.y4m) · [Giấy phép MIT](../../LICENSE) | `DEMO_FIXTURE` nguyên bản của dự án, gồm 12 khung hình tổng hợp, 64 × 32 pixel, 6 FPS. Dùng để thử phần mềm offline. |

Ở hai bản ghi ứng viên, `source_url` là trang giới thiệu nguồn. `allowed_poll_interval` tính bằng giây khi có thỏa thuận, hiện là `null`. `observed_at`, hướng nhìn và độ mới của khung hình chưa xác định. ID của replay được xuất riêng để bên sử dụng giữ đúng nguồn khi chuyển sang fixture.

## Bằng chứng và điều kiện mở nguồn

Nội dung điều khoản và hướng dẫn được đọc qua bản công khai do công cụ duyệt web trả về. Trong phép kiểm tra độc lập từ workspace, mỗi trang tài liệu nhận đúng một yêu cầu HTTP `HEAD`. Cả hai hết thời gian chờ đọc sau ngưỡng 5 giây, nên HTTP status và content type của phép đo đó là `null`. Số yêu cầu tới ảnh, video và playlist camera là **0**. Bằng chứng chỉ lưu thời điểm UTC, địa chỉ trang tài liệu, loại lỗi và kết quả chọn nguồn. [Bằng chứng đã lược thông tin nhạy cảm](task-reports/T65-evidence.json)

Để đánh giá lại nguồn live, cần có văn bản xác định camera và endpoint được phép, phương thức và tần suất truy cập, phạm vi xử lý, quyền lưu giữ hoặc chia sẻ kết quả và cách ghi công. Khi đó mới thực hiện phép thử giới hạn trong phạm vi đã duyệt, ghi thời điểm quan sát, HTTP status, MIME và độ mới nếu có timestamp khung hình đáng tin cậy.
