# T86 · Kế hoạch nghiên cứu sau MVP

**Đề xuất ngày 13/12/2026.** Mục tiêu là rút ngắn thời gian đến hiện trường mà vẫn kiểm soát thời gian chờ của xe dân sự và thời gian phục hồi. Chỉ huấn luyện và thử chính sách trong SUMO cách ly. Chưa chạy thí nghiệm mới, huấn luyện, chọn trọng số hoặc xác nhận hiệu quả. [Thiết kế máy đọc được](T86-design.json) ghi các lựa chọn để phản biện trước khi chạy. [Thử nghiệm chỉ đọc](field-pilot.md) cần phê duyệt riêng và hiện bị chặn.

## Câu hỏi xuất phát từ bằng chứng

- [T71](task-reports/T71.md) chỉ hiệu chỉnh cho một chuyển động ở node_a. Trên 16 lượt đánh giá, ước lượng theo hàng chờ có MAE 0,96 s, thấp hơn GBDT và GRU. Mô hình mới cần cải thiện dự báo ở nhiều chương trình đèn mà vẫn giữ khoảng dự báo hữu ích.
- [T83](task-reports/T83.md) dùng một thời điểm điều phối. B4 tăng đỉnh hàng chờ đường nhánh trung bình 4,22 xe so với B3 mà thời gian đến hiện trường không đổi. Khoảng 95% của chênh lệch B5 − B0 trải từ −24,34 đến +11,45 s. Cần đo lại trên đủ chu kỳ và tách tác động của biên ETA khỏi tác động của chặn dòng.
- T83 cho hai xe ưu tiên (EV) cùng xuất hiện nhưng chỉ từ chối can thiệp khi có cạnh tranh. Cần đo cả xe chậm nhất để phát hiện việc một xe luôn phải nhường.

## Dữ liệu cần có

| Tập | Đơn vị mẫu, đầu vào có trước thời điểm quyết định | Nhãn và giới hạn sử dụng |
| --- | --- | --- |
| Giải phóng hàng chờ | Một lần bật xanh, nút, hướng, làn, phiên bản chương trình, hàng chờ ban đầu, tỷ lệ loại xe, lưu lượng và sức chứa hạ lưu | Từ đầu xanh đến khi đuôi xe cuối cùng trong hàng ban đầu ra khỏi nút theo [T71](../../simulation/experiments/dispatch_clearance_labels.py). Giữ cờ chưa giải phóng hết khi kết thúc quan sát. |
| ETA | Một xe, phiên bản tuyến, chặng, vị trí mô phỏng, tốc độ và tuổi mẫu tại lúc dự báo | Thời gian còn lại đến vạch dừng, hiện trường hoặc bệnh viện, chấm riêng từng đích. Dừng chấm dự báo cũ khi đổi tuyến. Loại thời gian đón khỏi chặng hai. |
| Đồ thị theo thời gian | Mỗi giây ghi 60 s lịch sử nút và cạnh có hướng, pha, độ chiếm dụng, luồng rẽ, dung lượng còn lại và mặt nạ thiếu | Hàng chờ, tốc độ và tràn ngược sau 5, 15 và 30 s. Chỉ dùng nhãn tương lai khi chấm. Đối chiếu với giữ nguyên giá trị gần nhất và mô hình từng nút. |
| Nhiều EV | Mỗi lượt có mã xe giả, thời điểm phát lệnh, tuyến và yêu cầu vùng xung đột | Thời gian từng xe, thời gian chờ lâu nhất, lượt bị từ chối, lý do và phục hồi sau xe cuối. Giữ cả xe chưa hoàn tất. |
| Ngoài mô phỏng | Chỉ sau khi đạt điều kiện [quan sát](field-pilot.md), dùng thống kê theo phiên đã duyệt | So độ lệch phân bố. Cấm đưa dữ liệu quan sát vào huấn luyện chính sách. Ba ảnh [T70](../../data/pilots/hcmc_v2/DATASET_CARD.md) chỉ dùng kiểm tra quy trình. |

