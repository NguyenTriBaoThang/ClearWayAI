# T91 · Dự báo thời gian giải phóng theo kế hoạch đèn

**Chỉ dùng ngoại tuyến trong SUMO.** Mô hình trả một ước lượng thời gian cho các trường hợp quan sát được sự kiện. Chưa có kiểm chứng thực địa hay ước lượng xác suất giải phóng trước hạn. Dispatch tiếp tục dùng [T71](../../../docs/v2/task-reports/T71.md), đo từ đầu xanh tới khi toàn bộ đoàn ban đầu ra khỏi nút.

## Nhãn T91

Mốc quyết định là giây 8. SUMO chạy bước 0,5 giây. Trên đoạn đường giữa hai nút, chốt danh sách xe lúc 7,5 giây. Khi xe sang cạnh kế tiếp và đi được ít nhất chiều dài xe, coi đuôi xe đã ra khỏi nút. Tính thời gian từ quyết định tới lần xác nhận thứ hai liên tiếp thỏa cả bốn điều kiện sau.

- Còn tối đa 2 xe của nhóm ban đầu chưa qua nút.
- Trên đoạn cần giải phóng còn tối đa 2 xe dừng, tốc độ dưới 0,1 m/s.
- Đoạn này còn ít nhất 85% sức chứa.
- Đoạn nhận phía sau còn ít nhất 20% sức chứa.

Các ngưỡng trên là lựa chọn thử nghiệm. Sức chứa còn lại là 1 trừ tổng chiều dài xe và khoảng cách tối thiểu chia cho tổng chiều dài ba làn, chặn dưới tại 0. Đây là đại lượng mô phỏng theo mét làn. Proxy diện tích hộp ảnh T90 chưa được hiệu chỉnh sang đại lượng này.

Nếu tới giây 40 chưa đủ hai lần xác nhận thì ghi CENSORED, `observed_s = 32` và `clearance_s = null`. Lỗi nhật ký đèn, thiếu dữ liệu, va chạm và cảnh báo ngoài danh sách cho phép làm dừng bộ sinh. Một cảnh báo phanh gấp được ghi riêng cho mỗi lần SUMO báo sự kiện.

## Thiết kế và chống rò rỉ

[Bộ sinh](../../../simulation/experiments/plan_clearance.py) dùng [mạng Điện Biên Phủ T79](../../../docs/v2/task-reports/T79.md), bản đồ © OpenStreetMap contributors, ODbL 1.0. Nhu cầu và chương trình đèn đều là giả định. Mỗi kịch bản sinh 12–36 lượt đến, 6–36 xe ban đầu trên đoạn đích, 0–36 xe phía sau và 12 xe phía trước nút chặn. Xác suất sinh xe máy là 25%, 45%, 65% hoặc 80%. Xe còn lại là ô tô.

Mỗi seed giữ nguyên tệp nhu cầu, chạy bốn kế hoạch. Đèn đầu đoạn mở ngay hoặc giữ thêm 24 giây, xanh 36 giây. Đèn cuối đoạn bắt đầu xả sau 0, 4 hoặc 8 giây, xanh 16 hoặc 34 giây. Các cặp `gate_green_s` và `drain_green_s` lưu [giây bắt đầu tuyệt đối, thời lượng]. Mọi chu kỳ qua SignalSafetyGateway. Bộ sinh so khớp khoảng xanh với nhật ký SUMO và kiểm tra lịch sử trước quyết định giống nhau giữa bốn lượt.

| Tập | Seed | Cặp nút đầu → cuối | Đoạn đích | Đạt / tổng |
|---|---|---|---|---:|
| Train | 91001–91036 | 411917834 → 411926607 | 408246393#3 | 141/144 |
| Val | 91101–91110 | 411926607 → 411926415 | 408246393#4 | 39/40 |
| Test | 91201–91210 | 411926415 → 411926403 | 408246393#5 | 40/40 |

Các tập tách theo kịch bản, seed và cặp nút. Những đoạn liền kề dùng chung một số nút trên cùng hành lang. Chưa đánh giá chuyển sang mạng đường khác. Bốn phương án cùng seed là quan sát ghép cặp. Test chỉ có 10 kịch bản độc lập.

