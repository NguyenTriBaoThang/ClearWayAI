# ClearWay AI · Trình diễn điều phối trong 5 phút

**Mục tiêu** — So sánh ClearWay cũ (B2, bên trái) và V2 có điều tiết dòng xe (B4, bên phải). Hai lượt dùng chung seed 84, tải vừa và tuyến bốn nút A–D. Đây là bản ghi mô phỏng. Không dùng kết quả để hướng dẫn giao thông ngoài đường.

## Mở bản trình diễn

- **Từ gói ZIP** — Giải nén toàn bộ thư mục. Mở `demo/index.html` bằng Chrome. Giữ nguyên các tệp `demo.css`, `player.js`, `scene.js`, `integration.js` và `recording.js` bên cạnh tệp HTML. Xem [hướng dẫn T107](T107-operator.md) cho phiên bản tích hợp.
- **Từ mã nguồn** — Tại thư mục gốc, chạy `npm run demo` và mở địa chỉ [127.0.0.1:4174](http://127.0.0.1:4174/). Dừng máy chủ bằng Ctrl+C. Nếu cổng đang bận, mở trực tiếp `apps/web/public/demo/index.html`.
- **Từ trang chủ ClearWay** — Chọn **Offline demo · B2 vs V2**. Khi máy chủ ngừng hoạt động, chuyển sang bản HTML đã lưu trên máy.

Chọn **Phát** ở tốc độ **1×** để trình bày liên tục. Dùng **‹** hoặc **›** để quay lại hoặc đi tiếp một mốc. Thanh trượt và danh sách mốc cho phép nhảy tới phần cần kiểm tra. Sau khi chuyển mốc hoặc ẩn thẻ trình duyệt, bấm **Phát** để tiếp tục. Nút **↺** đưa bản trình diễn về đầu.

## Đọc màn hình

- Thanh **05:00** đo thời gian trình bày. Đồng hồ **SUMO** bên dưới hai sơ đồ dùng giây mô phỏng, cùng thời điểm ở cả hai bên. Các quyết định được chiếu chậm. Các đoạn chờ được tua nhanh. Dấu gạch ngang ở thời gian chặng nghĩa là xe chưa tới đích.
- Dấu cộng đỏ chỉ xe cấp cứu, các vạch màu vàng nhạt là xe dân sự. Đèn A–D thể hiện chiều trục chính. **Rẽ A** là tín hiệu riêng cho lượt rẽ vào trục chính. Hàng chờ nhánh là số xe dừng trên bốn làn đường nhánh ở A và B.
- **Camera · Mẫu tổng hợp** có đồng hồ riêng. Khung chưa gán nhãn hiển thị UNKNOWN. FREE là nhãn thủ công cho vùng đếm ở làn trên. Bản ghi không sử dụng camera trực tiếp, tài khoản điều hành, khóa bí mật hay thiết bị ESP32.

## Kịch bản thuyết trình

| Phút | Thao tác và nội dung cần chỉ trên màn hình |
| --- | --- |
| 00:00–00:20 | Nhận nhiệm vụ T84-084. Chỉ hai tọa độ mẫu công cộng trên đồ thị TP.HCM. |
| 00:20–00:40 | Đọc tuyến từ Nguyễn Thị Minh Khai × Cách Mạng Tháng Tám tới 3 Tháng 2 × Lý Thường Kiệt, rồi đến cổng Chợ Rẫy. Các nút A–D là sơ đồ giả lập, không theo tỉ lệ địa lý. |
| 00:40–00:55 | Quét camera. Khung 5 chưa có nhãn, trạng thái UNKNOWN. |
| 00:55–01:10 | Kiểm tra khung 6 lúc 1,00 giây của camera mẫu. Làn trên có một xe và nhãn FREE. Chỉ rõ khung ảnh độc lập với lưu lượng SUMO. |
| 01:10–01:30 | Lúc SUMO 43 giây, V2 hoãn lượt rẽ A trong 6 giây và kéo dài pha xả B thêm 6 giây. Quan sát số xe chờ nhánh. |
| 01:30–01:50 | Đọc cảnh báo VMS giả lập cho vùng B. Bản tin có hiệu lực từ 43,5 đến trước 59 giây SUMO. |
| 01:50–02:15 | READY được ghi nhận tại làn xe đi tới B ở giây 44,5. Đây là đánh giá cục bộ tại thời điểm quan sát. |
| 02:15–02:35 | Tại giây 54,5, kiểm tra lại READY. Đèn trục B của B2 đang vàng, của V2 đang xanh. |
| 02:35–03:00 | Xe V2 qua B ở giây 56,5. Theo dõi xe B2 trong cùng khung thời gian. |
| 03:00–03:20 | Xe V2 tới hiện trường sau 25 giây kể từ điều phối. Dừng đón người 10 giây. |
| 03:20–03:55 | Bắt đầu chặng bệnh viện từ giây 75. Quan sát thông tin phục hồi A–B sau khi hàng chờ nhánh đã hết và pha trở về lịch gốc. |
| 03:55–04:20 | Xe V2 tới bệnh viện ở giây 138,5. Chặng hai mất 63,5 giây, tách riêng khoảng đón người. |
| 04:20–04:45 | B2 đã tới đích. So sánh hai chặng và thời gian dừng xe. Tiếp tục theo dõi xe dân sự sau nhiệm vụ. |
| 04:45–05:00 | V2 hết xe trước. Khi kết thúc, chỉ rõ hàng chờ nhánh cực đại ở V2 là 14 xe và B2 là 8 xe. Đây là một cặp thử nghiệm, cần xem T83 để đánh giá nhiều tình huống. |

## Phiếu nghiệm thu tại máy trình diễn

Người vận hành __________  Ngày __________  Trình duyệt và thiết bị __________

- [ ] Giải nén gói, ngắt mạng, mở lại HTML và kiểm tra cả hai sơ đồ hiển thị.
- [ ] Kiểm tra nhãn mô phỏng, seed, tọa độ, nguồn camera và hai đồng hồ riêng.
- [ ] Tạm dừng, chuyển mốc, kéo thanh thời gian, đổi tốc độ và đưa về đầu.
- [ ] Ở 00:40, chọn **Khung kế tiếp** để kiểm tra UNKNOWN chuyển thành FREE.
- [ ] Kiểm tra đèn rẽ tại A, pha xả B, thời hạn cảnh báo và hai mốc READY.
- [ ] Xác nhận hai thời gian B2 là 81,5 và 105 giây. V2 là 25 và 63,5 giây.
- [ ] Xác nhận chỉ số phục hồi V2 là 14,5 giây kể từ lúc xe qua B. Cửa sổ kiểm chứng kéo dài thêm 5 giây. Không đồng nhất chỉ số này với thời điểm hết xe.
- [ ] Phát tới 05:00, xác nhận cả hai lượt hết xe và có thể phát lại.

Kết quả và ghi chú ________________________________________________________

## Nguồn và giới hạn

Tọa độ mẫu từ đồ thị cục bộ ClearWay, © OpenStreetMap contributors (ODbL 1.0). Điểm đầu (10.773100, 106.689900), hiện trường (10.765800, 106.666500), bệnh viện (10.757766, 106.659632). Tuyến tham chiếu công cộng ánh xạ sang bốn đoạn mô phỏng. Vị trí dừng xe nằm bên trong đoạn đường SUMO. Không có thông tin bệnh nhân.

Bản ghi T83 dùng SUMO 1.29.0, kịch bản medium, seed 84. Camera clearway-road-replay là mẫu tổng hợp do ClearWayAI contributors cung cấp, 6 khung/giây. Các khung 6, 8, 10 được gán nhãn thủ công ngày 11/12/2026. Cảnh báo chỉ hiển thị trong bản trình diễn. Không dùng tín hiệu ngoài hệ thống.