Mỗi hàng lưu nguồn, chế độ ISOLATED_SUMO, thời điểm UTC khởi chạy, giây mô phỏng, thời điểm cuối của đầu vào, mã phiên, seed, phiên bản mạng, chương trình và đơn vị. Giữ giá trị thiếu ở dạng null kèm lý do. Tách trường hợp chưa có sự kiện lúc hết giờ khỏi các mẫu đã quan sát trọn vẹn. Công bố tỷ lệ thiếu và bị cắt theo nhóm trước khi tính sai số.

## Mô hình và ràng buộc

1. Dự báo các phân vị 0,05, 0,50 và 0,95 cho ETA và thời gian giải phóng. Hiệu chỉnh biên bằng phần dư trên tập calibration riêng theo chuyển động và chương trình. So với ETA theo quãng đường của T83, quy tắc hàng chờ, GBDT và GRU trong miền hỗ trợ của [registry](../../models/clearance/model_registry_manifest.json). So sánh pinball loss, MAE trung vị, độ rộng và độ phủ khoảng 90%, tỷ lệ từ chối. Khi lập hạn bắt đầu, lấy ETA sớm trừ biên trên thời gian giải phóng, thời gian chuyển pha và dự phòng. Kiểm tra riêng ETA muộn khi xét kéo dài xanh. Không suy ra độ phủ chung từ hai khoảng riêng.
2. Mã hóa chuỗi theo cạnh và truyền thông tin theo hướng xe chạy và hướng lan truyền hàng chờ. So với cùng bộ mã hóa khi tắt trao đổi giữa các nút. Không dùng tín hiệu tương lai, quyết định sau thời điểm dự báo hoặc cạnh ngoài bản đồ đã kiểm. Sai miền, mẫu cũ hay thiếu dung lượng nhận khiến dự báo liên quan trở thành UNKNOWN và hủy đề xuất phụ thuộc.
3. Dùng điều khiển dự báo theo mô hình (MPC) làm ứng viên chính. Mỗi bước chỉ xét giữ lịch hoặc các cửa sổ xả và hoãn dòng đã được cấp trong kịch bản. Đánh giá chi phí thời gian EV, chậm dân sự, tràn hàng chờ và phục hồi trên 30 s, áp dụng bước khả thi đầu tiên. Khóa trọng số, ngân sách tính và thời hạn lệnh sau validation. Hết hạn hoặc không có lời giải thì giữ lịch danh định qua gateway.
4. Thử PPO có bộ lọc hành động ở nhánh thăm dò riêng trong SUMO. Huấn luyện trên nhiều seed với nhiễu nhu cầu, mất mẫu và độ trễ. Ghi cả hành động đề nghị, hành động được phép và lý do loại. Phần thưởng là âm của chi phí đã chuẩn hóa trên train. Chỉ chấm checkpoint đã khóa, báo cáo biến thiên giữa các lần huấn luyện. Không dùng điểm thưởng để cấp quyền hoặc bù vi phạm.
5. Với nhiều EV, đặt chỗ theo khoảng thời gian tại từng vùng, chia sẻ khi tương thích. Nếu xung đột, ưu tiên cấp khẩn cấp giả lập, sau đó thời gian đã chờ và mã xe để phá hòa. Kiểm tra lại khi đổi tuyến, giải phóng khi xác nhận đi qua hoặc hết hạn. Nếu không phục vụ được trong giới hạn chờ đã duyệt, ghi nhận yêu cầu chưa phục vụ và chuyển sang lịch an toàn. Bổ sung các cặp ngược hướng, cùng hướng, đến đồng thời và chuỗi xe liên tiếp trong nhóm thử sức riêng.

**Bất biến cho mọi nhánh.** Dùng [kiểm tra sức chứa và hàng chờ](safety.md), [cửa sổ phối hợp](../../controller/scheduler/joint_drain_gate.py) và [Safety Gateway](../../controller/safety/signal_safety_gateway.py) cho từng kế hoạch. Giữ nguyên xung đột, xanh tối thiểu/tối đa, vàng, toàn đỏ, đỏ tối đa, TTL, ưu tiên khác và giới hạn chờ nhánh. Bảo toàn chuyển pha khi quay về lịch danh định. Ghi vết tín hiệu thực thi để kiểm tra độc lập mỗi bước. Không tắt các kiểm tra này trong bất kỳ phép loại bỏ thành phần nào.