[Đặc trưng](schema.json) dùng 5 mẫu từ giây 3,5 đến 7,5, cách nhau 1 giây, gồm số xe đầu vào, số xe đoạn đích, số xe dừng, sức chứa trống của hai đoạn và số xe máy đoạn đích. Thêm bốn tham số đèn đã biết tại quyết định. Không dùng seed, số xe sẽ đến, sự kiện sau quyết định, thời gian kết thúc hoặc cảnh báo phanh làm đầu vào. [Bộ chuẩn hóa](scaler.json) chỉ khớp trên train có nhãn thời gian.

## Huấn luyện và đánh giá

[Pipeline](../../../ai/clearance/plan_models.py) ước lượng [công thức xả](discharge.json) bằng bình phương tối thiểu không âm. Thời gian bằng độ trễ tới khi xanh cộng thời gian khởi động và thời gian phục vụ số xe vượt ngưỡng trên ba làn. Hệ số phục vụ là trung bình theo tỷ lệ xe máy và ô tô. Công thức giả định dòng xả liên tục, không phân biệt thời lượng giữ đầu vào hoặc kéo dài xanh khi cùng độ trễ. [XGBoost](xgboost.ubj) dùng mẫu cuối, 80 cây sâu tối đa 3. [GRU hiện có](gru.npz) dùng cả chuỗi, 16 chiều ẩn và 65 epoch. Seed 91. Hai tệp là checkpoint cuối dùng cho suy luận. Không lưu trạng thái tối ưu Adam để tiếp tục giữa epoch.

| Phương pháp | MAE val (s) | RMSE val (s) | MAE test (s) | RMSE test (s) | p50 / p95 test (ms) |
|---|---:|---:|---:|---:|---:|
| Công thức xả | 1,241 | 2,363 | 0,738 | 1,110 | 0,0035 / 0,0040 |
| XGBoost | 1,904 | 3,190 | 1,601 | 1,970 | 0,8429 / 3,0235 |
| GRU | 1,284 | 1,966 | 1,020 | 1,278 | 0,3566 / 0,7295 |

Chọn công thức xả theo MAE val trước khi chấm test. GRU có RMSE val thấp hơn. [Kết quả từng lượt](evaluation.json) lưu phần dư bằng thực tế trừ dự báo. Độ trễ đo một dự báo trên CPU sau một lần làm nóng, gồm bước chuẩn hóa khi có, không gồm mô phỏng, tạo tensor hoặc đọc tệp.

| Giữ đầu vào / xanh xả (s) | Quá hạn trên cả ba tập | MAE test công thức / XGBoost / GRU (s) |
|---|---:|---:|
| 0 / 16 | 4/56 | 0,792 / 1,965 / 1,090 |
| 0 / 34 | 0/56 | 0,792 / 1,956 / 1,044 |
| 24 / 16 | 0/56 | 0,685 / 1,242 / 1,063 |
| 24 / 34 | 0/56 | 0,685 / 1,242 / 0,884 |

Bốn lượt quá hạn không có phần dư và không tham gia khớp hồi quy hoặc tính MAE/RMSE. Việc loại thời gian chưa biết có thể làm sai số trông thấp hơn trên kịch bản khó. Kết quả chưa đủ để dùng thời gian dự báo làm hạn an toàn hoặc tự động chọn kế hoạch ngoài thực địa.

## Tái lập

Từ thư mục gốc với các phụ thuộc Python của dự án, SUMO 1.29.0 và netconvert trên PATH. Có thể bỏ qua bước sinh nếu dùng [dữ liệu đã chốt](../../../simulation/experiments/plan_clearance_episodes.json). Dùng thư mục riêng khi thử lại để giữ nguyên [registry](registry.json) và thời điểm chạy gốc.

```powershell
./.venv/Scripts/python.exe -m pip install xgboost==3.4.1
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
python -m simulation.experiments.plan_clearance --output "$env:TEMP/t91.json"
./.venv/Scripts/python.exe -m ai.clearance.plan_models --dataset "$env:TEMP/t91.json" --output "$env:TEMP/t91-models"
```

Dùng `load_bundle()` để kiểm tra SHA-256 rồi nạp các checkpoint. Đối chiếu kết quả theo seed và kế hoạch. Thời điểm ghi, hash tệp có thời điểm ghi và độ trễ có thể thay đổi giữa các lượt.
