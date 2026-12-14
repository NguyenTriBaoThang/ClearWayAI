# T103 · Gói quan sát thụ động

**BLOCKED_EXTERNAL · NO_GO · 14/12/2026.** Chưa có hồ sơ cấp quyền nguồn, chữ ký vận hành hoặc biên bản đánh giá độc lập. Mẫu dưới đây chưa gửi đi. Chỉ diễn tập cục bộ với [dữ liệu giả](../../data/pilots/shadow_v1/samples.json). Xem [điều kiện thực địa và sổ rủi ro T86](field-pilot.md).

## Mẫu đề nghị cấp quyền đọc

> Kính gửi [đơn vị quản lý nguồn] và [đầu mối bảo vệ dữ liệu],
>
> Nhóm [đơn vị] đề nghị đối chiếu độ mới, tỷ lệ thiếu mẫu và độ nhất quán theo thời gian tại [khu vực, hướng, mã nút] trong khoảng [bắt đầu, kết thúc, múi giờ]. Người vận hành [mã, liên hệ] và người đánh giá độc lập [mã, liên hệ] sẽ giám sát phiên.
>
> Xin xác nhận từng nguồn và phạm vi được phép trong bảng dưới đây. Đề nghị cấp riêng điểm đọc HTTPS, mã tham chiếu văn bản, địa chỉ IP được duyệt, giới hạn lấy mẫu, hạn quyền và đầu mối dừng khẩn. Xin chuyển thông tin xác thực qua kênh bí mật của đơn vị.
>
> Dữ liệu được xử lý tại [máy, nơi xử lý, người được xem]. Ứng dụng chỉ đọc số liệu tổng hợp, không nhận ảnh gốc hay danh tính bệnh nhân. Phiên không tác động đến đèn, bảng điện tử hoặc phương tiện. Chỉ xuất [chỉ số tổng hợp được duyệt] cho [người nhận] đến [hạn xóa]. Mọi mục đích khác cần đề nghị mới.
>
> Quyết định cho từng nguồn [đồng ý / từ chối], điều kiện bổ sung [___], người có thẩm quyền [___], ngày ký [___], cách thu hồi [___].

| Nguồn xin đọc | Mã nguồn và phạm vi cần xác nhận | Số liệu trong mỗi mẫu |
| --- | --- | --- |
| Camera | [mã, ROI đã hiệu chỉnh, chiều đường] | Số xe và tỷ lệ chiếm dụng từ 0 đến 1 do đối tác tổng hợp |
| Pha đèn | [mã nút, chuyển động, chương trình] | Mã chương trình và chỉ thị thực tế từ nguồn pha |
| GPS được phép | [đơn vị quản lý xe, căn cứ cấp quyền, bí danh thay theo phiên] | Mã cạnh, quãng đường trên cạnh theo mét, tốc độ m/s sau khi đối tác ghép bản đồ |

## Checklist chia sẻ dữ liệu

- [ ] Chủ nguồn xác nhận bằng văn bản từng trường, mục đích, mã phạm vi, nơi xử lý, người xem, thời hạn và quyền thu hồi. Loại bỏ nguồn chưa được duyệt.
- [ ] Đối chiếu hướng, ROI, ánh xạ pha, phiên bản đồ thị, sai lệch đồng hồ cho phép, ngưỡng mẫu cũ, chu kỳ đọc và ngưỡng thiếu mẫu buộc dừng. Không suy pha từ ảnh.
- [ ] Chủ xe hoặc đơn vị có thẩm quyền xác nhận phạm vi GPS. Giữ bảng ánh xạ bí danh ở phía đối tác. Không đưa biển số, họ tên, hồ sơ y tế, tọa độ thô hay ảnh vào bất kỳ trường nào. Dữ liệu đã giảm định danh vẫn cần hạn chế truy cập.
- [ ] Duyệt nơi đặt khóa, quyền đọc tệp, danh sách đích mạng, máy vận hành, nhật ký máy chủ, sao lưu và quy trình xử lý sự cố. Tắt ghi nội dung HTTP, ghi màn hình và lưu lịch sử đầu ra.
- [ ] Thống nhất thời hạn lưu với cơ chế bên dưới, người xác nhận xóa và biểu mẫu tổng kết. Không huấn luyện, chia sẻ lại, xuất mẫu hoặc ghép dữ liệu ngoài phạm vi.
- [ ] Người đánh giá độc lập kiểm tra bằng chứng, chứng kiến diễn tập ngắt quyền, ký duyệt riêng. Thiếu mục bắt buộc thì giữ NO_GO.