## Quy trình so sánh ghép cặp

Dùng [mạng, chín kịch bản và các đối chứng T83](task-reports/T83/manifest.json). B0 cố định, B1 phản ứng, B2 ClearWay cũ, B3 điều phối sớm, B4 thêm hoãn dòng và B5 thêm kiểm tra sẵn sàng cùng biên ETA. **B5 là đối chứng V2 chính** cho từng ứng viên và từng biến thể. Báo cáo thêm B3 và B4 để thấy chi phí của từng thay đổi.

| Nhánh | Thay đổi duy nhất so với MPC đầy đủ | So sánh cần báo |
| --- | --- | --- |
| MPC | Dự báo phân vị, đồ thị và đặt chỗ nhiều EV | MPC − B5 và từng đối chứng khác |
| POINT | Thay phân vị bằng ước lượng điểm với biên cố định T83, giữ kiểm tra miền | POINT − B5 và POINT − MPC |
| LOCAL | Tắt trao đổi giữa các nút | LOCAL − B5 và LOCAL − MPC |
| RULE | Thay tối ưu cửa sổ bằng quy tắc V2 trên cùng dự báo | RULE − B5 và RULE − MPC |
| FIFO | Xếp mọi yêu cầu đủ điều kiện theo thứ tự nhận, bỏ điểm ưu tiên giả lập nhưng giữ các quyền ưu tiên bắt buộc | FIFO − B5 và FIFO − MPC trong nhóm nhiều EV có cấp giả lập khác nhau |
| PPO | Thay MPC bằng chính sách đã khóa với cùng đầu vào và tập hành động | PPO − B5 và PPO − MPC, chỉ thăm dò |

1. Trước khi chạy, lưu mã Git, phiên bản SUMO, SHA-256 mạng, tuyến, cấu hình, dữ liệu, mô hình và mã chấm. [Runner T83](../../simulation/experiments/benchmark_v2.py) hiện chỉ có B0–B5 và thời điểm cố định. Cần mở rộng runner và kiểm tra lại trace gốc trước khi áp dụng thiết kế mới.
2. Theo [thiết kế](T86-design.json), tách seed theo toàn bộ phiên trước khi tạo cửa sổ. Train 86001–86100, validation 86101–86120, calibration 86121–86140, test 86141–86170. Không dùng lại các lượt T71/T83 làm test mới. Giữ một mạng và một chương trình chưa dùng để đánh giá chuyển miền riêng. Chọn kiến trúc trên validation, hiệu chỉnh một lần, khóa mọi tham số rồi mới mở test.
3. Mỗi seed và kịch bản có tám thời điểm cách đều trên chu kỳ danh định tại B sau khởi động. Dịch đồng bộ lịch xuất xe, sự kiện, cửa sổ quyết định và mốc đo theo điều phối. Bảo toàn khoảng cách tương đối, cùng ngân sách quan sát và quyền tác động. Kiểm tra riêng biên ETA 0, 2 và 4 s trong validation. Không chọn lại biên theo test.
4. Ghép theo mạng, kịch bản, seed, vị trí trong chu kỳ và hash nhu cầu. Có **2.160 khối test dự kiến** trên mạng gốc, mỗi khối chạy đủ đối chứng và nhánh đã đăng ký. Với FIFO chỉ phân tích nhóm nhiều EV. Mỗi nhánh bắt đầu từ cùng lịch sử trước can thiệp, bước 0,5 s. Tách nhóm mở rộng nhiều EV và chuyển miền khỏi ước lượng chính. Giữ lần đầu 420 s, kéo dài đồng loạt cả khối lên 840 s nếu chưa xong. Thiếu cặp, lỗi trace hoặc vẫn chưa xong thì ngừng kết luận, báo lỗi và mẫu số.
5. Dùng [định nghĩa T83](../../simulation/experiments/benchmark_metrics.py). Tính chênh lệch ứng viên trừ đối chứng trong khối, lấy trung bình đều qua kịch bản và thời điểm cho từng seed. Bootstrap 10.000 lần theo **seed nguyên cụm**, giữ các nhánh đi cùng nhau, seed lấy mẫu lại 86000. Báo trung bình và khoảng percentile 95%, đồng thời công bố từng kịch bản, xe tệ nhất, p95 thời gian tính, lượt bị chặn, số lần READY sai đến khi xe tới và tỷ lệ không kết luận. Khi không có READY, tỷ lệ sai là null. Giữ log gốc, bảng ghép cặp, phiên bản và lỗi để người khác chấm lại.

