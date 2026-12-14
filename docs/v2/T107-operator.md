# Trình diễn tích hợp ClearWay AI trong 5 phút

## Chuẩn bị

1. Chép cả thư mục [demo](../../apps/web/public/demo/index.html) gồm `index.html`, `demo.css`, `recording.js`, `integration.js`, `scene.js` và `player.js`. Có thể dùng thư mục này trực tiếp trên máy không có mạng, không cần Python, SUMO hay khóa vận hành.
2. Mở `index.html` bằng Chrome. Nếu chạy từ kho mã, có thể dùng `npm run demo` rồi mở [máy chủ cục bộ](http://127.0.0.1:4174/). Chọn **VI** cho tiếng Việt hoặc **EN** cho tiếng Anh. Dùng cửa sổ 1600 × 900 khi trình chiếu.
3. Xác nhận dòng **PHÁT LẠI NGOẠI TUYẾN**, seed 84, hai phương án V1 và V2, dòng **GIẢ LẬP ESP32**. Nếu trình phát báo lỗi hoặc trống, chép lại trọn bộ sáu tệp từ cùng phiên bản.
4. Chọn **↺**, tốc độ **1×** và bấm **Phát** một lần. Giữ thẻ trình duyệt ở phía trước. Chuyển thẻ hoặc kéo thanh thời gian sẽ tạm dừng. Bấm **Phát** để tiếp tục.

## Các bước đối chiếu

| Đồng hồ trình bày | Nội dung cần thấy |
| --- | --- |
| 00:00–00:40 | Hai cặp tọa độ mẫu xuất phát và hiện trường. Điểm thứ ba là bệnh viện mô phỏng. ETA thông thoáng được tính trên đồ thị TP.HCM cho hai chặng. |
| 00:40–01:10 | Camera tổng hợp chuyển qua các khung. Có thể bấm **Khung kế tiếp** khi tạm dừng. Nhãn tay FREE ở khung 6 độc lập với YOLO11s chưa phát hiện xe. Ùn tắc tự động giữ UNKNOWN. |
| 01:10–01:50 | V2 hoãn rẽ A và kéo dài pha xả B. Bản tin VMS và gói V2X mô phỏng chỉ có hiệu lực từ 43,5 đến trước 59 giây SUMO. |
| 01:50–02:35 | Hai lần đánh giá READY tại B. Ở mốc 02:15, thời gian SUMO là 54,5 giây, B bên V1 vàng và bên V2 xanh. LED giả lập B phải xanh. |
| 02:35–03:20 | V2 qua B, tới hiện trường rồi đón người. Bản tin hết hạn. Kiểm tra phục hồi A–B sau khi xe đi qua. |
| 03:20–04:20 | Xe rời hiện trường đi bệnh viện. V2 hiển thị thời gian hai chặng 25 và 63,5 giây, không cộng 10 giây đón người. |
| 04:20–05:00 | V1 hiển thị 81,5 và 105 giây. Kiểm tra cả hai lượt hết xe, đồng thời đọc hàng chờ nhánh cực đại 8 và 14 xe. Có thể phát lại từ đầu. |

## Storyboard và lời dẫn

![Đối chiếu lúc 02:15 · Đèn B trên trục chính và LED giả lập V2 cùng xanh.](task-reports/T107/pair.png)

- **Mở đầu** · “Hai phương án chạy trên cùng nhu cầu. Hai ETA trên bản đồ thuộc đồ thị địa lý, còn đồng hồ dưới xe thuộc mạng SUMO rút gọn.”
- **Giữa phim** · “Tại A, V2 hoãn rẽ 6 giây. Tại B, V2 tăng pha xả 6 giây. READY chỉ áp dụng cho lần kiểm tra cục bộ.”
- **Kết phim** · “Xe đến sớm hơn trong lượt này, nhưng hàng chờ nhánh cực đại tăng từ 8 lên 14 xe. Để so sánh trên nhiều seed, hãy xem bảng T105.”

![Kết thúc lúc 05:00 · Thời gian hai chặng và hàng chờ nhánh trong một lượt seed 84.](task-reports/T107/finish.png)

[15 mốc ghi hình](task-reports/T107/capture.json) · [Kết quả nhiều seed](reproduction.md) · [Điều kiện phát hành](readiness.md)

## Phiếu kiểm tra

- [ ] Không kết nối mạng, mở được bản ghi và chuyển ngôn ngữ không mất mốc.
- [ ] Hai xe chạy trên cùng đồng hồ SUMO, đèn mô phỏng V2 khớp LED A–D.
- [ ] Nhãn tay, kết quả mô hình và trạng thái chưa biết được phân biệt rõ.
- [ ] Cảnh báo tự hết hạn, hai chặng kết thúc, kết quả phục hồi hiện đúng.
- [ ] Sau 05:00, **Phát lại** đưa trình phát về đầu.

Người kiểm tra __________ Ngày __________ Máy và trình duyệt __________ Ghi chú __________

Cảnh 3D minh họa hình học hành lang SUMO, có nén khoảng cách nhánh và phóng đại biểu tượng xe. Không dùng để đo vị trí thực địa. Đồng hồ trình bày, thời gian SUMO và thời gian clip camera là ba đại lượng riêng. Camera không cấp dữ liệu điều khiển cho lần chạy này. Đèn giả lập chỉ phản chiếu chiều trục chính. Chưa thử thiết bị thật. Không nối với hệ thống giao thông công cộng.

[Xem báo cáo kỹ thuật và bằng chứng](task-reports/T107.md)
