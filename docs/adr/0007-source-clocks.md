# ADR 0007 · Tách nguồn và đồng hồ khi đánh giá

**Trạng thái** · Ghi nhận quyết định đang áp dụng trong [T103](../v2/task-reports/T103.md), [T105](../v2/task-reports/T105.md) và [T107](../v2/task-reports/T107.md).

## Bối cảnh

Cùng một màn hình có thể hiển thị ETA từ đồ thị, video tổng hợp và pha đèn SUMO. Khi tua clip hoặc dừng phát, đồng hồ của chúng lệch nhau. Một ô thiếu dữ liệu có thể bị hiểu nhầm là đường trống.

## Quyết định

Giữ danh tính nguồn, chế độ, thời điểm và đơn vị của từng phép đo. Chỉ ghép các lượt mô phỏng tương thích về seed, tuyến, nhu cầu và thời gian. Đánh giá độ mới theo nguồn. Giữ giá trị chưa biết khi thiếu bằng chứng. Không dùng nhãn tay để lấp kết quả tự động. Chỉ cho phép đề xuất qua Safety Gateway trong mô phỏng. Bộ giả lập ESP32 phản chiếu bản ghi riêng.

## Hệ quả và kiểm tra

Người xem cần đối chiếu ba đồng hồ trong demo. Đổi lại, việc tua sẽ không tạo ra quan sát thực địa hay gửi lệnh. Kiểm tra bằng [bài thử trình phát](../../tests/test_integrated_demo_v2.py) và [bài thử ghép cặp](../../tests/test_final_benchmark_v2.py). Chỉ xem xét thay đổi sau khi có quyền, hiệu chỉnh và bằng chứng đồng bộ độc lập.
