# Pilot giao thông TP.HCM · bản 1

Ngày chốt danh mục là 11/12/2026. Bản này có **0 ảnh thực địa** và **3 khung replay đã đối chiếu nhãn**. Mục đích hiện tại là kiểm tra từ khâu nhận dữ liệu, gán nhãn đến đánh giá baseline T68–T69. [Manifest](manifest.json) · [SHA-256](manifest.sha256)

| Nguồn | Phiên / ảnh đã kiểm | Quyền và cách sử dụng |
|---|---:|---|
| Nguyễn Thị Minh Khai – Pasteur (`CAM_ITS_HCMC_0104`) | 0 / 0 | `BLOCKED_EXTERNAL`. Hồ sơ hiện có chỉ xác định nguồn ứng viên. |
| Nguyễn Tri Phương – An Dương Vương (`CAM_ITS_HCMC_0522`) | 0 / 0 | `BLOCKED_EXTERNAL`. Tên manifest có chữ “rain” chưa cung cấp mẫu mưa được phép dùng. |
| `clearway-road-replay` | 1 / 3 | `DEMO_FIXTURE`, MIT. Một clip tổng hợp 64 × 32, 6 FPS; ROI v1 là làn trên. Khung 6, 8, 10 thuộc tập test. |

**Giấy phép.** Clip replay và phần chú giải do dự án tạo được dùng theo MIT, với thông báo bản quyền trong tệp giấy phép của dự án. Hai ứng viên thực địa chưa cấp quyền sao chép, lưu trữ, huấn luyện hay phân phối cho pilot. Phiên thực địa tương lai dùng đúng giấy phép và thời hạn ghi trong văn bản của chủ nguồn. [Giấy phép MIT](../../../LICENSE) · [Sổ nguồn và quyền T65](../../../docs/v2/source_audit.md)

## Kế hoạch thu mẫu khi có quyền

1. Xác định camera, hướng đường, phiên bản ROI và đầu mối quản lý. Xin phạm vi bằng văn bản cho phương thức lấy dữ liệu, tần suất, thời gian lưu, người được truy cập, gán nhãn và đánh giá. Ghi riêng quyền huấn luyện hoặc chia sẻ. Bắt đầu bằng bản xuất đã ẩn danh từ chủ nguồn nếu có.
2. Mục tiêu có điều kiện là **300–1.000 ảnh đã kiểm nhãn**. Ví dụ, 3 camera × 2 ngày × 2 phiên/ngày × 25 ảnh cho 300 ảnh. Với chỉ hai ứng viên hiện tại, cần thêm nguồn được phép để có ba tập độc lập theo camera. Ghi số thu được thực tế dù thấp hơn mục tiêu.
3. Chọn trước phiên cao điểm, thấp điểm và buổi tối. Ghi mưa và mức nhìn thấy từ bằng chứng của phiên. Với ảnh đơn, lấy mẫu cách đều theo tần suất được phép, bỏ bản trùng và ghi khoảng mất dữ liệu. Với hàng chờ và clearance, lấy đoạn liên tục bao trọn sự kiện. Ghi camera, mã phiên, ngày địa phương TP.HCM, thời điểm bắt đầu có múi giờ, đồng hồ tương đối và ROI.
4. Làm mờ mặt, biển số và vùng nhận dạng trước lần lưu đầu tiên của pilot. Kiểm tra từng ảnh xuất và toàn bộ đoạn video được giữ, kể cả đầu/cuối đoạn. Xuất PNG RGB sạch metadata cho mẫu gán nhãn. Dùng thư mục riêng ngoài Git, giới hạn truy cập và xóa theo thời hạn trong giấy phép. Loại mẫu nếu làm mờ khiến người gán nhãn không còn thấy vùng cần đo.
5. Chốt camera vào train, validation hoặc test **trước** khi chọn khung hình. Giữ tất cả phiên, các ngày và mọi ảnh trích từ cùng camera trong một tập. So SHA-256 clip cha và pixel ảnh, đồng thời rà các crop, bản mã hóa lại và ảnh gần trùng. Nếu thiếu camera độc lập, để tập tương ứng trống. Bản 1 có train 0, validation 0 và test 3.
6. Giữ checkpoint COCO-pretrained YOLO11s làm baseline. Chỉ xem xét fine-tune khi có quyền huấn luyện, nhãn box theo lớp đã kiểm, đủ mẫu đại diện và tập validation/test độc lập. Chỉ dùng train/validation cho chọn tham số. Bản hiện tại có nhãn tổng hợp theo ROI và không có tập huấn luyện.

## Tái lập bản phát hành

Từ thư mục gốc chạy hai lệnh sau. Lệnh đầu kiểm tra dữ liệu ngoại tuyến. Lệnh thứ hai dùng môi trường Python có Ultralytics và checkpoint đã xác thực để đánh giá các phiên test. Kết quả JSON liệt kê mọi nguồn, số phiên, số mẫu, độ phủ và sai số. [Thiết lập mô hình](../../../ai/README.md)

```powershell
python -m data.scripts.validate_hcmc_pilot
./.venv/Scripts/python -m data.scripts.validate_hcmc_pilot --evaluate
```

Manifest và tệp ROI được băm SHA-256 trên văn bản UTF-8 với xuống dòng LF. Clip dùng digest của byte gốc. Mỗi ảnh dùng digest của pixel RGB 8-bit theo thứ tự hàng ở kích thước ROI đã kiểm. Tệp `manifest.sha256` lưu digest của manifest; đối chiếu digest phát hành trong báo cáo trước khi dùng. [Báo cáo T70](../../../docs/v2/task-reports/T70.md)

Với một bản phát hành riêng đã được cấp quyền, dùng `--manifest <manifest.json> --grants <grants.json>`. Đặt tệp digest cạnh manifest và các PNG đã làm mờ trong thư mục `media/` cạnh nó. Với video, `parent_file` chỉ tên clip đã làm mờ và `parent_sha256` là digest của clip. Mỗi mẫu thực địa có `image_file`. Sổ quyền là một mảng các bản ghi gồm `camera_id`, `session_id`, `reference`, `license` và `uses` (`store_redacted`, `annotate`, `evaluate`, thêm `train` cho tập huấn luyện). Người quản lý đối chiếu văn bản gốc, hạn lưu trữ, danh tính camera và giấy phép trước khi lập sổ. QA kiểm tra bản ghi và digest; việc xác nhận che mờ, quyền thực tế và liên kết khung với clip gốc cần người duyệt.

## Khoảng cách giữa replay và thực địa

Replay dùng hình chữ nhật đơn sắc, một hướng, một phiên và không có ngày quay thực. Nhãn `FREE` ở cả ba khung, mỗi khung có một xe và 32/888 pixel đường bị chiếm. Hai hình chữ nhật trong hai làn không cho biết loại xe. Các mức tải khác, xe máy chen lấn, ánh đèn ban đêm, mặt đường ướt và che khuất chưa được đại diện. Mật độ vật lý, hàng chờ và clearance thiếu bằng chứng đo. Không thể dùng kết quả replay để ước lượng độ chính xác trên hai camera TP.HCM. [Nhãn giữ lại từ T69](../../cameras/congestion_holdout.json)
