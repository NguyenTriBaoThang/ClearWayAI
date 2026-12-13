# T89 · YOLO11s cho giao thông hỗn hợp

Ngày 13/12/2026, hệ thống tiếp tục dùng `yolo11s-coco` trong [registry](weights_manifest.json). CLI kiểm tra kích thước và SHA-256 của `models/yolo11s.pt` trước khi nạp. Các số liệu YOLOv8s bảy lớp cũ chưa được xác minh. Chưa có trọng số fine-tune T89 hay dữ liệu xe ưu tiên đủ điều kiện. Phạm vi sử dụng hiện tại là kiểm tra ngoại tuyến.

## Kết quả kiểm chứng

- [Dữ liệu](../data/pilots/yolo_v2/DATASET_CARD.md) chưa có ảnh test độc lập. Cả `held_out.pretrained` và `held_out.fine_tuned` đều là null. Chưa thể ước lượng độ chính xác tại TP.HCM hoặc tỷ lệ bỏ sót xe máy bị che.
- [Log CPU](../docs/v2/task-reports/T89-baseline.json) dùng PyTorch 2.15.0+cpu và Ultralytics 8.4.233. Ảnh `assets/bus.jpg` có sẵn trong gói, từng dùng tại [T68](../docs/v2/task-reports/T68.md). Một hộp xe buýt được đối chiếu thủ công. Mô hình khớp hộp đó. Sau một lần chạy làm nóng, 5 lần suy luận cùng ảnh mất 2,131 giây, tương đương 2,35 FPS. Thời gian tính từ ảnh trong RAM đến danh sách dự đoán, chưa gồm đọc camera và giải mã.
- [Bản xuất TorchScript](../docs/v2/task-reports/T89-export.json) giữ nguyên đầu ra COCO. Khi dùng trực tiếp cần xử lý ảnh, lọc lớp và áp dụng NMS. Tệp nhị phân chỉ nằm trong thư mục chạy cục bộ.

## Chạy ngoại tuyến

Từ thư mục gốc với môi trường Python có Ultralytics, PyTorch và checkpoint đã xác minh, chạy các lệnh PowerShell sau. Mỗi lần xuất cần thư mục đích mới.

```powershell
$python = ".venv/Scripts/python.exe"
& $python -m ai.detection.traffic_yolo audit
& $python -m ai.detection.traffic_yolo eval --reference --device cpu
& $python -m ai.detection.traffic_yolo export --device cpu --run "$env:TEMP/clearway-export-$(New-Guid)"
```

Khi có dữ liệu được duyệt, đặt `CLEARWAY_DATASET` trỏ đến thư mục riêng và `CLEARWAY_RUN` đến đường dẫn mới ngoài Git. Với nguồn thực địa, thêm `$data += @("--grants", $env:CLEARWAY_GRANTS)` sau khi đặt đường dẫn sổ quyền. Giữ các tệp riêng cùng bản dữ liệu đã chốt.

```powershell
$data = @("--manifest", "$env:CLEARWAY_DATASET/manifest.json")
$run = $env:CLEARWAY_RUN
& $python -m ai.detection.traffic_yolo audit @data
& $python -m ai.detection.traffic_yolo train @data --run $run --device cpu --epochs 50 --batch 8
& $python -m ai.detection.traffic_yolo eval @data --run $run --output "$run/comparison.json"
& $python -m ai.detection.traffic_yolo export @data --run $run --best
```

Dùng `--device 0` cho GPU CUDA đầu tiên khi môi trường hỗ trợ. Seed 89, ảnh 640, workers 0, deterministic bật, AMP tắt. Bộ huấn luyện chỉ nhận train và val. Mỗi epoch lưu checkpoint trong `detector/weights`. Khi bị ngắt, thêm `--resume` vào đúng lệnh train để nạp `last.pt`. CLI kiểm tra `plan.json` với manifest, nguồn pretrained, tham số và các tệp đã chuẩn bị. Chỉ dùng thư mục tin cậy. Khi hoàn tất, `completed.json` gắn SHA-256 của `best.pt` với bản dữ liệu. Lệnh eval có `--run` so sánh hai mô hình trên cùng test, export có `--best` xuất ứng viên tương ứng.

## Cách đọc kết quả

[Hàm chấm điểm](../ai/detection/traffic_metrics.py) ghép hộp một lần theo độ tin cậy giảm dần. Ngưỡng nhận dự đoán 0,001, NMS IoU 0,45. Precision, recall, TP, FP, FN và lỗi xe máy bị che dùng confidence ≥ 0,25 và IoU ≥ 0,50 cùng lớp. Ma trận nhầm lẫn ghép theo vị trí trước khi đối chiếu lớp, hàng là nhãn thật, cột là dự đoán và background biểu thị hộp không khớp.

AP tích phân đường bao precision–recall tại IoU 0,50 và trung bình qua 10 mức 0,50 đến 0,95. mAP chỉ lấy các lớp có nhãn thật. Đây là phép tính của dự án, có thể khác COCOeval. Mẫu số rỗng cho kết quả null. Đọc số lượng nhãn cùng từng chỉ số, đặc biệt với xe máy bị che.
