# T90 · Phân loại ùn tắc theo vùng đường

Ngày 13/12/2026, hệ thống tiếp tục dùng [ngưỡng T69](../ai/state/camera_congestion.py) của từng ROI đã duyệt. Mô hình học máy chỉ chạy trong bộ so sánh ngoại tuyến. Chưa có bằng chứng để triển khai mô hình học máy hay hiệu chỉnh ngưỡng cho TP.HCM.

## Dữ liệu có nhãn đã duyệt

[Manifest T70](../data/pilots/hcmc_v2/manifest.json) ghi nhận một camera, ROI v1, phiên `t65-two-lane-original`, chế độ DEMO_FIXTURE. Train và val trống. Test gồm khung 6, 8 và 10, tương ứng 1,000, 1,333 và 1,667 giây theo đồng hồ clip. Cả ba nhãn FREE có 1 xe và diện tích xe 32/888 pixel. YOLO11s pretrained của [T89](T89-model-card.md) phát hiện 0 xe trên từng ảnh. MAE là **1 xe/ảnh**, sai số tuyệt đối trung bình của tỷ lệ chiếm chỗ là **3,60 điểm phần trăm**. Độ phủ phép đếm 3/3, độ phủ phân loại 0/3. Không có nhãn CRITICAL để tính recall.

| Thật ↓ / dự đoán → | FREE | MODERATE | HEAVY | CRITICAL | UNKNOWN |
|---|---:|---:|---:|---:|---:|
| FREE | 0 | 0 | 0 | 0 | 3 |
| MODERATE | 0 | 0 | 0 | 0 | 0 |
| HEAVY | 0 | 0 | 0 | 0 | 0 |
| CRITICAL | 0 | 0 | 0 | 0 | 0 |

[Quy tắc gán nhãn T70](../data/pilots/hcmc_v2/ANNOTATION_GUIDE.md) yêu cầu người gán nhãn đọc cảnh trước khi xem dự đoán. FREE có khoảng trống lớn phía trước, MODERATE có cụm xe nhưng còn khoảng rộng, HEAVY có dòng dày và ít chỗ trống, CRITICAL có hàng xe gần phủ hết vùng hoặc kéo tới ranh giới. Dùng UNKNOWN nếu không phân biệt được. Duyệt chéo khung test. Không suy diễn nhãn thực địa từ số xe.

## Đo lường và độ bất định

Đếm xe có điểm tiếp đất trong mặt nạ đường sau khi trừ vùng tĩnh. Proxy chiếm chỗ là diện tích hợp các hộp cắt theo mặt nạ chia cho diện tích mặt nạ. Mật độ xe/100 m² cần phép chiếu đã kiểm định. Tốc độ, chiều dài hàng và lưu lượng chỉ có trên video đã hiệu chuẩn, khớp phiên bản ROI và theo dõi liên tục. Lưu lượng yêu cầu cửa sổ đủ 10 giây.

[ROI replay](../data/calibration/v2/clearway-road-replay.json) dùng các ngưỡng 10,8%, 25,2%, 43,2%, độ trễ 1,5 điểm phần trăm và chu kỳ bán rã 2 giây. Chỉ phân loại khi mô hình khớp và độ tin cậy phát hiện trung bình đạt 0,5. Khoảng cách từ tỷ lệ đã làm mượt tới biên chuyển trạng thái gần nhất là `switch_margin`. Khi khoảng cách không vượt quá độ rộng hysteresis, UI cảnh báo NEAR_SWITCH. Đây là thước đo độ nhạy, không phải xác suất dự đoán đúng. Thiếu bằng chứng, ảnh cũ hoặc sai ROI cho UNKNOWN, không có khoảng cách. Mốc replay dùng đồng hồ clip.

## Thí nghiệm độc lập với kịch bản mô phỏng