## Điều kiện chuyển bước trong nghiên cứu

Các ngưỡng sau là **đề xuất để duyệt trước thí nghiệm**. Chưa có số đo cho các nhánh mới.

Quyết định đưa dự báo vào vòng kín dùng một phần đánh giá riêng trong tập validation, tách theo seed khỏi phần chọn tham số. Hiệu chỉnh tạm bằng dữ liệu train tách riêng. Giữ nguyên calibration và test cuối đến khi khóa kiến trúc. Nếu chưa đủ phiên độc lập để kiểm tra từng nhóm, phải mở rộng thiết kế trước khi chạy, không đếm nhiều cửa sổ của cùng lượt như các lần thử độc lập.

- Dự báo chỉ được thử trong vòng kín khi mỗi nhóm chuyển động và chương trình dự kiến dùng có ít nhất 100 sự kiện độc lập từ các phiên riêng, độ phủ khoảng 90% trong khoảng 85–95%, pinball loss thấp hơn đối chứng khả dụng tốt nhất trên cùng mẫu và tỷ lệ từ chối không cao hơn. Báo độ rộng để tránh khoảng quá rộng. Nhóm thiếu dữ liệu tiếp tục dùng quy tắc đã kiểm hoặc từ chối.
- Chỉ xét MPC cho vòng nghiên cứu tiếp khi cận trên 95% của chênh lệch thời gian tới hiện trường so với B5 dưới 0 s. Cận trên tương ứng của p95 trễ dân sự, đỉnh hàng chờ nhánh, thời gian tràn, phục hồi, chặng bệnh viện và thời gian của EV chậm nhất trong nhóm nhiều xe phải ≤ 0 theo đơn vị gốc. Phân tích khác chỉ để sinh giả thuyết. Không thay MPC bằng nhánh thắng sau khi mở test.
- Bất kỳ va chạm, vi phạm bất biến, READY sai, mất trace hoặc yêu cầu bị bỏ vô hạn đều dừng xét. Thiếu dữ liệu kiểm chứng, thiếu đối chứng hay khoảng chưa đủ rõ thì ghi **chưa kết luận**. Ghi lại nguyên nhân và đăng ký đợt mới bằng seed khác. Vượt các điều kiện này chỉ cho phép đề xuất nghiên cứu tiếp.

## Hiệu chỉnh mô phỏng với quan sát

Nếu [quyền chỉ đọc](field-pilot.md) được duyệt, ghép theo chuyển động, phiên bản pha và khung giờ. Trên các phiên hiệu chỉnh được phép, so phân bố lưu lượng, tỷ lệ rẽ, khoảng cách thời gian giữa xe, chiều dài hàng và thời gian xả. Chỉ chỉnh tham số SUMO trong miền có bằng chứng. Khóa cấu hình rồi so sai lệch trung vị, p95 và độ phủ trên camera và ngày độc lập với cấu hình ban đầu. Thiếu đồng bộ pha thì bỏ chấm thời gian xả. Thiếu miền tương ứng thì từ chối ngoại suy. Ghi kết quả quan sát và kết quả giả lập ở hai bảng riêng. Không suy diễn lợi ích can thiệp trên đường từ các quan sát này.

Chỉ giữ cấu hình SUMO mới cho miền đã đo nếu trên các phiên giữ kín, sai lệch tuyệt đối trung vị và p95 của từng chỉ số đã đăng ký đều không tăng, có ít nhất một chỉ số cải thiện và độ phủ không giảm. Khi các điều kiện không đồng thời đạt, giữ cấu hình trước đó, ghi rõ các nhóm lệch và thu thêm bằng chứng theo quyền được cấp.

[Quy trình và sổ rủi ro thực địa](field-pilot.md) · [Báo cáo T86](task-reports/T86.md)
