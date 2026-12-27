<div align="center">

<p align="center">
  <img src="./assets/branding/clearway-logo.jpg" alt="Logo ClearWay AI" height="180" />
</p>

# ClearWay AI

<p align="center">
  <b>Mô phỏng điều phối xe ưu tiên qua nhiều nút giao tại TP.HCM</b><br/>
  <i>3D Digital Twin · Định tuyến GIS · Dự báo thời gian giải phóng · SUMO · Điều phối nhiều xe · ESP32 giả lập</i>
</p>

<p align="center">
  <a href="./docs/v2/overview.md">
    <img src="./assets/branding/technical-docs.svg" alt="Mở tài liệu kỹ thuật ClearWay AI" width="400" />
  </a>
</p>

<p align="center">
  <a href="https://github.com/NguyenTriBaoThang/ClearWayAI/actions/workflows/ci.yml"><img src="https://github.com/NguyenTriBaoThang/ClearWayAI/actions/workflows/ci.yml/badge.svg" alt="CI ClearWay AI" /></a>
  <a href="https://github.com/NguyenTriBaoThang/ClearWayAI"><img src="https://img.shields.io/badge/GitHub-NguyenTriBaoThang%2FClearWayAI-0f766e?logo=github" alt="Kho mã ClearWayAI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-15803d" alt="MIT" /></a>
  <a href="./docs/v2/task-reports/T110.md"><img src="https://img.shields.io/badge/Tests-929_Python_%2B_27_Web-15803d?logo=pytest" alt="Verified · 929 kiểm thử Python và 27 kiểm thử web" /></a>
  <a href="./docs/v2/RELEASE-NOTES.md"><img src="https://img.shields.io/badge/Release-BLOCKED-b45309" alt="Chưa đủ điều kiện phát hành thực địa" /></a>
  <br/>
  <img src="https://img.shields.io/badge/Python-3.13-3776ab?logo=python&amp;logoColor=white" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/FastAPI-0.162.0-009688?logo=fastapi&amp;logoColor=white" alt="FastAPI 0.162.0" />
  <img src="https://img.shields.io/badge/React-18.3-20232a?logo=react" alt="React 18.3" />
  <img src="https://img.shields.io/badge/Three.js-WebGL-111827?logo=threedotjs" alt="Three.js và WebGL" />
  <img src="https://img.shields.io/badge/SUMO-1.29.0-166534" alt="SUMO 1.29.0" />
</p>

<p align="center">
  <a href="./docs/v2/T107-operator.md"><strong>Chạy bản trình diễn ngoại tuyến</strong></a> ·
  <a href="./docs/v2/local-deployment.md"><strong>Cài đặt</strong></a> ·
  <a href="./docs/v2/dossier.md"><strong>Kiến trúc</strong></a> ·
  <a href="./docs/v2/api.md"><strong>API</strong></a> ·
  <a href="./docs/v2/task-reports/T105.md"><strong>Đánh giá hiệu năng</strong></a> ·
  <a href="./docs/v2/task-reports/T110.md"><strong>Báo cáo nghiệm thu</strong></a> ·
  <a href="./docs/v2/operations.md"><strong>English guide</strong></a>
</p>

<img src="./assets/branding/clearway-banner.jpg" alt="Minh họa hành lang ưu tiên đô thị của ClearWay AI" width="100%" />
<br/>
<sub>Ảnh minh họa thương hiệu. Số liệu đo trong SUMO nằm ở phần kết quả kiểm thử bên dưới.</sub>

</div>

---

## 📌 Tổng quan dự án

### Bài toán

Xe cấp cứu đến nút A khi đèn đã xanh, nhưng hàng xe ở nút B vẫn chắn đường ra. Nếu tiếp tục cho xe đi vào, hàng chờ có thể kéo dài ngược về A. Nếu giữ dòng rẽ quá lâu, người đi đường nhánh sẽ phải chờ thêm.

