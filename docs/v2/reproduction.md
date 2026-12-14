# Dữ liệu, huấn luyện và tái lập

## Thẻ dữ liệu T105 · ISOLATED_SUMO

[Manifest](task-reports/T105/manifest.json) ghi phiên bản SUMO 1.29.0, các seed và cấu hình. [Nhật ký](task-reports/T105/attempts.jsonl) là nguồn cho [kiểm toán](task-reports/T105/audit.json) và [bảng tổng hợp](task-reports/T105/summary.csv). Thời gian hành trình dùng giây mô phỏng. Giữ riêng thời điểm tạo báo cáo và thời gian tính toán trên máy.

Có 840 dòng đánh giá theo chính sách, gồm 12 tình huống × 10 seed × 7 chính sách. Trong 120 khối ghép cặp chỉ có 372 lượt mô phỏng riêng vì một số lịch trùng nhau. Phân tích chính CORE dùng 9 tình huống, mỗi chính sách có 90 dòng. Báo riêng hai mức tuân thủ chuyển hướng và nhóm đổi tuyến. Không gộp các dòng dùng chung lịch thành quan sát độc lập.

| Chính sách | Đến hiện trường trung bình (s) | Trung bình P95 chờ nhánh từng lượt (s) |
| --- | ---: | ---: |
| B0 | 81,40 | 27,86 |
| B1 | 75,04 | 27,86 |
| B2 | 68,99 | 27,86 |
| B3 | 37,96 | 27,86 |
| B4 | 37,96 | 31,12 |
| B5 | 73,70 | 30,46 |
| B6 | 74,59 | 27,86 |

Theo [so sánh ghép cặp](task-reports/T105/paired.csv), B4 tăng 3,27 giây chờ nhánh so với B3. Tính chênh lệch trước khi làm tròn, lấy trung bình theo seed rồi tính khoảng tin cậy 95%. Đọc cả số cặp và số liệu thiếu. [T105](task-reports/T105.md) mô tả chính sách, tiêu chí loại và giới hạn. Đây là kết quả mô phỏng.

## Dựng lại bảng trên Windows

Dùng môi trường phát triển trong [hướng dẫn](operations.md), mở PowerShell ở gốc dự án. Chọn thư mục đích mới mỗi lần. Lệnh sau chỉ phân tích nhật ký đã lưu.

```powershell
New-Item -ItemType Directory -Force .clearway/t109 | Out-Null
Copy-Item -LiteralPath docs/v2/task-reports/T105 -Destination .clearway/t109/benchmark -Recurse
python -m simulation.experiments.final_benchmark --report-only --output .clearway/t109/benchmark
Get-FileHash docs/v2/task-reports/T105/summary.csv,.clearway/t109/benchmark/summary.csv
```

Hai mã SHA-256 phải trùng khi dùng cùng nhật ký và môi trường. Để đo mới, dùng quy trình chạy đầy đủ trong [T105](task-reports/T105.md) với thư mục khác, giữ phiên bản, [seed SUMO](https://sumo.dlr.de/docs/Simulation/Randomness.html), tuyến, nhu cầu và thời lượng. Kiểm tra khối thiếu, lỗi và mã đầu vào trước khi so sánh. Thời gian tính toán phụ thuộc máy.

## Thẻ mô hình PPO T104

Mục tiêu là chọn hành động trong tập nhánh SUMO đã kiểm tra. Huấn luyện CPU trên dữ liệu lưu sẵn với seed 104, 204, 304 và 24 lần cập nhật. Giữ các ca kiểm thử riêng. [T104](task-reports/T104.md) ghi điểm bằng T94 trên 8/8 ca kiểm thử. Giữ bộ điều phối hiện có. Không dùng kết quả này để suy ra khả năng khái quát ngoài mạng thử.

```powershell
python -m ai.rl.train_sumo --output .clearway/t109/ppo
```

## Thẻ dữ liệu và mô hình camera

[Thẻ tập ảnh](../../data/pilots/yolo_v2/DATASET_CARD.md) mô tả bốn lớp và cách tách tập. Chưa có ảnh đủ quyền cho tập huấn luyện. Xem [thẻ YOLO11s](../../models/T89-model-card.md) và [đánh giá camera](validation.md). Dùng môi trường phát triển, trọng số cục bộ đã đăng ký và thư mục riêng ngoài Git.

```powershell
python -m ai.detection.traffic_yolo audit --output .clearway/t109/audit.json
python -m ai.detection.traffic_yolo train --help
python -m scripts.local_stack model
python -m ai.detection.traffic_yolo export --device cpu --run "$env:TEMP/clearway-t109-yolo" --output .clearway/t109/export.json
```

Kiểm tra quyền, nhãn, phân tách theo nguồn và rò rỉ dữ liệu trước khi huấn luyện theo [quy trình T89](task-reports/T89.md). Lệnh export trên dùng trọng số pretrained. Chỉ chọn `--best` khi có checkpoint của lượt huấn luyện đã duyệt. Lưu SHA-256, phiên bản và kết quả đối chiếu trước khi thay đổi đăng ký.
