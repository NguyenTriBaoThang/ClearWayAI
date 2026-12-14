<p align="center"><img src="assets/branding/clearway-logo.jpg" alt="ClearWay AI" width="144"></p>

# ClearWay AI

**Điều phối xe ưu tiên trong mô phỏng giao thông.** ClearWay AI lập tuyến hai chặng, ước lượng thời gian đến từng nút, kiểm tra khả năng tiếp nhận xe và so sánh tác động lên các đường nhánh. Phiên bản V2 đang được đề xuất phát hành dưới tên **v0.2.0**.

[![CI](https://github.com/NguyenTriBaoThang/ClearWayAI/actions/workflows/ci.yml/badge.svg)](https://github.com/NguyenTriBaoThang/ClearWayAI/actions/workflows/ci.yml)
[Tiến độ V2](docs/v2/COMPLETION_MATRIX.md) · [Thay đổi](CHANGELOG.md) · [Giới hạn vận hành](docs/v2/safety.md) · [MIT](LICENSE)

## Nghiệm thu T110

**Chưa đủ điều kiện phát hành.** [Chạy bản ngoại tuyến](docs/v2/RELEASE-NOTES.md) · [Biên bản nghiệm thu](docs/v2/task-reports/T110.md) · [Việc còn chờ bên ngoài](docs/v2/task-reports/T110/review.json) · [Quy trình kiểm tra](docs/v2/task-reports/T110/reproduce.md)

Gói phát lại chạy trên máy cá nhân. Dashboard chưa đạt ngân sách 3D, đánh giá phụ thuộc và nghiệm thu độc lập còn mở. Tích hợp hiện trường cần quyền dữ liệu, thí điểm có giám sát và thử nghiệm phần cứng thật.

## Bắt đầu

- **Xem ngay** · [Hướng dẫn demo và storyboard](docs/v2/T107-operator.md) · [Video 5 phút qua Git LFS](docs/v2/task-reports/T107/demo.mp4)
- **Dùng thử** · [Cài đặt Windows và Linux](docs/v2/local-deployment.md) · [Hướng dẫn và FAQ](docs/v2/user-guide.md) · [English guide](docs/v2/operations.md)
- **Đánh giá** · [Hồ sơ kỹ thuật](docs/v2/dossier.md) · [Dữ liệu, huấn luyện và tái lập](docs/v2/reproduction.md) · [Cổng tài liệu](docs-site/README.md)
- **Phát hành còn BLOCKED** · [Giới hạn và nguồn](docs/v2/readiness.md) · [Bản nháp PR](docs/v2/PR-DRAFT.md) · [Bản nháp v0.2.0](docs/v2/RELEASE-DRAFT.md)

## Chạy demo 5 phút

Có thể mở trực tiếp [apps/web/public/demo/index.html](apps/web/public/demo/index.html) sau khi tải đủ sáu tệp trong cùng thư mục. Không cần mạng, API, khóa hay cài SUMO. Nếu đã có Node.js, chạy từ thư mục gốc và mở [trình phát ngoại tuyến](http://127.0.0.1:4174/).

```bash
npm run demo
```

Chọn **Phát** hoặc chuyển tới **02:15** để đối chiếu màu đèn tại B. Hai khung dùng cùng seed 84 và cùng đồng hồ SUMO. Camera mẫu dùng đồng hồ riêng. [Kịch bản tiếng Việt và checklist](docs/v2/T107-operator.md) · [Kiểm thử gói ZIP](docs/v2/task-reports/T108.md)

![Bản ghi SUMO B2 và V2 tại giây 54,5, camera tổng hợp độc lập](docs/v2/task-reports/T107/pair.png)

## Khởi động ứng dụng tương tác

Làm theo [hướng dẫn T108](docs/v2/local-deployment.md) để chạy API một tiến trình và giao diện trên máy cục bộ. Chọn REPLAY để xem bản ghi, OBSERVE để chỉ đọc hoặc SIMULATION với khóa riêng của phiên. Kiểm tra [API](http://127.0.0.1:8000/ready) rồi mở [trang chủ](http://127.0.0.1:3000/). Giao diện mặc định là tiếng Việt, chọn EN để đổi ngôn ngữ.

| Mục tiêu | Mở | Điều kiện |
|---|---|---|
| Xem chuyến SUMO đã ghi | [3D Digital Twin](http://127.0.0.1:3000/digital-twin) | WebGL, dữ liệu T81 có sẵn |
| Xem nguồn và khung hình mẫu | [Dispatch](http://127.0.0.1:3000/dispatch) → OBSERVE | API cục bộ. REPLAY mở bản ghi độc lập |
| Điều phối đến hiện trường và bệnh viện | Dispatch → SIMULATION | Khóa demo từ môi trường API. [Hướng dẫn](docs/v2/operations.md) |
| Chạy và xem lại phiên giao thông | [Simulation](http://127.0.0.1:3000/simulation) | Dữ liệu nằm trong tiến trình API |
| So sánh hai lượt chạy mới | [Experiments](http://127.0.0.1:3000/experiments) | Cần `sumo` và `netconvert`. [Cách tái lập](simulation/README.md) |
| Xem lại quyết định chặn dòng vào và xả xe | [Experiments → Gate and drain replay](http://127.0.0.1:3000/experiments) | Chọn tình trạng lối ra, khoảng dự báo và seed để so sánh ba chính sách. [Báo cáo T94](docs/v2/task-reports/T94.md) |
| So sánh tác động chuyển hướng | [Experiments → Feeder and diversion replay](http://127.0.0.1:3000/experiments) | Chọn seed và tỷ lệ 0–100% để xem độ trễ toàn mạng và hàng chờ đường nhánh. [Báo cáo T95](docs/v2/task-reports/T95.md) |

[Hai chặng](docs/v2/task-reports/T96.md) · [Điều phối nhiều xe](docs/v2/task-reports/T97.md) · [Khôi phục](docs/v2/task-reports/T98.md) · [Cảnh báo](docs/v2/task-reports/T99.md) · [GIS](docs/v2/task-reports/T100.md) · [Quan sát](docs/v2/task-reports/T101.md) · [Camera](docs/v2/task-reports/T102.md) · [Pilot thụ động](docs/v2/shadow-pilot.md)

## Kiến trúc hệ thống

```mermaid
flowchart TD
  UI[React và Three.js] --> API[FastAPI]
  API --> Mission[Mission và GIS hai chặng]
  Mission --> Plan[ETA và kế hoạch theo phiên bản]
  Camera[Registry và quyền sử dụng] --> ROI[ROI và chất lượng quan sát]
  ROI --> Plan
  Plan --> View[Readiness và cảnh báo VMS giả lập]
  Plan --> Review[Kiểm tra sức chứa và pha]
  Review --> Gateway[Signal Safety Gateway]
  Gateway --> SUMO[Thí nghiệm SUMO cách ly]
  SUMO --> Logs[Nhật ký và kết quả ghép cặp]
  Logs --> Demo[Demo ngoại tuyến B2 và V2]
```

Sơ đồ thể hiện các thành phần và luồng dữ liệu. T83 chạy riêng bằng Python. Console T82 dùng GPS mô phỏng theo thao tác của người vận hành. Xem [sơ đồ kỹ thuật](docs/v2/architecture.md), [máy trạng thái và API](docs/v2/api.md), [thẻ dữ liệu và mô hình](docs/v2/validation.md). Kiểm tra INV-01 đến INV-06 thuộc phạm vi mô phỏng. Phần cứng ESP32 chỉ dành cho mô hình LED cách ly.

## Kết quả đã kiểm tra · Verified simulation evidence

[T105](docs/v2/task-reports/T105.md) ghi 840 dòng đánh giá B0–B6. Trong 9 nhóm chính, B3 và B4 cùng đạt 37,96 giây đến hiện trường. So với B3, B4 làm tăng trung bình P95 chờ nhánh từng lượt thêm 3,27 giây. Đây là mô phỏng SUMO, chưa có xác nhận thực địa.

Đợt trước T83 so sánh B0 chu kỳ cố định, B1 phản ứng, B2 ClearWay cũ, B3 điều phối sớm, B4 bổ sung chặn dòng vào và B5 bổ sung kiểm tra sẵn sàng cùng biên bất định. Tổng cộng 9 tình huống × 5 seed × 6 phương án. Thời gian trung bình đến hiện trường của B0 là 81,84 giây, B3 và B4 đều là 44,04 giây. B4 tăng hàng chờ nhánh cực đại trung bình thêm 4,22 xe so với B3. Khoảng tin cậy của B5 so với B0 bao gồm cả hai chiều thay đổi.

[Phương pháp và giới hạn](docs/v2/task-reports/T83.md) · [Kết quả từng lượt](docs/v2/task-reports/T83/runs.csv) · [Khoảng tin cậy ghép cặp](docs/v2/task-reports/T83/paired.csv) · [Nguồn camera](docs/v2/source_audit.md)

## Tài liệu và kiểm thử

Mở [Dispatch](http://127.0.0.1:3000/dispatch) → **OBSERVE → Source health** để xem trạng thái từng camera. Chọn **Check status** để đọc trạng thái đã ghi hoặc **Open offline replay** để xem bản phát lại khi nguồn bị chặn. [Báo cáo nguồn camera T88](docs/v2/camera-source-report.md)

Chạy `python -m ai.detection.traffic_yolo audit` để kiểm tra dữ liệu bốn lớp xe. [T89](docs/v2/task-reports/T89.md) giữ nguyên YOLO11s pretrained vì chưa có ảnh đủ điều kiện huấn luyện. Xem [quy trình gán nhãn](data/pilots/yolo_v2/DATASET_CARD.md) và [hướng dẫn chạy mô hình](models/T89-model-card.md).

Mở **Dashboard → Camera sources & frame preview** để xem vùng đường, chất lượng ảnh và lý do phân loại. [T90](docs/v2/task-reports/T90.md) giữ UNKNOWN khi thiếu bằng chứng. Trên replay, YOLO11s đã bỏ sót xe trong cả ba khung có nhãn. [Kết quả so sánh mô phỏng](models/T90-model-card.md) được ghi riêng.

[Đối chiếu T01–T86](docs/v2/completion-matrix.md) · [Hợp đồng V1/V2](docs/v2/contracts.md). Chạy `python scripts/check_progress.py` để kiểm tra bằng chứng đã lưu. Thêm `--strict` để báo lỗi khi còn mục chưa đạt hoặc bị chặn.

[Kế hoạch nghiên cứu T86](docs/v2/research-plan.md) · [Điều kiện quan sát thực địa và sổ rủi ro](docs/v2/field-pilot.md). Các thí nghiệm mới đang ở bước đề xuất. Chưa có nguồn camera hoặc pha đèn thực địa được duyệt.

Chạy `npm --prefix docs-site run dev` và mở [cổng tài liệu V2](http://localhost:3001/ClearWayAI/). Trước khi đề xuất phát hành, xem [checklist v0.2.0](docs/v2/release.md).

```bash
npm --prefix docs-site run build
npm --prefix apps/web test
npm --prefix apps/web run build
node docs-site/tests/check-build.mjs
python -X utf8 scripts/verify_markdown_links.py
python -X utf8 scripts/package_release.py --verify-only
```

[Phần cứng](hardware/README.md) · [Kiểu dùng chung](packages/shared/README.md) · [Công cụ](scripts/README.md) · [API](apps/api/README.md) · [Web](apps/web/README.md) · [Điều phối](controller/README.md) · [Mô phỏng](simulation/README.md) · [Dữ liệu](data/README.md) · [AI](ai/README.md) · [Mô hình](models/README.md) · [Kiểm thử](tests/README.md) · [Xử lý sự cố](docs/v2/operations.md)

## Tác giả và giấy phép

Nguyễn Tri Bão Thắng ([@NguyenTriBaoThang](https://github.com/NguyenTriBaoThang)), Khoa Công nghệ Thông tin, Trường Đại học Công nghệ TP.HCM (HUTECH). Mã nguồn dùng [MIT License](LICENSE). Quyền đối với tài sản thương hiệu thuộc tác giả. Dữ liệu bản đồ © OpenStreetMap contributors, ODbL 1.0. Xem [báo cáo MVP](docs/FINAL_RELEASE_REPORT.md) để tra cứu phiên bản cũ.
