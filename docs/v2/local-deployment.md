# Cài đặt cục bộ ClearWay AI

## Xem ngay không cần API

Ở thư mục gốc, chạy `npm run demo` rồi mở [trình phát](http://127.0.0.1:4174/). Cũng có thể mở [index.html](../../apps/web/public/demo/index.html) trực tiếp sau khi chép cả thư mục. Chọn **Phát** để xem hành trình 5 phút. Tiếng Việt là mặc định.

Để chuyển sang máy khác, dùng CPython 3.13 từ thư mục gốc để tạo và kiểm tra ZIP. Trên Linux thay `python` bằng `python3.13`.

```sh
python scripts/package_release.py --offline-demo
python scripts/package_release.py --offline-demo --verify-only
```

Tệp đầu ra là `dist/ClearWayAI-v0.2.0-offline.zip`. Giải nén toàn bộ, mở `index.html` bằng Chrome. ZIP chứa đúng sáu tệp trình phát, giấy phép, hướng dẫn và SHA256SUMS. Máy nhận chỉ cần trình duyệt. ZIP dùng dữ liệu SUMO, camera tổng hợp và LED giả lập của [T107](T107-operator.md). Thư viện huấn luyện, trọng số, cơ sở dữ liệu và thông tin xác thực không được đóng gói. Không dùng ZIP này để cài API.

## Môi trường cần có

| Thành phần | Điều kiện |
| --- | --- |
| API cục bộ | Windows x64 hoặc Linux x86-64 có CPython 3.13, pip, venv, quyền ghi thư mục dự án và hệ tệp hỗ trợ liên kết cứng. Một tiến trình cho mỗi thư mục chế độ. |
| Web tương tác | Node 22.6+ hoặc 24, pnpm 9.15.9, trình duyệt hỗ trợ WebGL 2. Giữ đầy đủ thư mục simulation/experiments khi build. |
| Tài nguyên | Máy kiểm thử có 4 CPU logic và RAM 11,9 GiB. Đây là cấu hình tham khảo. Chưa đo cấu hình tối thiểu. API dùng CPU, không yêu cầu GPU NVIDIA. |
| Mô phỏng nâng cao | Dựng lại thử nghiệm cần SUMO và netconvert trong PATH. Tệp khóa CPU chỉ cung cấp thư viện Python traci và sumolib. Dựng lại YOLO cần môi trường AI của [T89](task-reports/T89.md). |

Cần kết nối kho gói khi cài lần đầu. Không cần camera, tài khoản đám mây, Redis hay thiết bị ESP32. Chạy các lệnh từ thư mục gốc trên bản mã nguồn đầy đủ. Đảm bảo lệnh `python` trên Windows là CPython 3.13. Không cài đè môi trường huấn luyện. Lệnh install dùng `.venv-t108` và [khóa phiên bản CPU](../../requirements-runtime.lock), sau đó chạy pip check.

## Windows PowerShell

```powershell
python -m scripts.local_stack doctor
python -m scripts.local_stack install
$py = '.venv-t108/Scripts/python.exe'
& $py -m scripts.smoke_local_stack
& $py -m scripts.local_stack init --profile REPLAY
& $py -m scripts.local_stack serve --profile REPLAY
```

Ở cửa sổ thứ hai, kiểm tra rồi chạy giao diện.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/ready
$env:VITE_API_BASE_URL='http://127.0.0.1:8000'
npm.cmd exec --yes --package=pnpm@9.15.9 -- pnpm --filter "clearway-web..." install --frozen-lockfile
npm.cmd --prefix apps/web run build
npm.cmd --prefix apps/web run preview -- --host 127.0.0.1 --port 3000 --strictPort
```

## Linux

```bash
python3.13 -m scripts.local_stack doctor
python3.13 -m scripts.local_stack install
py=.venv-t108/bin/python
"$py" -m scripts.smoke_local_stack
"$py" -m scripts.local_stack init --profile REPLAY
"$py" -m scripts.local_stack serve --profile REPLAY
```

Trong cửa sổ thứ hai chạy các lệnh sau.

```bash
curl --fail http://127.0.0.1:8000/ready
export VITE_API_BASE_URL=http://127.0.0.1:8000
npm exec --yes --package=pnpm@9.15.9 -- pnpm --filter "clearway-web..." install --frozen-lockfile
npm --prefix apps/web run build
npm --prefix apps/web run preview -- --host 127.0.0.1 --port 3000 --strictPort
```

Mở [dashboard](http://127.0.0.1:3000/dashboard) hoặc [bản trình diễn](http://127.0.0.1:3000/demo/index.html). Dừng bằng Ctrl+C ở từng cửa sổ. Nếu đổi cổng API bằng `--port`, đặt lại VITE_API_BASE_URL và build lại web. Chỉ dùng trong phạm vi máy cục bộ. Xem [cảnh báo phụ thuộc và giới hạn 3D](task-reports/T106.md).

## Ba chế độ

| Giá trị của --profile | Phạm vi |
| --- | --- |
| REPLAY | Đọc ảnh chụp trạng thái đã lưu. Bản ghi `clearway-local-v1` có ba mốc tổng hợp để kiểm tra tải lại. |
| OBSERVE | Xem trạng thái và dữ liệu mẫu. Không cấp quyền đọc nguồn ngoài, shadow vẫn BLOCKED_EXTERNAL. |
| SIMULATION | Cho phép mô phỏng cô lập. Khi cần điều phối có ký, thêm `--operator` và nhập khóa demo cục bộ từ 32 byte tại lời nhắc ẩn. Nhập cùng khóa trong giao diện. |

Dừng API trước khi đổi chế độ. Bộ khởi chạy yêu cầu tên chế độ rõ ràng, bỏ qua .env, xóa quyền camera, khóa shadow và khóa điều phối kế thừa trong tiến trình con. Không đặt khóa trong dòng lệnh hoặc biến VITE. Chọn chế độ khác trên giao diện không cấp thêm quyền trên máy chủ. Không mở kết nối điều khiển công cộng.

## Dữ liệu và khôi phục

`init` và `serve` tự tạo cấu trúc SQLite phiên bản 1. Chạy lại không nhân bản dữ liệu mẫu. Mỗi chế độ có thư mục riêng trong `.clearway/profiles/`. `synthetic.sqlite3` lưu V1 và `dispatch.sqlite3` là nhật ký V2 có khóa độc quyền. Bộ sao lưu sau đây chỉ áp dụng cho dữ liệu mô phỏng V1. Phiên chạy trong RAM và nhật ký ký lệnh V2 không thuộc bản sao này.

Dùng Python trong môi trường mới. Ví dụ sau chạy trên cả hai hệ điều hành sau khi kích hoạt môi trường bằng `.venv-t108/Scripts/Activate.ps1` trong PowerShell hoặc `source .venv-t108/bin/activate` trong Bash.

```sh
python -m scripts.local_stack init --profile REPLAY
python -m scripts.local_stack backup --profile REPLAY .clearway/backups/replay-01.sqlite3
python -m scripts.local_stack restore --profile REPLAY --state .clearway/recovered-01 .clearway/backups/replay-01.sqlite3
python -m scripts.local_stack serve --profile REPLAY --state .clearway/recovered-01
```

Chỉ dùng bản sao tin cậy. Tên tệp và thư mục phục hồi phải mới. Khi máy chủ đã chạy, gọi [danh sách mô phỏng](http://127.0.0.1:8000/api/v1/simulations) để đối chiếu. Không ghi đè DB hiện hữu. Nếu sai phiên bản, sai chế độ hoặc DB hỏng, giữ nguyên dữ liệu cũ và khôi phục sang thư mục mới.

## Giám sát và mô hình

- `/health` kiểm tra tiến trình. `/ready` trả 503 khi thiếu nhật ký, DB lỗi, cấu hình mất cách ly hoặc nhịp giám sát gián đoạn từ 5 giây. Dùng trường checks để xác định thành phần.
- `/metrics` trả bộ đếm theo nhóm mã HTTP, tổng thời gian bằng giây và số yêu cầu của tiến trình hiện tại. Bộ đếm bắt đầu lại khi khởi động lại. Log sự kiện HTTP ở stdout dùng JSON với thời gian UTC, chế độ, mẫu đường dẫn, mã trả về và độ trễ. Không đưa header, query hay nội dung yêu cầu vào log này.
- Nếu xuất hiện `command_failed`, kiểm tra số phiên bản Python, quyền ghi, tệp khác chế độ, cổng bận và tiến trình đang giữ nhật ký. Không xóa DB để bỏ qua lỗi. Dùng `scripts.smoke_local_stack` để kiểm tra lại trong thư mục tạm.
- `doctor` cho biết CPU, dung lượng trống, Node, SUMO và thiết bị NVIDIA do nvidia-smi báo cáo. UNKNOWN có nghĩa là chưa xác định. Không dùng kết quả này để khẳng định CUDA hoạt động.
- `python -m scripts.local_stack model` kiểm tra kích thước và SHA-256 của YOLO11s theo [manifest](../../models/weights_manifest.json). Nếu chưa có tệp và cần suy luận, chạy `python -m scripts.local_stack model --download` trong môi trường mới. Chỉ tải từ nguồn đã đăng ký, chỉ công bố tệp sau kiểm tra. Tệp sai hash đã tồn tại được giữ nguyên để kiểm tra. Bản trình diễn ngoại tuyến không cần tải mô hình.
