# Chạy lại kiểm tra nghiệm thu

Các lệnh PowerShell chạy từ gốc kho mã. Chọn thư mục trống mới cho mỗi đợt đo. Cần Python 3.13, Node, Chrome và môi trường phát triển `.venv` có SUMO 1.29.0, netconvert, Playwright cho Node và axe-core. Đặt NODE_PATH tới các thư mục chứa Playwright và axe-core. Khi chạy lại, chỉ thu thập nếu có đủ các tệp bằng chứng của chính đợt đó. Dừng khi thiết lập môi trường thất bại. Giữ nguyên báo cáo JUnit kể cả khi có ca lỗi.

## Môi trường và cài mới

```powershell
$q = Join-Path (Get-Location) '.clearway/t110'
New-Item -ItemType Directory -Force $q | Out-Null
$env:SUMO_HOME=(Resolve-Path .venv/Lib/site-packages/sumo).Path
$env:PATH="$env:SUMO_HOME/bin;$env:PATH"
$env:V2_CAMERA_INGESTION_ENABLED='false'
$env:CAMERA_GRANTS_FILE=''
$env:CLEARWAY_SHADOW_APPROVAL_FILE=''
$env:CLEARWAY_SHADOW_OPERATOR_KEY=''
$env:CLEARWAY_DEMO_OPERATOR_KEY=''
$env:SIMULATION_ONLY='true'
$env:SAFETY_MODE='SIMULATION'
$env:PYTHONUTF8='1'
$env:YOLO_OFFLINE='true'
$env:HF_HUB_OFFLINE='1'
$env:YOLO_AUTOINSTALL='false'
$env:OMP_NUM_THREADS='1'
$env:OPENBLAS_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
$env:VITE_API_BASE_URL='http://127.0.0.1:8000'
$env:QA_PYTHON=(Resolve-Path .venv/Scripts/python.exe).Path
python -m venv "$q/.venv"
$py="$q/.venv/Scripts/python.exe"
& $py -m pip install --disable-pip-version-check --only-binary=:all: --no-deps -r requirements-runtime.lock > "$q/pip.txt"
& $py -m pip check
& $py -m scripts.smoke_local_stack > "$q/smoke.txt"
```

## Test, bản ghi và số liệu

```powershell
.venv/Scripts/python.exe -m pytest -o addopts= -q --import-mode=importlib --tb=short --disable-warnings --junitxml=.clearway/t110/regression.xml tests apps/api/tests > "$q/regression.txt"
Copy-Item -LiteralPath "$q/regression.xml" -Destination "$q/initial.xml"
Copy-Item -LiteralPath "$q/regression.txt" -Destination "$q/initial.txt"
python -X utf8 scripts/package_release.py --offline-demo
python -X utf8 scripts/package_release.py --offline-demo --verify-only
python -m zipfile -e dist/ClearWayAI-v0.2.0-offline.zip "$q/player"
$env:DEMO_OFFLINE="$q/player/index.html"
node apps/web/tests/operator-demo.mjs > "$q/player.txt"
Copy-Item -LiteralPath docs/v2/task-reports/T105 -Destination "$q/benchmark" -Recurse
.venv/Scripts/python.exe -m simulation.experiments.final_benchmark --report-only --output "$q/benchmark" > "$q/bench.txt"
```

Khi chạy lại pytest, dùng nguyên lệnh và giữ bản JUnit đầu tách biệt trước khi ghi kết quả mới. Lần đầu T110 có 9 lỗi. [Nhật ký các lượt](attempts.json) giữ tên ca lỗi và số đo trình duyệt. Các tệp gốc chứa đường dẫn cục bộ để ngoài Git.

## Giao diện cài mới và E2E

Tạo bản sao từ các tệp Git của ứng viên để pnpm không dùng lại node_modules của cây làm việc. Trong lần chạy T110, bản sao nằm ở thư mục tạm, toàn bộ tệp được sao chép từ danh sách `git ls-files -z`. Kiểm tra không có khóa hay dữ liệu riêng trong danh sách. Đặt `$tmp` trỏ tới bản sao mới. E2E dùng API phát triển, tệp SQLite tạm, đầu vào tổng hợp và cổng loopback 3000, 8000. Tách E2E khỏi phép thử môi trường CPU tối thiểu.

```powershell
Push-Location -LiteralPath $tmp
npm.cmd exec --yes --package=pnpm@9.15.9 -- pnpm install --frozen-lockfile > "$q/pnpm.txt"
npm.cmd --prefix packages/shared run build
npm.cmd --prefix apps/web run build
npm.cmd --prefix docs-site run build
npm.cmd --prefix apps/web test > "$q/web.txt"
node docs-site/tests/check-build.mjs
node docs-site/tests/portal.mjs
$env:PATH="$(Split-Path $env:QA_PYTHON);$env:PATH"
node apps/web/tests/traffic-routing.mjs --qa > "$q/journey.txt"
Pop-Location
```

## Kiểm tra quyết định

Chạy `python -X utf8 scripts/system_qa.py --secrets --output .clearway/t110` để rà các mẫu bí mật. Đối chiếu SHA-256 của video Git LFS với `docs/v2/task-reports/T107/capture.json`. Chạy `git diff --stat 649aeda -- pnpm-lock.yaml package.json apps/web/package.json docs-site/package.json packages/shared/package.json` để đối chiếu phiên bản với T106.

Đối chiếu [phiếu duyệt](review.json) với kết quả cài đặt, tài liệu và hạng mục cần người duyệt. Lệnh `--collect` ghi lại hồ sơ T110 trong kho. Chỉ chạy lệnh này khi đánh giá phiên bản mới. Mặc định, công cụ kiểm tra hồ sơ có sẵn. `--strict` trả mã 1 khi điều kiện phát hành sản phẩm chưa đạt.

```powershell
.venv/Scripts/python.exe -m scripts.final_acceptance --collect $q --browser-dir "$tmp/.clearway/t106"
python -m scripts.final_acceptance
python -m scripts.final_acceptance --strict
python -X utf8 scripts/package_release.py --create-archive --archive-output .clearway/t110/review.zip
python -X utf8 scripts/package_release.py --verify-only
python -X utf8 scripts/verify_markdown_links.py
git diff --check
```

Đối chiếu hash trong manifest sau khi thay đổi báo cáo. Giữ riêng ZIP hồ sơ duyệt và ZIP có thể phát. Không công bố báo cáo thô chứa đường dẫn máy, nhật ký khóa phiên hay ảnh chưa duyệt.