[Bốn bố trí](../data/pilots/congestion_v2/layouts.json) dùng chung mặt nạ tham chiếu 888 pixel. Mỗi phiên dùng một biến thể và chuỗi mức tải định trước. Dấu chấm biểu thị ô trống. Các ký hiệu s, v, l biểu thị diện tích 24, 32 và 40 pixel. Mỗi trạng thái kéo dài tám bước một giây. Bộ sinh làm mất ngẫu nhiên 8–20% đối tượng theo xác suất của từng phiên và nhân diện tích quan sát với hệ số ngẫu nhiên 0,88–1,12. Mỗi phiên có seed riêng. Nhãn được viết vào kịch bản trước khi gây nhiễu. Đây là phép thử đầu vào số, không qua YOLO, không có ảnh đường phố hay nhãn của người quan sát. Các phiên cùng thiết kế không chứng minh khả năng chuyển sang camera khác.

Train 96 bước, val 40, test 40. Hồi quy logistic dùng StandardScaler khớp trên train. Random Forest có 64 cây. Cả hai dùng số phát hiện và proxy chiếm chỗ, seed 90, cùng từ chối các mẫu mà ngưỡng không đủ bằng chứng. Chỉ so sánh khi có đủ bốn lớp sử dụng được ở train và val. Xếp hạng trên val lần lượt theo macro-F1 cao, recall CRITICAL cao, tỷ lệ báo động giả thấp, ECE thấp và p95 thấp. Khi hòa ba tiêu chí đầu, ưu tiên phương pháp có ECE đo được.

| Tập | Phương pháp | Macro-F1 | Recall CRITICAL | Báo giả | ECE | p95 quyết định (ms) |
|---|---|---:|---:|---:|---:|---:|
| Val | Ngưỡng | 0,411 | 0 | 0/32 | — | 0,026 |
| Val | Logistic | 0,964 | 1 | 0/32 | 0,295 | 0,945 |
| Val | Random Forest | 0,964 | 1 | 0/32 | 0,033 | 5,646 |
| Test | Ngưỡng | 0,698 | 0,625 | 0/32 | — | 0,023 |
| Test | Logistic | 0,956 | 1 | 0/32 | 0,282 | 0,908 |
| Test | Random Forest | 0,904 | 1 | 0/32 | 0,048 | 7,877 |

**Random Forest được chọn trên val** nhờ ECE thấp hơn Logistic. Trên test, Logistic lại nhanh hơn và có macro-F1 cao hơn. Cả hai tập đều có 8 nhãn CRITICAL. Độ phủ phân loại 90% ở val và 100% ở test. MAE đếm mô phỏng trên test là 1,075 xe/bước, dùng chung cho ba phương pháp.

Macro-F1 chỉ lấy lớp có nhãn, tính UNKNOWN là bỏ sót. Báo giả là dự đoán CRITICAL trong số nhãn xác định khác CRITICAL. ECE tính chênh lệch tuyệt đối giữa độ chính xác và xác suất lớp dự đoán, chia 10 khoảng bằng nhau và lấy trung bình có trọng số trên các mẫu có xác suất. Ngưỡng không phát xác suất. p95 đo riêng bước quyết định từng mẫu, gồm cả từ chối, không gồm đọc ảnh, YOLO hoặc huấn luyện. Thời gian phụ thuộc máy. [Log và các ma trận](../docs/v2/task-reports/T90-comparison.json)

## Chạy lại

```powershell
$env:YOLO_OFFLINE='true'
$env:YOLO_AUTOINSTALL='false'
./.venv/Scripts/python.exe -m ai.state.congestion_comparison --output "$env:TEMP/T90-comparison.json"
```

Với dữ liệu riêng, thêm `--manifest` và `--grants` theo [bộ kiểm T70](../data/scripts/validate_hcmc_pilot.py), đặt đầu ra ngoài Git. Cần quyền huấn luyện cả train và val. Cố định nguồn, phiên, hash ROI, thời điểm, nhãn thủ công và ảnh đã ẩn danh. Không dùng chung camera, phiên, clip cha hoặc khung trùng giữa các tập. Duyệt riêng các trường hợp đêm, mưa và che khuất trước khi đề xuất thay đổi.