## Ma trận quyền

| Vai trò hoặc chế độ | Trạng thái | Đọc mẫu T103 | Nhật ký T103 | Điều khiển |
| --- | --- | --- | --- | --- |
| Người xem API cục bộ | Có, không phát sinh lần đọc | Không | Không | Không qua T103 |
| Người vận hành có chữ ký shadow | Có | Chỉ OBSERVE và nguồn được duyệt | Có, kể cả khi đóng phiên | Không |
| Người đánh giá độc lập | Có | Không cấp khóa | Xem cùng người vận hành theo hồ sơ | Không |
| Khóa demo và SIMULATION | Có | Không | Không | Chỉ mô phỏng theo quyền từng API |
| Chủ nguồn và quản trị triển khai | Duyệt ngoài hệ thống | Cấp hoặc thu hồi quyền đọc theo nguồn | Theo biên bản | Không có API điều khiển thực địa |

Máy chủ quyết định chế độ. Giao diện, tham số URL hay chữ ký demo không nâng quyền. [API T88](api.md#camera-wall) có cơ chế cấp quyền hình ảnh riêng. T103 chỉ nhận JSON tổng hợp, không tự mở luồng T88, không dùng bản phát lại thay nguồn mất và không đẩy mẫu vào bộ lập kế hoạch. T80 vẫn là một bài chạy SUMO tách biệt.

## Cấu hình và kiểm tra

1. **Diễn tập ngoại tuyến.** Tại thư mục gốc chạy `python -m pytest -q tests/test_shadow_pilot_v2.py`. Bài thử dùng HTTP giả lập cùng tệp tạm. Để xem trạng thái của API cục bộ, chạy `Invoke-RestMethod http://127.0.0.1:8000/api/v2/shadow/status`. Xem [hợp đồng mẫu](../../packages/shared/schemas/ShadowObservation.json) và [hợp đồng cấu hình](../../packages/shared/schemas/ShadowApproval.json).
2. **Chỉ sau phê duyệt.** Quản trị viên dùng một tiến trình API trên loopback, `SAFETY_MODE=OBSERVE`, giữ cờ bộ chấp hành thực tắt, tắt nhập camera T88 nếu không có quyền riêng. Đặt `CLEARWAY_SHADOW_APPROVAL_FILE` trỏ đến tệp chỉ đọc ngoài Git do quản trị viên kiểm soát. Tệp là bản ghi cấu hình tin cậy, không xác minh được chữ ký pháp lý. Không cấp quyền sửa tệp cho tài khoản chạy API.
3. Đối chiếu `approval_ref`, `operator`, `reviewer` độc lập, `review_ref` và quyết định `APPROVED_OBSERVATION_ONLY` với hồ sơ gốc. Mọi mốc `*_ms` là mili giây Unix UTC. Phiên tính từ `starts_ms` đến trước `ends_ms`. Quyền từng nguồn phải bao trọn phiên. Mỗi loại có tối đa một nguồn, mã `source_id`, `scope` và `authorization_ref` riêng. Chỉ khai báo các loại được phép. Cập nhật tệp bằng thay thế nguyên tử.
4. `hosts` ánh xạ tên máy chủ đã duyệt sang IP công khai cố định. Chỉ dùng đường dẫn đọc không chứa bí mật, HTTPS 443 với chứng chỉ theo tên máy chủ. Mỗi lần lấy một JSON tối đa 8 KiB, timeout 3 giây, không chuyển hướng hoặc nén. `poll_s` giới hạn nhịp đọc trong tiến trình. `fresh_s` quy định tuổi tối đa từ 1 đến 60 giây. Sau khi khởi động lại cần chờ đủ chu kỳ đã thỏa thuận.
5. Cấp `CLEARWAY_SHADOW_OPERATOR_KEY` ngẫu nhiên tối thiểu 32 byte, khác khóa demo. Cấp từng bearer chỉ đọc qua biến `CLEARWAY_SHADOW_TOKEN_*` riêng ở máy chủ. Trường `bearer_token_env` chỉ chứa tên biến. Dùng kho bí mật của đơn vị, không đưa giá trị vào Git, trình duyệt, URL, lịch sử lệnh hoặc báo cáo. Khi xoay khóa, dừng phiên, thu hồi khóa cũ ở nguồn, cập nhật môi trường và khởi động lại.
6. Người vận hành dùng [công cụ ký cục bộ](../../scripts/dispatch_request.py) với khóa shadow. Ví dụ cho nguồn pha đã được duyệt là `python -m scripts.dispatch_request /api/v2/shadow/phase/sample`. Thay `phase` bằng `camera` hoặc `gps` nếu có phạm vi tương ứng. Xem nhật ký bằng `python -m scripts.dispatch_request /api/v2/shadow/audit`. Chỉ xem trong phiên giám sát, không chuyển hướng đầu ra ra tệp.

## Quy trình phiên và đánh giá độc lập

**Trước phiên.** Trưởng ca ghi mã phiên [___], giờ [___], nguồn [___] và hai đầu mối dừng [___]. Người vận hành đối chiếu checklist, kiểm tra đồng hồ và thử từ chối trên mock. Người đánh giá kiểm tra không có đường ra thiết bị công cộng, xác nhận hồ sơ [___] và ký [___]. Thiếu bằng chứng thì dừng.

**Trong phiên.** Người vận hành đọc từng nguồn đã duyệt theo nhịp cho phép. `UNCHECKED` chỉ cho biết cấu hình có thể đọc. `CONNECTED` đòi hỏi một phản hồi HTTPS thực có chứng chỉ, nhãn LIVE, đúng mã, phạm vi, cửa sổ thời gian và hợp đồng. Quyền được kiểm lại sau khi đọc. Toàn phiên chỉ hiện `OBSERVING` khi tất cả nguồn trong hồ sơ còn kết nối. `MOCK` không đủ để mở phiên. Ghi tổng số mẫu hợp lệ, thiếu, trễ và sai phạm vi theo từng nguồn nếu được phép. Không dùng kết quả để chỉ dẫn giao thông.

**Dừng ngay** khi quyền bị rút, khóa lộ, người giám sát vắng mặt, mất nhật ký, có dữ liệu nhận dạng, sai phạm vi, mẫu cũ hoặc nguồn lỗi. Ngừng gọi API, thu hồi tệp phê duyệt và token tại nguồn, kiểm tra trạng thái trở về `BLOCKED_EXTERNAL`. Mẫu đang đọc phải bị loại nếu quyền thay đổi. Thông báo đầu mối đã duyệt, lập biên bản sự cố tối thiểu và yêu cầu duyệt lại trước khi tiếp tục.

**Lưu và đóng phiên.** Ứng dụng không ghi mẫu ra đĩa. Chỉ giữ trạng thái gần nhất cho mỗi loại trong bộ nhớ. Nhật ký vòng giữ tối đa 256 yêu cầu, gồm mã yêu cầu, giờ, mẫu đường dẫn, kết quả và thời lượng. Bản ghi hết hạn sau 60 phút, được dọn trước yêu cầu tiếp theo và mỗi phút khi API chạy. Nhật ký không bền vững qua lần khởi động lại. Đóng tiến trình sau khi kiểm tra để xóa bộ nhớ phiên. Nếu cần thời hạn ngắn hơn hoặc nhật ký bất biến, chưa mở phiên cho đến khi có cơ chế phù hợp.

**Biên bản kết thúc.** Người vận hành ghi giờ dừng [___], tổng hợp được phép [___], sự cố [___], xác nhận thu hồi và xóa [___]. Người đánh giá độc lập đối chiếu nhật ký cùng các ngưỡng đã chốt, ghi sai lệch [___], quyết định [NO_GO / đề nghị xem xét phiên khác], ký và ghi ngày [___]. Biên bản không cấp quyền cho lần sau.
