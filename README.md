<p align="center"><img src="assets/branding/clearway-logo.jpg" alt="ClearWay AI" width="144"></p>

# ClearWay AI

**Điều phối xe ưu tiên trong mô phỏng giao thông.** ClearWay AI lập tuyến hai chặng, ước lượng thời gian đến từng nút, kiểm tra khả năng tiếp nhận xe và so sánh tác động lên các đường nhánh. Phiên bản V2 đang được đề xuất phát hành dưới tên **v0.2.0**.

[![CI](https://github.com/NguyenTriBaoThang/ClearWayAI/actions/workflows/ci.yml/badge.svg)](https://github.com/NguyenTriBaoThang/ClearWayAI/actions/workflows/ci.yml)
[Tiến độ V2](docs/v2/COMPLETION_MATRIX.md) · [Thay đổi](CHANGELOG.md) · [Giới hạn vận hành](docs/v2/safety.md) · [MIT](LICENSE)

**Cài đặt cục bộ T108** — [Hướng dẫn Windows và Linux](docs/v2/local-deployment.md) · [Kết quả kiểm tra](docs/v2/task-reports/T108.md). Chạy `npm run demo` để xem trực tiếp trên máy hoặc `python scripts/package_release.py --offline-demo` để tạo ZIP chạy không cần mạng.

**Trình diễn T107** — [Mở bản phát lại 3D](apps/web/public/demo/index.html) · [Video 5 phút](docs/v2/task-reports/T107/demo.mp4) · [Checklist vận hành](docs/v2/T107-operator.md) · [Báo cáo](docs/v2/task-reports/T107.md). Hệ thống dùng camera tổng hợp và bộ giả lập ESP32. Video dùng Git LFS.

**Kiểm thử hệ thống T106** — [Báo cáo, ảnh và số đo](docs/v2/task-reports/T106.md). Các hành trình mô phỏng trên trình duyệt đã qua. Phát hành **BLOCKED** do còn lỗi P0, hiệu năng 3D dưới ngưỡng và cảnh báo phụ thuộc.

**Đánh giá cuối T105** — [Kết quả so sánh B0–B6](docs/v2/task-reports/T105.md) trên cùng nhu cầu, tuyến và seed SUMO. Báo cáo tách riêng các ca đổi tuyến và giới hạn đối chiếu với dữ liệu thực địa.

**PPO có ràng buộc T104** — [Báo cáo, đường học và hướng dẫn chạy lại](docs/v2/task-reports/T104.md). Ba mô hình được huấn luyện trên CPU từ các nhánh SUMO đã kiểm tra. PPO bằng điểm T94 trên tám ca kiểm thử. Dự án giữ bộ tối ưu hiện tại.

**Quan sát thụ động T103** — [Xem trạng thái khi API đang chạy](http://127.0.0.1:8000/api/v2/shadow/status). Pilot thực địa đang `BLOCKED_EXTERNAL`. [Gói thử nghiệm](docs/v2/shadow-pilot.md) gồm hợp đồng số liệu camera, pha đèn và GPS đã giảm định danh, mẫu xin quyền và hướng dẫn diễn tập ngoại tuyến.

**Bảng camera T102** — Khi web và API đang chạy, mở [Bảng camera](http://127.0.0.1:3000/cameras), chọn bố cục 1, 4 hoặc 9 ô. Chọn clip mẫu rồi bật **Dùng số đo khối sáng T101 cho bản phát lại** để xem lịch sử trên dữ liệu tổng hợp. Các nguồn chưa cấp quyền chỉ có liên kết. [Hướng dẫn và kiểm thử](docs/v2/task-reports/T102.md).

**Quan sát camera T101** — Mở [Bản sao số 3D](http://127.0.0.1:3000/digital-twin), bật **Quan sát** rồi chọn **Lưới thử · Clip tổng hợp** và nhấn **Phát video**. Tắt **Mô phỏng** để xem riêng quỹ đạo màu tím trên lưới thử. Clip chưa có hiệu chỉnh thực địa. [Kết quả và giới hạn](docs/v2/task-reports/T101.md).

**Bản sao số TP.HCM T100** — Mở [Điện Biên Phủ 3D](http://127.0.0.1:3000/digital-twin), chọn **Trương Định** để xem đèn từng hướng theo thời gian SUMO hoặc **Theo xe ưu tiên** để xem cận cảnh. Chiều cao nhà và cảnh quan chỉ mang tính minh họa. [Ảnh, nguồn dữ liệu và kết quả đo](docs/v2/task-reports/T100.md).

**Thử cảnh báo khu vực T99** — Khi web và API đang chạy, mở [Cảnh báo theo khu vực](http://127.0.0.1:3000/advisories) rồi chọn **Thử nhận cảnh báo**. Bản tin tại VMS-B có hiệu lực 30 giây. Hãy thử **Cập nhật cảnh báo**, **Hủy cảnh báo** hoặc **Ngắt kết nối** rồi **Kết nối lại**. Đây là mô phỏng trong tab, không phát thông báo ra ngoài. [Ảnh và kiểm thử](docs/v2/task-reports/T99.md).

**Ngôn ngữ giao diện** — ClearWay AI mặc định dùng tiếng Việt. Chọn **EN** trên thanh đầu trang để xem giao diện tiếng Anh theo các hướng dẫn bên dưới. Chọn **VI** để quay lại tiếng Việt. Bạn cũng có thể đổi trong **Cài đặt và chẩn đoán** hoặc ngay khi xem demo ngoại tuyến. Trình duyệt ghi nhớ lựa chọn khi cho phép lưu dữ liệu.

**Khôi phục điều phối sau khi khởi động lại** — Lưu mã `disp-…` khi điều xe. Mở lại **Điều phối → Mô phỏng**, nhập khóa điều phối viên và chọn **Tiếp tục bằng mã nhiệm vụ**. Nếu đang di chuyển, chọn nút giao hiện tại và nhấn **Kiểm tra vị trí**. Với xe đang đón người, xác nhận lại điểm dừng. Nhật ký SQLite mặc định nằm tại `.clearway/dispatch.sqlite3` trong thư mục chạy API. Dùng một tiến trình API và giữ nguyên đường dẫn khi khởi động lại. Chỉ dùng dữ liệu mô phỏng. [Bảng kiểm tra lỗi T98](docs/v2/task-reports/T98.md).

Thử [điều phối 2–3 xe T97](docs/v2/task-reports/T97.md) tại **Dispatch → SIMULATION → Multi-vehicle arbitration**. Chọn hướng, mức ưu tiên và giới hạn chờ. Nhấn **Review schedule** để xem các đoạn đường dùng chung và thứ tự đề xuất. Chọn **Approve and run SUMO** trong 30 giây để xem độ trễ từng xe. Máy chạy API cần có `sumo` và `netconvert`. Kịch bản này dùng riêng nút A của mạng mô phỏng.

Thử [nhiệm vụ hai chặng T96](docs/v2/task-reports/T96.md) trong **Dispatch → SIMULATION**. Tạo nhiệm vụ mặc định, bắt đầu chặng một và chọn **Simulate scene arrival**. Thử **Simulate hospital unavailable**, chọn điểm tiếp nhận mô phỏng khác rồi nhấn **Confirm destination**. Nếu GPS đã cũ, chọn vị trí hiện trường và nhấn **Refresh stop position**. Chỉ **Confirm pickup** mới mở chặng hai. Bảng **Scene stop** hiển thị thời gian từng chặng và thời gian chờ xác nhận.

[T91](docs/v2/task-reports/T91.md) so sánh ba mô hình dự báo thời gian giải phóng theo phương án đèn trong SUMO. Xem [cách chạy và số liệu từng phương án](models/clearance/plan_v2/MODEL_CARD.md). Các nhiệm vụ Dispatch tiếp tục dùng mô hình T71.

Vào **Dispatch → OBSERVE → Clearance forecast** để đổi kịch bản, khoảng ETA, kế hoạch đèn và độ phủ mục tiêu. Chọn **Why this interval?** để xem từng thành phần. [T92](docs/v2/task-reports/T92.md) dùng dữ liệu SUMO độc lập với nhiệm vụ và camera.

Để thử [T93](docs/v2/task-reports/T93.md), vào **Dispatch → SIMULATION**, tạo nhiệm vụ mặc định rồi mở **Review reroute**. Chọn **Heavy traffic**, nhấn **Check position** hai lần trong 15 giây và so sánh khoảng ETA trước khi chọn **Approve reroute**. Nếu chọn **Road closed**, hệ thống đề xuất ngay khi tìm được đường khác.

> Tất cả kết quả bên dưới đến từ mô phỏng hoặc bản ghi có nhãn nguồn. Camera thực địa TP.HCM đang chờ cấp quyền. Hệ thống không điều khiển đèn giao thông công cộng.

## Chạy demo 5 phút

Có thể mở trực tiếp [apps/web/public/demo/index.html](apps/web/public/demo/index.html) sau khi tải đủ sáu tệp trong cùng thư mục. Không cần mạng, API, khóa hay cài SUMO. Nếu đã có Node.js, chạy từ thư mục gốc và mở [trình phát ngoại tuyến](http://127.0.0.1:4174/).

```bash
npm run demo
```

Chọn **Phát** hoặc chuyển tới **02:15** để đối chiếu màu đèn tại B. Hai khung dùng cùng seed 84 và cùng đồng hồ SUMO. Camera mẫu dùng đồng hồ riêng. [Kịch bản tiếng Việt và checklist](docs/v2/T84-operator.md) · [Kiểm thử gói ZIP](docs/v2/task-reports/T84.md)

![Bản ghi SUMO B2 và V2 tại giây 54,5, camera tổng hợp độc lập](docs/v2/task-reports/T84-pair.png)

## Khởi động ứng dụng tương tác

Dùng Python 3.11–3.13, Node.js 22.6+ hoặc 24 và pnpm 9. Các lệnh sau dùng PowerShell tại thư mục gốc. Dùng môi trường Python đã cài thư viện của dự án hoặc tạo mới như sau.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
pnpm install --frozen-lockfile
npm run dev:all
```

Mở [trang chủ](http://127.0.0.1:3000/), [kiểm tra API](http://127.0.0.1:8000/health) và [OpenAPI](http://127.0.0.1:8000/docs). Lệnh trên dùng hai cổng loopback 3000 và 8000. Ctrl+C dừng cả hai dịch vụ. Trên Linux hoặc macOS, thay dòng kích hoạt bằng `source .venv/bin/activate`.

| Mục tiêu | Mở | Điều kiện |
|---|---|---|
| Xem chuyến SUMO đã ghi | [3D Digital Twin](http://127.0.0.1:3000/digital-twin) | WebGL, dữ liệu T81 có sẵn |
| Xem nguồn và khung hình mẫu | [Dispatch](http://127.0.0.1:3000/dispatch) → OBSERVE | API cục bộ. REPLAY mở bản ghi độc lập |
| Điều phối đến hiện trường và bệnh viện | Dispatch → SIMULATION | Khóa demo từ môi trường API. [Hướng dẫn](docs/v2/operations.md) |
| Chạy và xem lại phiên giao thông | [Simulation](http://127.0.0.1:3000/simulation) | Dữ liệu nằm trong tiến trình API |
| So sánh hai lượt chạy mới | [Experiments](http://127.0.0.1:3000/experiments) | Cần `sumo` và `netconvert`. [Cách tái lập](simulation/README.md) |
| Xem lại quyết định chặn dòng vào và xả xe | [Experiments → Gate and drain replay](http://127.0.0.1:3000/experiments) | Chọn tình trạng lối ra, khoảng dự báo và seed để so sánh ba chính sách. [Báo cáo T94](docs/v2/task-reports/T94.md) |
| So sánh tác động chuyển hướng | [Experiments → Feeder and diversion replay](http://127.0.0.1:3000/experiments) | Chọn seed và tỷ lệ 0–100% để xem độ trễ toàn mạng và hàng chờ đường nhánh. [Báo cáo T95](docs/v2/task-reports/T95.md) |

Để chạy SIMULATION, dừng API, nhập khóa riêng tối thiểu 32 byte trong cùng cửa sổ PowerShell rồi khởi động lại. Nhập cùng khóa vào ô **Demo operator key**. Không lưu khóa trong Git hay biến `VITE_*`.

```powershell
$env:CLEARWAY_DEMO_OPERATOR_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Demo operator key" -AsSecureString)).Password
npm run dev:all
```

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

T83 so sánh B0 chu kỳ cố định, B1 phản ứng, B2 ClearWay cũ, B3 điều phối sớm, B4 bổ sung chặn dòng vào và B5 bổ sung kiểm tra sẵn sàng cùng biên bất định. Tổng cộng 9 tình huống × 5 seed × 6 phương án. Thời gian trung bình đến hiện trường của B0 là 81,84 giây, B3 và B4 đều là 44,04 giây. B4 tăng hàng chờ nhánh cực đại trung bình thêm 4,22 xe so với B3. Khoảng tin cậy của B5 so với B0 bao gồm cả hai chiều thay đổi.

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
python -X utf8 scripts/check_all.py
python -X utf8 scripts/package_release.py --verify-only
```

[API](apps/api/README.md) · [Web](apps/web/README.md) · [Điều phối](controller/README.md) · [Mô phỏng](simulation/README.md) · [Dữ liệu](data/README.md) · [AI](ai/README.md) · [Mô hình](models/README.md) · [Kiểm thử](tests/README.md) · [Xử lý sự cố](docs/v2/operations.md)

## Tác giả và giấy phép

Nguyễn Tri Bão Thắng ([@NguyenTriBaoThang](https://github.com/NguyenTriBaoThang)), Khoa Công nghệ Thông tin, Trường Đại học Công nghệ TP.HCM (HUTECH). Mã nguồn dùng [MIT License](LICENSE). Quyền đối với tài sản thương hiệu thuộc tác giả. Dữ liệu bản đồ © OpenStreetMap contributors, ODbL 1.0. Xem [báo cáo MVP](docs/FINAL_RELEASE_REPORT.md) để tra cứu phiên bản cũ.