**Nên bắt đầu xả xe ở B khi nào, và có cần hoãn lượt rẽ ở A không?** ClearWay AI cho phép thử cả hai quyết định với cùng tuyến đường, nhu cầu giao thông và thời điểm xuất phát.

### Cách ClearWay AI xử lý

Hệ thống lập tuyến **điểm xuất phát → hiện trường → bệnh viện**, ước lượng thời gian xe tới từng nút và kiểm tra khoảng trống phía trước. Người điều phối có thể xem lý do đề xuất, xác nhận đón người và đổi nơi tiếp nhận. Sau mỗi lượt, hệ thống ghi riêng thời gian hai chặng, thời gian dừng đón và ảnh hưởng lên xe thường.

> **Phạm vi hiện tại** · Có thể chạy mô phỏng và xem lại bản ghi tại máy. Camera trong bản trình diễn dùng clip tổng hợp. Đèn LED dùng bộ giả lập ESP32. ClearWay AI chưa được nghiệm thu cho giao thông thực địa.

---

## 📸 Hình ảnh sản phẩm

Chọn ảnh để xem bản gốc. Các ảnh dưới đây được chụp trong những lần chạy thử có ghi nhận tại kho mã.

<table align="center" width="100%">
  <tr>
    <td align="center" width="33%">
      <a href="./docs/v2/task-reports/T100-overview.png"><img src="./docs/v2/task-reports/T100-overview.png" width="100%" alt="Bản đồ 3D hành lang Điện Biên Phủ" /></a>
      <br/><b>Hành lang Điện Biên Phủ</b>
    </td>
    <td align="center" width="33%">
      <a href="./docs/v2/task-reports/T107/pair.png"><img src="./docs/v2/task-reports/T107/pair.png" width="100%" alt="Hai phương án chạy trên cùng đồng hồ SUMO tại nút B" /></a>
      <br/><b>So sánh hai phương án</b>
    </td>
    <td align="center" width="33%">
      <a href="./docs/v2/task-reports/T97-arbitration.png"><img src="./docs/v2/task-reports/T97-arbitration.png" width="100%" alt="Thứ tự ưu tiên và thời gian chờ của ba xe tại nút A" /></a>
      <br/><b>Điều phối nhiều xe</b>
    </td>
  </tr>
  <tr>
    <td align="center" width="33%">
      <a href="./docs/v2/task-reports/T96-scene.png"><img src="./docs/v2/task-reports/T96-scene.png" width="100%" alt="Xác nhận điểm dừng và nơi tiếp nhận trong nhiệm vụ hai chặng" /></a>
      <br/><b>Dừng đón tại hiện trường</b>
    </td>
    <td align="center" width="33%">
      <a href="./docs/v2/task-reports/T102-wall.png"><img src="./docs/v2/task-reports/T102-wall.png" width="100%" alt="Bảng camera với nguồn phát lại và trạng thái quyền truy cập" /></a>
      <br/><b>Quan sát camera</b>
    </td>
    <td align="center" width="33%">
      <a href="./docs/v2/task-reports/T99-desktop.png"><img src="./docs/v2/task-reports/T99-desktop.png" width="100%" alt="Bản tin giao thông mô phỏng theo khu vực" /></a>
      <br/><b>Cảnh báo theo khu vực</b>
    </td>
  </tr>
</table>

---

## 🌟 Các chức năng chính

### 1. Bản sao số 3D và định tuyến GIS

