# T87 · Hợp đồng đọc dữ liệu V1 và V2

Phạm vi là bản chiếu dùng để đối chiếu lịch sử, quan sát và hồi quy. API, WebSocket, luồng VMS và tám schema cũ vẫn giữ định dạng hiện tại. Không gửi bản chiếu vào endpoint điều khiển. Không có quyền ghi, khóa điều phối, dữ liệu bệnh nhân hoặc lệnh đổi đèn trong kiểu dùng chung.

## Sử dụng

[Python](../../apps/api/src/compat.py) nhận bản ghi gốc đã qua xác thực của bộ phát và trả về một mô hình Pydantic. Với nguồn cũ, truyền thông tin còn thiếu từ khung bao bên ngoài. Dùng giờ UTC có múi giờ hoặc epoch giây cho timestamp_s. Không gán giờ máy nhận làm giờ quan sát. Ví dụ dưới đây dùng mẫu tổng hợp.

```python
from apps.api.src.compat import adapt

row = adapt(
    "Observation",
    {
        "source_id": "example-fixture",
        "mode": "DEMO_FIXTURE",
        "media_time_s": 1.0,
        "captured_at": None,
        "speed_kmh": 36.0,
        "queue_length_m": None,
    },
)
payload = row.model_dump(mode="json")
assert payload["speed_mps"] == 10 and payload["queue_m"] is None
```

[TypeScript](../../packages/shared/src/compat.ts) kiểm tra dữ liệu tại thời điểm nhận trước khi trả kiểu phân biệt bằng kind. Đối với gói dispatch, bộ gọi quản lý sequence theo từng kết nối và kiểm tra mission_id đã đăng ký.

```ts
import { readReviewRecord } from '@clearway/shared';

const record = readReviewRecord(payload, previousSequence);
if (record.kind === 'Observation') {
  const speed = record.speed_mps === null ? 'Unknown' : record.speed_mps + ' m/s';
}
```

## Quy ước cố định ở version 1

- Mọi bản ghi có version, kind, source, source_mode, timestamp_s và clock. Phân biệt unix, simulation và media. Không trừ hai mốc khác đồng hồ. Không làm mới thời gian hết hạn bằng thời gian nhận.
- Chỉ nhận DEMO_FIXTURE, SUMO_SIMULATED, OFFLINE_VIDEO, SIMULATION hoặc SIMULATOR_MOCK trong bản chiếu này. Lấy từ provenance, mode hoặc ngữ cảnh có nguồn. Khi thiếu hay xung đột thì từ chối. Chế độ hiển thị của bảng VMS V1 không phải nguồn dữ liệu. Giữ phiên phát lại tách biệt với quan sát thực địa.
- Tọa độ WGS84 dùng cặp có tên lat, lon, giới hạn ±90° và ±180°. GeoJSON LineString đầu vào dùng thứ tự kinh độ, vĩ độ. Kiểm tra biên không phát hiện mọi cặp đảo khi cả hai cùng nhỏ hơn 90°, vì vậy bộ định tuyến vẫn phải kiểm tra vùng phục vụ.
- Chỉ số thiếu dùng null. Không suy ra khoảng cách từ tên nút, nhận diện người từ ảnh hoặc suy ra tọa độ từ tên bệnh viện. Trường có hậu tố _s, _m và _mps lần lượt là giây, mét và mét/giây. Số đo phải hữu hạn và không âm. Bộ đếm nằm trong miền số nguyên an toàn JavaScript.

| kind | Đầu vào V1 | Đầu vào V2 | Phạm vi giữ lại |
| --- | --- | --- | --- |
| Mission | EmergencyMissionSchema hoặc thông tin nhiệm vụ REST | DispatchMissionV2 | Mã nhiệm vụ, xe và trạng thái gốc. ETA bệnh viện V1 nhân 60. V2 giữ điểm đi, hiện trường và bệnh viện tùy chọn. |
| Route | corridor_intersections của nhiệm vụ | RouteResultV2 và source_mode theo phiên | Tách intersection_ids khỏi edge_ids. Đường, mã phiên bản, khoảng cách và ETA có thể thiếu ở V1. |
| Observation | TrafficAnalyticsSchema | TrafficObservation | Độ dài hàng theo mét, km/h chia 3,6. occupancy_pct chia 100, occupancy_proxy giữ tỷ lệ 0–1. Hai phép đo có nguồn khác nhau. |
| SignalPlan | CorridorPlanResponse | Kế hoạch T72 | Trạng thái, mã nhiệm vụ và phiên bản tuyến khi có. Tách nút đang xét khỏi cạnh đường. Loại các trường lệnh. |
| Readiness | Trạng thái hành lang V1 | Kết quả T77 | V1 luôn UNKNOWN. READY cần valid_until lớn hơn as_of. Khi dùng lại phải kiểm tra thời hạn lần nữa. |
| Advisory | VMSBoardStatusResponse | Một sự kiện T76 kèm source, mode và as_of của feed | Vùng, thông điệp, số thứ tự và hạn nếu có. Xét cửa sổ từ valid_from đến trước expires_at. Không dùng sequence của từng bảng như thứ tự WebSocket. |
| Snapshot | TelemetrySnapshotSchema | Gói subscription T82 | Tóm tắt định danh và thời gian. Bản V1 không có thứ tự phát, giữ sim_time_s riêng. Không dùng V1 tiếp nối phiên V2. |

Với T82, gọi `adapt("Snapshot", packet, mission_id=subscribed_id, previous_sequence=previous)`. Mỗi kết nối nhận snapshot đầu ở sequence 1, sau đó plan hoặc mission tăng đúng một. So mission_id, mode, thời gian, nguồn của kế hoạch và revision với độ dài audit_trail. Khi sai, bỏ gói và đồng bộ lại bằng snapshot mới. Không thay thế quy tắc [bỏ revision cũ của trình duyệt](../../apps/web/src/features/dispatch/protocol.ts).

## Migration và hồi quy

1. Giữ consumer hiện tại đọc định dạng gốc. Chạy song song bản chiếu trên dữ liệu được phép, so đơn vị, thời gian và giá trị thiếu. Dữ liệu không đủ ngữ cảnh phải được ghi nhận là không chuyển được.
2. Chạy `npm --prefix packages/shared run build` và `python -m pytest -q --import-mode=importlib tests/test_compat_v2.py` với Node 22.6+ hoặc 24. [Kiểm thử Python](../../tests/test_compat_v2.py) gửi 14 bản ghi của hai thế hệ vào [bộ đọc TypeScript](../../packages/shared/tests/compat.mjs), gồm kết quả FastAPI thật trong TestClient.
3. Chỉ chuyển từng consumer sau khi kiểm chứng. Khi lỗi, dừng đọc bản chiếu, giữ đường đọc gốc và tạo lại subscription. Không cần migration cơ sở dữ liệu. Thay đổi phá vỡ hợp đồng cần phiên bản mới và cặp kiểm thử riêng. Không tự động nâng cấp tác vụ trước.

[Đối chiếu 86 yêu cầu](completion-matrix.md) · [Kết quả T87](task-reports/T87.md)
