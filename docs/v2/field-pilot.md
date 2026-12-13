# T86 · Quy trình quan sát thực địa và sổ rủi ro

**NO_GO · BLOCKED_EXTERNAL · 13/12/2026.** Chưa có nguồn thực địa được cấp quyền trong hồ sơ dự án. Chưa có phê duyệt vận hành hoặc đánh giá an toàn độc lập. Tài liệu này chỉ chuẩn bị cho việc xem xét một phiên quan sát thụ động (shadow mode). [Kế hoạch R&D](research-plan.md) chạy độc lập trong SUMO. [Bản ghi quyết định](T86-design.json) dùng để rà soát tài liệu, không được ứng dụng đọc để cấp quyền.

## Danh mục tại thời điểm rà soát

| Nguồn | Trạng thái | Dữ liệu còn thiếu và phạm vi |
| --- | --- | --- |
| CAM_ITS_HCMC_0104 · Nguyễn Thị Minh Khai – Pasteur | BLOCKED_EXTERNAL | Cần chủ nguồn xác nhận định danh, hướng, ROI, phạm vi cho phép và lịch lấy mẫu. |
| CAM_ITS_HCMC_0522 · Nguyễn Tri Phương – An Dương Vương | BLOCKED_EXTERNAL | Cần xác nhận tương tự. Chưa có phiên mưa được phép sử dụng. |
| Dữ liệu pha đèn do đối tác cấp | BLOCKED_EXTERNAL | Danh sách được duyệt rỗng. Cần mã nút, bản chương trình, ánh xạ chuyển động, chuyển pha thực tế và đồng hồ nguồn. Không suy pha từ màu trên bản đồ hoặc lịch SUMO. |
| clearway-road-replay | PROJECT_FIXTURE | Chỉ diễn tập cục bộ. Ba khung test có nhãn và đồng hồ tương đối, không có bản ghi pha đồng bộ ngoài đường. |

Căn cứ gồm [danh mục nguồn](../../data/cameras/registry.json), [kiểm tra quyền](source_audit.md), [manifest phiên](../../data/pilots/hcmc_v2/manifest.json) và [giới hạn T85](task-reports/T85.md). Danh sách camera được duyệt và danh sách nguồn pha được duyệt hiện đều rỗng. Truy cập công khai, quyền xem trước và quyền lưu, gán nhãn, huấn luyện hoặc chia sẻ là các phạm vi riêng.

## Điều kiện trước phiên

Mỗi bước cần hồ sơ riêng ngoài Git. Thiếu, hết hạn hoặc bị rút bất kỳ điều kiện bắt buộc nào đều giữ NO_GO. Chỉ đối tác và người có thẩm quyền mới có thể phê duyệt phiên.

| Bước | Người chịu trách nhiệm | Bằng chứng bắt buộc |
| --- | --- | --- |
| 1. Quyền nguồn | Chủ dữ liệu và phụ trách quyền riêng tư | Văn bản còn hiệu lực bao trọn phiên, mã camera và pha khớp cùng chuyển động, mục đích, tần suất, tổng thời lượng, nơi xử lý, người xem, thời gian lưu, quyền xuất thống kê và đầu mối thu hồi. |
| 2. Đối chiếu dữ liệu | Nhóm dữ liệu và đại diện nút | Xác nhận hướng, ROI, mã chương trình, đơn vị thời gian, sai số đồng hồ tối đa, ngưỡng cũ của từng nguồn, khoảng mất mẫu cho phép, cách xử lý ảnh nhận dạng được và quy trình xóa. Chưa chốt con số nào thì chưa mở phiên. |
| 3. Đánh giá độc lập | Người đánh giá an toàn độc lập với nhóm xây mô hình | Kiểm tra sơ đồ luồng một chiều, bản dựng cố định, quyền chỉ đọc, cô lập mô phỏng, nhật ký và diễn tập ngắt nguồn. Ký xác nhận không còn lỗi nghiêm trọng chưa đóng. |
| 4. Quyết định theo ca | Người vận hành được đối tác chỉ định | Ghi mã hồ sơ ba bước trước, phiên bản được duyệt, người trực, mốc bắt đầu/kết thúc, tiêu chí dừng và quyền dừng ngay. Chỉ ký GO cho phiên quan sát giới hạn đã mô tả. |

**Biên kỹ thuật.** Ưu tiên bản xuất tổng hợp đã ẩn danh do đối tác chuẩn bị. Chỉ nhận bản sao một chiều trong vùng cách ly đã duyệt. Không có đường ghi ra tủ đèn, VMS, V2X, phương tiện hay màn hình hướng dẫn vận hành. Không gửi khuyến nghị cho người tham gia giao thông. Mọi kế hoạch giả định đi qua gateway trong SUMO riêng. Bất kỳ thử nghiệm tác động thật nào nằm ngoài phạm vi T86 và cần quy trình phê duyệt riêng.

## Thực hiện và kết thúc

