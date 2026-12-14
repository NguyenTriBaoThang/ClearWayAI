# Điều kiện phát hành và giới hạn

**BLOCKED** đối với triển khai thực địa và phát hành chính thức. Có thể kiểm tra [bản demo](T107-operator.md) và [cấu hình cục bộ](local-deployment.md). Kết quả một lần chạy trên máy cá nhân chỉ áp dụng cho cấu hình ghi trong báo cáo.

## Bằng chứng còn thiếu

| Phạm vi | Quan sát đã ghi | Việc cần kiểm tra tiếp |
| --- | --- | --- |
| Hiệu năng và giao diện | [T106](task-reports/T106.md) đo 14,99 và 14,39 FPS so với mục tiêu 55. Còn khác ảnh đích và cảnh báo phụ thuộc mức cao. | Sửa lỗi, chạy lại cùng cấu hình, so ảnh và rà soát phụ thuộc trên phiên bản dự kiến phát hành. |
| Trình diễn | [T107](task-reports/T107.md) đã có video 300 giây sau đợt QA. 760 khung được bộ giả lập ESP32 xác nhận. | Lấy phiếu nghiệm thu độc lập, kiểm tra LED trên sa bàn cách ly. |
| Môi trường | [T108](task-reports/T108.md) kiểm tra Windows CPU. Linux mới kiểm tra giải phụ thuộc. | Thử cài sạch Linux, khôi phục dữ liệu và chạy lại trên máy đích. Xác minh CI và gói phát hành. |
| Quan sát thực địa | [T103](task-reports/T103.md) còn BLOCKED_EXTERNAL. | Phê duyệt quyền theo nguồn và mục đích, thời hạn, lưu giữ, thu hồi và quy trình dừng. Chỉ quan sát thụ động. |

## Câu hỏi nghiên cứu còn mở

- **Camera có phân biệt được đường trống và bỏ sót xe?** [T69](task-reports/T69.md) và [T90](task-reports/T90.md) cho thấy giới hạn của clip tổng hợp. Cần đánh giá trên tập được phép ở các điều kiện sáng và mật độ khác nhau, giữ riêng camera kiểm thử.
- **Khoảng dự báo có bao phủ đúng khi đổi nút giao?** [T71](task-reports/T71.md) và [T92](task-reports/T92.md) mới kiểm tra trong phạm vi dữ liệu mô phỏng. Cần đo sai số và độ phủ theo nút, tách ca không giải phóng đúng hạn.
- **Lợi ích có bền khi đổi nhu cầu?** [T105](task-reports/T105.md) cho thấy chi phí chờ nhánh của B4. Cần ghép cặp theo ngày và tuyến mới, theo dõi cả chờ nhánh và phục hồi. Không suy diễn tác động lên thời gian cấp cứu ngoài đời.

## Giấy phép và ghi nguồn

- Mã dự án có [giấy phép MIT](../../LICENSE). Kiểm tra riêng [tài sản và hình ảnh](../../assets/README.md) khi dùng lại logo hoặc ảnh giao diện.
- Dữ liệu bản đồ © OpenStreetMap contributors, ODbL 1.0. Giữ ghi công và xem [điều khoản OpenStreetMap](https://www.openstreetmap.org/copyright) khi phân phối.
- Đối chiếu [đăng ký trọng số](../../models/weights_manifest.json) và [điều khoản Ultralytics](https://www.ultralytics.com/license) cho mã và mô hình trước khi đóng gói. ZIP demo chỉ phát bản ghi, không kèm trọng số.
- Không đưa khóa vận hành, ảnh camera chưa được cấp phép, vị trí bệnh nhân hay dữ liệu nhận diện vào hồ sơ chia sẻ. [Quy trình pilot](shadow-pilot.md) mô tả phạm vi quan sát.

Xem [checklist phát hành](release.md), [bản nháp PR](PR-DRAFT.md) và [ghi chú phát hành nháp](RELEASE-DRAFT.md).
