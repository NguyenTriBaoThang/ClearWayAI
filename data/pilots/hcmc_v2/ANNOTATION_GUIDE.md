# Hướng dẫn gán nhãn và duyệt mẫu T70

Mở đúng ảnh đã làm mờ, kiểm phiên bản ROI, hướng tiếp cận và đồng hồ của phiên. Người gán nhãn đọc ảnh hoặc video trước khi xem dự đoán của mô hình. Giữ bản vẽ vùng xe, ghi chú trường hợp khó và mã người duyệt trong hồ sơ riêng của phiên.

| Nhãn | Cách đo và xử lý thiếu bằng chứng |
|---|---|
| `count` (xe/ảnh) | Đếm xe máy, ô tô, xe buýt và xe tải có điểm giữa cạnh đáy nằm trong phần đường đã duyệt, ngoài mặt nạ tĩnh. Đếm xe nhìn thấy một phần khi xác định được đó là một xe riêng và vị trí tiếp đất. Ghi 0 khi thấy rõ đường trống, ghi null khi không xác định được tổng. |
| `occupied_px`, `road_px` | Tô vùng chiếm chỗ nhìn thấy của các xe được đếm trên ảnh gốc. Lấy **hợp** các vùng xe, giao với mặt nạ đường sau khi trừ vùng tĩnh. Đếm pixel đúng một lần. Tỷ lệ occupancy bằng `occupied_px / road_px`. Đây là tỷ lệ diện tích ảnh. Ground truth tô tay độc lập với proxy box của mô hình. |
| `congestion` | Dùng sổ ví dụ cho đúng camera/ROI. `FREE` khi xe thưa và phía trước còn trống; `MODERATE` khi có cụm xe và vẫn còn khoảng trống đáng kể; `HEAVY` khi dòng xe dày, phần đường trống bị thu hẹp; `CRITICAL` khi thấy hàng xe chiếm gần hết vùng tiếp cận hoặc kéo đến ranh giới. Ghi `UNKNOWN` khi ảnh không phân biệt được mức tải. Đối chiếu chuyển động khi có video. |
| `queue_m` | Chỉ dùng video có thời gian liên tục, đo được mét và nhìn thấy vạch dừng cùng đuôi hàng. Dùng các khung quanh thời điểm mẫu để xác nhận xe nối hàng và đứng hoặc đi chậm (quy ước T68 ≤ 3 km/h). Đo từ vạch đến đuôi hàng phía thượng lưu trên mặt đường đã hiệu chuẩn. Ghi 0 khi xác nhận không có hàng, null nếu đuôi ra khỏi ảnh, khuất hoặc thiếu hiệu chuẩn. |
| `clearance` | Trên video liên tục, xác định đoàn xe đã xếp hàng lúc bắt đầu xanh. Ghi `green_s` tại khung đầu có bằng chứng xanh hoặc sự kiện đồng bộ đã duyệt, `cleared_s` khi đuôi xe cuối của đoàn ban đầu đã rời vùng xung đột. Gán sự kiện một lần vào mẫu ở `green_s`. Thời gian giải tỏa bằng hiệu hai mốc. Cần nhìn được cả hai đầu sự kiện. Ghi null cho ảnh đơn, clip bị cắt, mất khung hoặc thiếu bằng chứng tín hiệu/vùng xung đột. [Định nghĩa clearance của dự án](../../../docs/CLEARANCE_TIME_SPEC.md) |

**Duyệt chéo.** Người thứ hai kiểm các khung test và các sự kiện hàng chờ/clearance; đối chiếu lại từng bất đồng về số xe, mức tải, mặt nạ hoặc mốc sự kiện. Ghi kết quả đã thống nhất, hoặc giữ null/`UNKNOWN` cho phần còn bất định. Rà riêng xe máy, đêm, mưa và mẫu bị loại. Chỉ tính sai số khi có nhãn đối chứng và dự đoán; công bố cùng số nhãn và độ phủ. Với congestion, dự đoán `UNKNOWN` trên một nhãn xác định là một lần bỏ phân loại trong ma trận nhầm lẫn.

**Ví dụ replay.** Ở khung 6, xe làn trên nằm trong ROI; xe làn dưới nằm ngoài. Nhãn đã kiểm là 1 xe, `FREE`, occupancy 32/888 (3,60%). Camera dùng đồng hồ video 1,000 giây, không có mốc UTC thực địa. Clip không có sự kiện bắt đầu xanh hay thước đo mét nên cả hai nhãn thời gian giải tỏa và chiều dài hàng đều null. [Manifest mẫu](manifest.json)
