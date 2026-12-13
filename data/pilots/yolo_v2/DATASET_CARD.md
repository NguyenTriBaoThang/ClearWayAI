# T89 · Dữ liệu nhận diện bốn lớp xe

[Manifest 1.0.0](manifest.json) được rà soát ngày 13/12/2026. Cả ba tập đều rỗng. [Kiểm kê](../../../docs/v2/task-reports/T89-audit.json) ghi nhận 9 ảnh JPEG cũ đều một màu. Ba khung hình replay của [T70](../../../docs/v2/task-reports/T70.md) chỉ có nhãn tổng hợp theo vùng. Hai nguồn [T88](../../../docs/v2/camera-source-report.md) còn bị chặn. [Ảnh tham chiếu](reference.json) được tách riêng để kiểm tra suy luận trên máy.

## Chuẩn bị bản dữ liệu riêng

1. Tạo thư mục ngoài Git chứa bản sao manifest và `images/<id>.png`. Tăng `version` mỗi khi thay nguồn, nhãn hoặc cách chia tập. Ghi ngày duyệt vào `reviewed_on`. [JSON Schema](manifest.schema.json) mô tả kiểu dữ liệu. Lệnh `audit` kiểm tra thêm quan hệ giữa các trường và ảnh.
2. Xác minh điều khoản của từng nguồn. Với `LICENSED_PUBLIC`, người phụ trách lưu giấy phép, đối chiếu phạm vi cho phép và điền `license_ref`. Với `AUTHORIZED_FIELD`, truyền thêm `--grants` trỏ tới tệp JSON riêng theo [Grant của T70](../../scripts/validate_hcmc_pilot.py). Mỗi mục có `camera_id`, `session_id`, `reference` khớp `license_ref`, `license` và `uses`. Cần đủ `store_redacted`, `annotate`, `evaluate` và thêm `train` cho train và val. Nguồn bị chặn trong [registry](../../cameras/registry.json) bị loại kể cả khi có tệp cấp quyền.
3. Ghi mã camera, phiên, thời điểm chụp kèm múi giờ và SHA-256 của nguồn cha. Che mặt và biển số, loại metadata, lưu ảnh PNG RGB. Ghi SHA-256 tệp PNG vào `sha256`. Người duyệt xác nhận `redaction_verified`, `evaluation_allowed` và quyền `training_allowed` theo từng mẫu. Mã định danh dùng chữ ASCII, số, dấu gạch ngang hoặc gạch dưới. Công cụ không thể tự xác minh giấy phép, hình ảnh đã che đủ hay danh tính người duyệt.
4. Đặt `roi` theo ảnh gốc. Gán `xyxy` theo góc trên trái của ảnh sau khi cắt ROI. Cả hai dùng pixel nguyên [trái, trên, phải, dưới), không tính biên phải và dưới. Đánh dấu riêng từng xe nhìn thấy trong vùng, lấy hộp sát phần nhìn thấy và đặt `occluded` khi bị che. Chỉ dùng `motorcycle`, `car`, `bus`, `truck` theo thứ tự 0–3. Nếu không thể nhận diện chắc chắn, đưa ảnh về duyệt lại. Chỉ để `boxes` rỗng khi xác nhận vùng không có xe thuộc bốn lớp.
5. Ghi `lighting` là `day`, `night` hoặc `unknown` và `rain` là true, false hoặc null nếu thiếu thông tin. Người thứ hai kiểm tra ROI, lớp, hộp, che khuất và điều kiện cảnh trước khi chốt. Dùng mã `annotator` và `reviewer` khác nhau.

## Chia tập và kiểm tra

Giữ toàn bộ ảnh cùng camera, phiên hoặc nguồn cha trong một tập. Chốt test trước khi chọn mô hình. Công cụ loại ID trùng, ảnh đồng màu, pixel ROI trùng và yêu cầu duyệt lại khi hai ROI thu nhỏ về ảnh xám 16 × 16 có sai khác tuyệt đối trung bình ≤ 3 trên thang 255. Đối chiếu thủ công các cảnh liền kề vì quy tắc này có thể bỏ sót ảnh gần trùng hoặc chặn nhầm cảnh tĩnh.

T89 chọn mức tối thiểu 300 ảnh riêng biệt theo cận dưới mục tiêu T70 và yêu cầu mỗi tập có ít nhất một hộp của từng lớp. Đây là ngưỡng khởi chạy. Cần xem thêm phân bố camera, ngày đêm, trời mưa và xe máy bị che trước khi kết luận về độ chính xác. [Cách chạy](../../../models/T89-model-card.md)