1. **Diễn tập ngoại tuyến.** Dùng nguồn tổng hợp và log pha SUMO được ghi nhãn riêng. Diễn tập mất nguồn, lệch giờ, sai ROI, hết quyền giữa phiên và người trực bấm dừng. Kiểm tra dừng nhận, kết quả UNKNOWN, không có đầu ra bên ngoài và biên bản xóa. Không ghép hai đồng hồ độc lập để giả lập quan sát cùng nút. Đây là yêu cầu cho phiên tương lai.
2. **Quan sát sau phê duyệt.** Mở đúng danh sách được ký, kiểm tra quyền trong suốt phiên. Ghi mã nguồn và phiên đã giả danh, chế độ, UTC nguồn và UTC nhận, đồng hồ tương đối, mã nút, chuyển động, phiên bản ROI và chương trình, độ lệch, tuổi mẫu và cờ chất lượng. Giữ thời gian SUMO riêng. Mẫu trùng, cũ, che khuất hoặc không ghép được có lý do và giá trị null. Không có mốc xanh đã xác minh thì không chấm clearance.
3. **Bảo vệ dữ liệu.** Mặc định chỉ giữ số tổng hợp đã được phép. Nếu được phép lưu mẫu đã ẩn danh, xử lý mặt, biển số và metadata trước lần ghi đầu tiên, kiểm tra cả đoạn rồi mới cho người gán nhãn truy cập. Không thu dữ liệu bệnh nhân, định danh xe hay đường đi cá nhân. Lưu riêng có kiểm soát truy cập, mã hóa và nhật ký truy cập. Không để ảnh, khóa, địa chỉ nguồn riêng hoặc giấy cấp quyền trong Git. Xóa theo hạn sớm nhất áp dụng và ghi xác nhận.
4. **Đối chiếu.** Hai người kiểm độc lập nhãn chuyển động, hàng chờ và mốc đuôi xe cuối, lưu bất đồng để phân xử. Chia toàn bộ phiên theo camera trước khi lấy khung. Mục tiêu có điều kiện của [T70](../../data/pilots/hcmc_v2/DATASET_CARD.md) là 300–1.000 ảnh đã kiểm ở nhiều khung giờ. Dùng đoạn liên tục cho thời gian xả. Hai ứng viên hiện tại chưa đủ ba tập camera độc lập. Công bố số phiên hợp lệ, tỷ lệ ghép được, độ trễ p95, tỷ lệ thiếu và mức sai lệch theo nhóm. Không dùng ảnh tĩnh để suy tốc độ.
5. **Dừng và hoàn nguyên.** Khi người trực yêu cầu, hết ca, mất quyền, có nguy cơ lộ dữ liệu, có khả năng ghi ra ngoài hoặc vượt giới hạn đã ký, ngừng nhận ngay. Đóng phiên, thu hồi truy cập, hủy kết quả đang chờ, cô lập dữ liệu theo quy trình sự cố và báo người trực cùng chủ nguồn. Xác nhận không còn tác vụ nhận dữ liệu. Quay về cấu hình mặc định chỉ phát bản ghi tổng hợp có nhãn. Ghi giờ dừng, nguyên nhân, phạm vi ảnh hưởng và bằng chứng xử lý hoặc xóa. Không tự nối lại.
6. **Xét phiên tiếp theo.** Yêu cầu đầy đủ nhật ký nguồn và dừng, không có đầu ra điều khiển, không có sự cố quyền riêng tư tồn đọng, mọi dữ liệu giữ lại đúng hạn và mọi cặp dùng để chấm nằm trong giới hạn đã ký. Thiếu mẫu hoặc sai lệch vượt ngưỡng thì ghi chưa đủ bằng chứng và giữ NO_GO cho việc mở rộng. Người đánh giá độc lập và người vận hành xét lại hồ sơ trước mỗi phiên. Không có bước tự chuyển sang điều khiển.

## Sổ rủi ro

| Mã và mức | Tín hiệu phát hiện | Chủ trì | Hành động và điều kiện mở lại |
| --- | --- | --- | --- |
| R1 · Cao | Seed, clip cha hoặc camera trùng giữa các tập | Nhóm dữ liệu | Loại bản đánh giá, chia lại theo nhóm, rà hash và tạo tập giữ kín mới. |
| R2 · Cao | Dự báo quá tự tin, mẫu cũ hoặc chương trình lạ | Nhóm dự báo | Từ chối, dùng quy tắc trong miền đã kiểm, chỉ xét lại sau kiểm định độ phủ riêng. |
| R3 · Nghiêm trọng | Xung đột, vượt đỏ tối đa, tràn nhánh hoặc xe bị bỏ chờ | Nhóm mô phỏng | Dừng nhánh, lưu trace, sửa và kiểm lại gateway cùng kịch bản gây lỗi. |
| R4 · Cao | Chính sách tận dụng lỗi tính điểm, bỏ lượt chưa xong hoặc chỉ tốt ở một pha | Phụ trách đánh giá | So log độc lập với điểm, báo đủ khối, rà cả chu kỳ và đăng ký lại trước khi chấm. |
| R5 · Nghiêm trọng | Quyền bị thu hồi, dữ liệu nhận dạng lọt ra hoặc vượt phạm vi lưu | Chủ dữ liệu | Dừng phiên, xử lý sự cố, xác nhận xóa và yêu cầu duyệt lại phạm vi. |
| R6 · Nghiêm trọng | Xuất hiện quyền ghi hoặc đầu ra tới vận hành | Đánh giá an toàn độc lập | Cô lập ngay, kiểm chứng lại luồng một chiều, diễn tập dừng và lấy đủ chữ ký mới. |
| R7 · Cao | Lệch đồng hồ, sai hướng ROI, thay pha hoặc lệch miền lớn | Nhóm hiệu chỉnh | Hủy ghép, giữ UNKNOWN, đối chiếu lại với chủ nguồn trước khi đánh giá tiếp. |
| R8 · Cao | Mất người giám sát, mất nhật ký hoặc không xác minh được dừng | Trưởng ca | Dừng, kiểm kê tác vụ và quyền, diễn tập lại có người chứng kiến trước khi mở phiên mới. |

[Phạm vi an toàn](safety.md) · [Kế hoạch nghiên cứu](research-plan.md) · [Báo cáo T86](task-reports/T86.md)