- Trong [Bản sao số 3D](http://127.0.0.1:3000/digital-twin), chọn **TP.HCM · SUMO** để xem pha đèn, quỹ đạo xe và hình học tuyến Điện Biên Phủ. Thử dừng ở nút Trương Định theo [hướng dẫn bản sao số 3D hành lang TP.HCM](./docs/v2/task-reports/T100.md).
- [Bộ định tuyến GIS](./docs/v2/task-reports/T93.md) so sánh thời gian dự kiến đến nơi (ETA) khi đổi đường. Đồ thị định tuyến mẫu và hành lang 3D có phạm vi, mã cạnh và độ dài khác nhau.

### 2. Nhiệm vụ hai chặng và phục hồi

- Tại [Điều phối](http://127.0.0.1:3000/dispatch), tạo nhiệm vụ mô phỏng, kiểm tra vị trí, [xác nhận đón người hoặc thay bệnh viện](./docs/v2/task-reports/T96.md).
- Khi khởi động lại, dùng mã nhiệm vụ và xác minh vị trí trước khi tiếp tục. [Nhật ký SQLite](./docs/v2/task-reports/T98.md) lưu trạng thái cho mỗi cấu hình chạy.

### 3. Xả hạ lưu, kiểm soát dòng rẽ và an toàn

- [Bộ lập lịch xả hàng đợi và hoãn rẽ](./docs/v2/task-reports/T94.md) xét thời gian xe tới, hàng chờ và sức chứa đường ra trước khi đề xuất kéo dài pha xả hoặc hoãn rẽ.
- Signal Safety Gateway kiểm tra các ràng buộc an toàn INV-01 đến INV-06. [Trạng thái sẵn sàng (READY)](./docs/v2/task-reports/T77.md) chỉ có giá trị tại vị trí và thời điểm đã xét.

### 4. Phân xử nhiều xe ưu tiên

- [Kịch bản phân xử nhiều xe](./docs/v2/task-reports/T97.md) cho phép thử hai hoặc ba xe tại nút A. Xem các đoạn dùng chung, thứ tự phục vụ và thời gian chờ trước khi duyệt.
- Thử hủy yêu cầu hoặc đặt giới hạn chờ thấp để kiểm tra trường hợp không thể cấp lịch.

### 5. Camera, vùng quan sát và cảnh báo

- [Bảng camera](http://127.0.0.1:3000/cameras) hiển thị quyền truy cập, độ mới và vùng quan sát. Mở [bảng camera với clip tổng hợp](./docs/v2/task-reports/T102.md) để kiểm tra mà không cần nguồn trực tuyến.
- [Cảnh báo VMS và V2X](./docs/v2/task-reports/T99.md) có phạm vi, thời hạn và cơ chế hủy. Các bản tin chỉ hoạt động trong môi trường thử.

### 6. Thí nghiệm và phát lại

- Tại [Thí nghiệm](http://127.0.0.1:3000/experiments), so sánh phương án đèn hoặc thay đổi tỷ lệ xe tuân thủ [khuyến nghị chuyển hướng](./docs/v2/task-reports/T95.md).
- Trong bản trình diễn ngoại tuyến, tua tới **02:15**. Ở giây 54,5 của SUMO, đèn B bên phương án V1 vàng, bên phương án V2 xanh. [Bản ghi so sánh song song](./docs/v2/task-reports/T107.md) cho thấy cả lợi ích khi xe đến sớm và chi phí chờ ở nhánh.

---

## 🏛️ Kiến trúc hệ thống

[![Architecture diagram of nguyentribaothang/clearwayai](https://gitdiagram.com/nguyentribaothang/clearwayai/diagram.png)](https://gitdiagram.com/nguyentribaothang/clearwayai?utm_source=readme&utm_medium=picture)

```mermaid
flowchart TD
    subgraph Client["Giao diện cục bộ"]
        Web["React · Three.js"]
        Demo["Trình phát ngoại tuyến"]
    end
    subgraph Server["FastAPI"]
        API["REST và WebSocket"]
        Access["Chế độ chạy và quyền thao tác"]
        Camera["Kiểm tra quyền nguồn và độ mới"]
        Journal[("SQLite")]
    end
    subgraph Control["Điều phối mô phỏng"]
        Mission["Nhiệm vụ, GIS và ETA"]
        Plan["Xét lịch, sức chứa và xung đột"]
        Gate["Signal Safety Gateway"]
        Sim["SUMO và TraCI"]
    end
    Web <--> API
    API --> Access
    API --> Camera
    Access -->|SIMULATION| Mission
    Mission <--> Journal
    Mission --> Plan --> Gate --> Sim
    Sim --> Results["Nhật ký và kết quả"]
    Results --> API
    Results --> Export["Xuất bản ghi đã kiểm tra"] --> Demo
    Export --> LED["ESP32 giả lập"]
```

**OBSERVE** chỉ đọc dữ liệu được phép. **REPLAY** dùng đồng hồ của bản ghi. **SIMULATION** yêu cầu khóa điều phối cho thao tác ghi. Trình phát ngoại tuyến đọc tệp có sẵn và chạy độc lập với API. Xem [hồ sơ kỹ thuật](./docs/v2/dossier.md), [hợp đồng V1/V2](./docs/v2/contracts.md) và [quyết định tách nguồn thời gian](./docs/adr/0007-source-clocks.md).

---

## 💻 Công nghệ sử dụng

| Thành phần | Công nghệ | Vai trò |
| --- | --- | --- |
| Web | React 18.3, TypeScript, Vite 5 | Điều phối, bảng giám sát và chuyển giao diện VI/EN |
| GIS và 3D | OpenStreetMap, Proj4, Three.js, WebGL 2 | Chiếu tọa độ, dựng cảnh và phát lại quỹ đạo |
| API | Python 3.13, FastAPI, Pydantic, Uvicorn | Kiểm tra dữ liệu, xử lý lệnh và phát sự kiện |
| Trạng thái | SQLite, JSON, CSV | Phục hồi nhiệm vụ và lưu dữ liệu thí nghiệm |
| Mô phỏng | SUMO 1.29.0, netconvert, TraCI | Tạo mạng, chạy tình huống và ghi số đo |
| AI | YOLO11s, scikit-learn, XGBoost, GRU, PPO | Nhận dạng, dự báo và đánh giá phương án |
| Kiểm thử | pytest, Node.js, Playwright, axe-core | Hồi quy, hành trình trên trình duyệt và khả năng tiếp cận |

Phiên bản cài đặt nằm trong [khóa Python cho CPU](./requirements-runtime.lock), [phụ thuộc nghiên cứu](./requirements.txt) và [khóa pnpm](./pnpm-lock.yaml).

---

## 🤖 Quy trình AI và học máy

```mermaid
flowchart LR
    subgraph Perception["Quan sát"]
        Clip["Clip được phép"] --> ROI["Vùng quan sát và chất lượng ảnh"]
        ROI --> YOLO["YOLO11s"]
        YOLO --> State["Ước lượng mật độ hoặc UNKNOWN"]
    end
    subgraph Research["Nghiên cứu trên SUMO"]
        Cases["Kịch bản và seed"] --> Labels["Nhãn thời gian giải phóng"]
        Labels --> Models["Công thức, XGBoost và GRU"]
        Models --> Eval["Đánh giá trên tập giữ riêng"]
        Cases --> Branches["Nhánh hành động đã kiểm tra"]
        Branches --> PPO["PPO có ràng buộc"] --> Eval
    end
```

### Trạng thái mô hình và dữ liệu

| Mô hình | Báo cáo chi tiết | Cách sử dụng |
| --- | --- | --- |
| YOLO11s | [Thẻ mô hình kiểm định nguồn](./models/T89-model-card.md) và [thẻ mô hình đánh giá nhận dạng](./models/T90-model-card.md) | Dùng trọng số huấn luyện sẵn. Chưa có ảnh đủ điều kiện để huấn luyện bổ sung trên tập địa phương. |
| Dự báo giải phóng hàng đợi | [Báo cáo mô hình dự báo cơ sở](./docs/v2/task-reports/T71.md) và [thẻ mô hình so sánh đa phương án](./models/clearance/plan_v2/MODEL_CARD.md) | Điều phối giữ mô hình cơ sở. Báo cáo đa phương án so sánh bốn cấu hình đèn trên 56 kịch bản SUMO. |
| Khoảng tin cậy dự báo | [Báo cáo hiệu chỉnh khoảng dự báo](./docs/v2/task-reports/T92.md) | Hiệu chỉnh riêng theo phương án. Từ chối dự báo khi dữ liệu hoặc điều kiện áp dụng không phù hợp. |
| PPO có ràng buộc | [Báo cáo huấn luyện và đánh giá PPO](./docs/v2/task-reports/T104.md) | PPO và bộ tối ưu quy tắc có cùng chi phí trên 8 ca kiểm thử, nên dự án giữ bộ tối ưu quy tắc. |

Trong bản trình diễn ngoại tuyến, YOLO11s không phát hiện xe trên 12 khung tổng hợp. Ba nhãn thủ công `FREE` được hiển thị riêng. Kết quả tự động giữ `UNKNOWN` và không điều khiển pha đèn.

[Thẻ tập ảnh](./data/pilots/yolo_v2/DATASET_CARD.md) · [Đăng ký trọng số](./models/weights_manifest.json) · [Huấn luyện, xuất mô hình và tái lập](./docs/v2/reproduction.md)

---

## 🚦 Trạng thái kiểm thử và kết quả đo

### Báo cáo nghiệm thu cục bộ (phiên bản đề xuất v0.2.0)

| Hạng mục | Phạm vi | Kết quả | Bằng chứng |
| --- | --- | --- | --- |
| Python | Hồi quy toàn dự án, chạy riêng sau cài đặt | **PASS** · 929/929, 7 cảnh báo | [Dữ liệu nghiệm thu chi tiết](./docs/v2/task-reports/T110/acceptance.json) |
| Web | Kiểm thử Node, build TypeScript và Vite | **PASS** · 27/27 | [Biên bản nghiệm thu](./docs/v2/task-reports/T110.md) |
| Trình duyệt | Ba xe, đổi tuyến, đón người, đổi viện, phục hồi, hủy | **PASS** · lượt thứ ba | [Hành trình Chrome](./docs/v2/task-reports/T110/journey.json) |
| Cài đặt CPU | Windows, ba chế độ, sao lưu và khôi phục | **PASS** khi chạy lại | [Các bước tái lập](./docs/v2/task-reports/T110/reproduce.md) |
| Cổng tài liệu | 14 trang V2, tìm kiếm và hiển thị trên điện thoại | **PASS** | [Ảnh cổng tài liệu](./docs/v2/task-reports/T109-portal.png) |
| Hiệu năng 3D | Dashboard 1440 × 900, mục tiêu tối thiểu 55 FPS | **FAIL** · 14,59 FPS ở lượt kiểm thử trình duyệt thành công | [Số đo trình duyệt](./docs/v2/task-reports/T110/browser.json) |
| Tích hợp thực địa | Camera TP.HCM, ESP32 vật lý và thí điểm | **BLOCKED_EXTERNAL** | [Hạng mục chờ xác nhận](./docs/v2/task-reports/T110/review.json) |

Các số trên thuộc đợt nghiệm thu cục bộ của phiên bản đề xuất v0.2.0. [Lịch sử chạy thử](./docs/v2/task-reports/T110/attempts.json) giữ cả 9 lỗi của lượt hồi quy đầu và hai lượt kiểm thử trình duyệt chưa hoàn tất.

### So sánh các chính sách điều khiển B0–B6 trong SUMO

[Báo cáo đánh giá chuẩn B0–B6](./docs/v2/task-reports/T105.md) ghi **840 dòng đánh giá** từ 12 tình huống × 10 seed × 7 chính sách. Một số phương án tạo cùng lịch, nên chỉ có 372 kết quả mô phỏng riêng trong 120 khối ghép cặp. Bảng dưới lấy trung bình từ [90 dòng của mỗi chính sách](./docs/v2/task-reports/T105/runs.csv) trong 9 nhóm chính.

| Chính sách | Đến hiện trường (giây) | Từ sau đón đến viện (giây) | P95 chờ nhánh (giây) |
| --- | ---: | ---: | ---: |
| B0 · Chu kỳ cố định | 81,40 | 105,10 | 27,86 |
| B1 · Phản ứng khi phát hiện xe | 75,04 | 100,58 | 27,86 |
| B2 · ClearWay V1 | 68,99 | 95,75 | 27,86 |
| B3 · Xả sớm theo ETA | 37,96 | 72,33 | 27,86 |
| B4 · Xả sớm và hoãn rẽ | 37,96 | 72,33 | 31,12 |
| B5 · Kiểm tra sẵn sàng và biên ETA | 73,70 | 99,73 | 30,46 |
| B6 · PPO có ràng buộc | 74,59 | 99,95 | 27,86 |

**B3 và B4 cùng đạt trung bình 37,96 giây đến hiện trường.** B4 làm tăng thời gian chờ nhánh thêm **3,27 giây** so với B3. Cột cuối lấy trung bình P95 từng lượt. Chênh lệch được tính trên các cặp trước khi làm tròn. Kết quả chỉ áp dụng cho kịch bản mô phỏng đã đo.

[Bảng tổng hợp](./docs/v2/task-reports/T105/summary.csv) · [Khoảng tin cậy ghép cặp](./docs/v2/task-reports/T105/paired.csv) · [Đối chiếu đợt đánh giá trước](./docs/v2/task-reports/T83.md)

---

## 🚀 Hướng dẫn chạy nhanh

### Cách A · Chạy bản trình diễn ngoại tuyến (không cần backend)

Mở trực tiếp [`apps/web/public/demo/index.html`](./apps/web/public/demo/index.html) trên máy sau khi tải đủ sáu tệp trong cùng thư mục. Cách này chỉ cần trình duyệt. Nếu đã cài Node.js, bạn cũng có thể chạy từ thư mục gốc.

```bash
npm run demo
```

Mở [trình phát tại cổng 4174](http://127.0.0.1:4174/), chọn **VI** hoặc **EN** rồi bấm **Phát**. Xem [kịch bản hướng dẫn vận hành](./docs/v2/T107-operator.md) hoặc [video MP4 qua Git LFS](./docs/v2/task-reports/T107/demo.mp4).

Để chuyển bản trình diễn sang máy khác, tạo gói ZIP và kiểm tra nội dung trước khi sao chép.

```bash
python -X utf8 scripts/package_release.py --offline-demo
python -X utf8 scripts/package_release.py --offline-demo --verify-only
```

Giải nén toàn bộ `dist/ClearWayAI-v0.2.0-offline.zip` rồi mở `index.html`. Gói này chỉ chứa trình phát, bản ghi và tài liệu đi kèm.

### Cách B · Chạy ứng dụng tương tác trên Windows

**Yêu cầu** · Python 3.13, Node.js 22.6+ hoặc 24, pnpm 9.15.9 và trình duyệt có WebGL 2. Cần kết nối kho gói khi cài lần đầu. Các thí nghiệm chạy mới cần thêm `sumo` và `netconvert` trong `PATH`.

#### 1. Cài API và mở chế độ REPLAY

Chạy trong PowerShell tại thư mục gốc. Bộ cài tạo môi trường riêng `.venv-t108`.

```powershell
python -m scripts.local_stack doctor
python -m scripts.local_stack install
$py = '.venv-t108/Scripts/python.exe'
& $py -m scripts.smoke_local_stack
& $py -m scripts.local_stack init --profile REPLAY
& $py -m scripts.local_stack serve --profile REPLAY
```

#### 2. Mở giao diện web

Giữ cửa sổ API đang chạy. Mở PowerShell thứ hai tại thư mục gốc.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/ready
$env:VITE_API_BASE_URL='http://127.0.0.1:8000'
npm.cmd exec --yes --package=pnpm@9.15.9 -- pnpm --filter "clearway-web..." install --frozen-lockfile
npm.cmd --prefix apps/web run build
npm.cmd --prefix apps/web run preview -- --host 127.0.0.1 --port 3000 --strictPort
```

Mở [ứng dụng](http://127.0.0.1:3000/) hoặc [OpenAPI](http://127.0.0.1:8000/docs). Giao diện mặc định tiếng Việt. Để thử lệnh điều phối, chuyển sang SIMULATION theo [hướng dẫn cấu hình, khóa phiên và sao lưu](./docs/v2/local-deployment.md).

#### 3. Kiểm tra mã và hồ sơ nghiệm thu

Dùng [môi trường phát triển](./docs/v2/operations.md) có đủ phụ thuộc kiểm thử. Các lệnh Python dưới đây kiểm tra tài liệu và tính toàn vẹn của hồ sơ đã lưu.

```bash
npm --prefix apps/web test
npm --prefix docs-site run build
node docs-site/tests/check-build.mjs
python -X utf8 scripts/verify_markdown_links.py
python -m scripts.final_acceptance
python -X utf8 scripts/package_release.py --verify-only
```

Chạy `npm --prefix docs-site run dev` để mở [cổng tài liệu](http://localhost:3001/ClearWayAI/). Xem [hướng dẫn tái lập kiểm thử](./docs/v2/task-reports/T110/reproduce.md) để chạy lại toàn bộ pytest và E2E. Lệnh `python -m scripts.final_acceptance --strict` trả mã 1 khi điều kiện phát hành chưa đạt.

---

## 📁 Cấu trúc kho mã

```text
ClearWayAI/
├── ai/                  Nhận dạng, hiệu chỉnh, dự báo và học tăng cường
├── apps/
│   ├── api/             FastAPI, WebSocket và trạng thái cục bộ
│   └── web/             Giao diện React, Three.js và trình phát ngoại tuyến
├── assets/              Nhận diện thương hiệu và ảnh tham chiếu
├── controller/          Nhiệm vụ, định tuyến, lịch, an toàn và VMS
├── data/                Nguồn dữ liệu, nhãn và quy trình xét quyền
├── docs/
│   ├── adr/             Các quyết định kiến trúc
│   └── v2/              Hướng dẫn, bằng chứng và biên bản nghiệm thu
├── docs-site/           Cổng tài liệu React và Vite
├── hardware/            Firmware và tài liệu sa bàn ESP32
├── models/              Thẻ mô hình, đăng ký trọng số và kết quả đánh giá
├── notebooks/           Tài liệu nghiên cứu
├── packages/shared/     Kiểu dữ liệu TypeScript dùng chung
├── scripts/             Cài đặt, kiểm tra và đóng gói
├── simulation/          Mạng SUMO, TraCI, đối chứng và thí nghiệm
├── tests/               Kiểm thử tự động
└── release_manifest.json    Danh sách tệp, mã băm và quyết định phát hành
```

---

## ⚠️ Giới hạn hiện tại

[Biên bản nghiệm thu](./docs/v2/task-reports/T110.md) ghi hai quyết định độc lập. Phiên bản **v0.2.0** đang ở trạng thái đề xuất.

- **`PRODUCT_RELEASE_READY = false`** · Dashboard chưa đạt ngân sách dựng hình. Còn hai cảnh báo phụ thuộc mức cao từ [đợt kiểm tra bảo mật phụ thuộc](./docs/v2/task-reports/T106.md), việc duyệt giao diện và ký nhận độc lập. Linux chưa được kiểm tra cài mới đầy đủ.
- **`LIVE_INTEGRATION_READY = false`** · Chưa đủ quyền camera TP.HCM, dữ liệu huấn luyện thực địa và bằng chứng thí điểm. [ESP32](./hardware/README.md) mới được kiểm tra bằng bộ giả lập trong bản trình diễn.
- **Dữ liệu minh họa** · Khoảng cách trên sơ đồ trình diễn đã được nén. Không dùng thời gian SUMO để xác nhận ETA đường thật, hoặc dùng nhãn tay của clip thay cho kết quả mô hình.

---

## 🗺️ Lộ trình phát triển

### Đã kiểm tra tại máy

- Điều phối hai chặng, phân xử nhiều xe, phục hồi trạng thái và xem lý do đề xuất.
- Phát lại 3D, thử cảnh báo, so sánh B0–B6 và đóng gói bản trình diễn ngoại tuyến.

### Ưu tiên trước khi phát hành

- Nhóm web tối ưu khung hình, giảm số lệnh vẽ, xử lý phụ thuộc và đo lại trên cùng cấu hình.
- Nhóm vận hành kiểm tra khởi động nguội, cài Linux và khôi phục dữ liệu. Người duyệt độc lập kiểm tra gói trình diễn.

### Cần quyền và thiết bị

- Xác nhận quyền theo từng nguồn, đánh giá mô hình bằng dữ liệu tách riêng và thực hiện [thí điểm chỉ quan sát](./docs/v2/shadow-pilot.md).
- Đối chiếu đèn, mất tín hiệu và cơ chế phục hồi trên sa bàn LED cách ly.

[Ma trận tiến độ phát triển](./docs/v2/COMPLETION_MATRIX.md) · [Bảng đối chiếu hạng mục ban đầu](./docs/v2/completion-matrix.md) · [Phân công rà soát](./docs/v2/task-reports/T110/review.json) · [Changelog](./CHANGELOG.md)

---

## 📚 Mục lục tài liệu kỹ thuật

| Chủ đề | Tài liệu |
| --- | --- |
| Người dùng | [Tổng quan](./docs/v2/overview.md) · [Hướng dẫn và FAQ](./docs/v2/user-guide.md) · [Cổng tài liệu](./docs-site/README.md) |
| Kiến trúc | [Kiến trúc V2](./docs/v2/architecture.md) · [Quyết định thiết kế](./docs/adr/README.md) · [An toàn](./docs/v2/safety.md) |
| Ứng dụng | [Web](./apps/web/README.md) · [Backend](./apps/api/README.md) · [API và vòng đời nhiệm vụ](./docs/v2/api.md) · [Kiểu dùng chung](./packages/shared/README.md) |
| Điều phối | [Controller](./controller/README.md) · [Mô phỏng](./simulation/README.md) · [Sa bàn](./hardware/README.md) |
| AI và dữ liệu | [AI](./ai/README.md) · [Dữ liệu](./data/README.md) · [Mô hình](./models/README.md) · [Quyền camera](./docs/v2/camera-source-report.md) |
| Kiểm tra | [Bộ kiểm thử](./tests/README.md) · [Công cụ](./scripts/README.md) · [Dữ liệu và đánh giá](./docs/v2/validation.md) |
| Bàn giao | [Ghi chú nghiệm thu](./docs/v2/RELEASE-NOTES.md) · [Điều kiện phát hành](./docs/v2/readiness.md) · [Manifest](./release_manifest.json) |

---

## 🤝 Đóng góp, bảo mật và giấy phép

- Xem [hướng dẫn đóng góp](./CONTRIBUTING.md) và [quy tắc ứng xử](./CODE_OF_CONDUCT.md) trước khi gửi thay đổi.
- Báo lỗi bảo mật theo [SECURITY.md](./SECURITY.md). Không đưa khóa phiên, hình ảnh chưa cấp quyền hoặc vị trí bệnh nhân vào kho mã.
- Mã nguồn sử dụng [giấy phép MIT](./LICENSE). Dữ liệu bản đồ © OpenStreetMap contributors, ODbL 1.0. Xem [ghi công tài sản](./assets/README.md) và [điều kiện sử dụng dữ liệu, mô hình](./docs/v2/readiness.md).

**Nguyễn Tri Bão Thắng** · [@NguyenTriBaoThang](https://github.com/NguyenTriBaoThang) · Khoa Công nghệ Thông tin, Trường Đại học Công nghệ TP.HCM (HUTECH)
