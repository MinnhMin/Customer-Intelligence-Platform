# Research: Customer Intelligence & Segmentation

**Owner:** Toàn

> Bản nháp research dựa trên [brief](../../brief_customer360_recommendation.md) và use case chung trong [SHARED/USE_CASE.md](../SHARED/USE_CASE.md). Chưa được Minh/Vương review — cần đối chiếu trước khi coi là DONE (theo Definition of Done trong [BACKLOG/README.md](../../BACKLOG/README.md)).

## Nội Dung

- [x] Feature dictionary
- [x] RFM design
- [x] So sánh rule-based segmentation và clustering
- [x] Customer segment profiles
- [x] Feature/segment bàn giao cho recommendation
- [x] Data leakage checklist
- [x] Đề xuất phương pháp cho POC
- [x] Kết luận và open questions

---

## A-01. Feature Dictionary

Giả định: mỗi feature tính tại một **as-of date** `T` (ngày tạo gợi ý, VD vài ngày trước check-in), chỉ dùng dữ liệu có timestamp `<= T`. Nguồn bảng tham chiếu theo schema dự kiến của Minh (`Booking/Stay`, `Transaction`, `Interaction`) — tên bảng có thể đổi sau khi D-02 chốt.

| Feature | Công thức | Nguồn | Tính tại thời điểm |
|---|---|---|---|
| `recency_days` | `T - ngày check-out gần nhất` | Booking/Stay | T |
| `frequency_stays_12m` | Số lượt stay đã hoàn thành (không tính huỷ) trong 12 tháng trước T | Booking/Stay | T |
| `tenure_days` | `T - ngày check-in lần đầu tiên` | Booking/Stay | T |
| `monetary_total_12m` | Tổng chi tiêu (phòng + dịch vụ) trong 12 tháng trước T | Booking/Stay + Transaction | T |
| `monetary_avg_per_stay` | `monetary_total_12m / frequency_stays_12m` | Booking/Stay + Transaction | T |
| `ancillary_spend_ratio` | Chi tiêu dịch vụ (spa/F&B) / tổng chi tiêu, 12 tháng trước T | Transaction | T |
| `avg_length_of_stay` | Trung bình số đêm mỗi lượt stay trước T | Booking/Stay | T |
| `avg_lead_time_days` | Trung bình (ngày check-in − ngày đặt) các booking trước T | Booking/Stay | T |
| `cancellation_rate` | Số booking huỷ / tổng số booking trước T | Booking/Stay | T |
| `preferred_room_type` | Loại phòng xuất hiện nhiều nhất trong lịch sử trước T | Booking/Stay | T |
| `avg_party_size` | Trung bình số khách mỗi booking trước T | Booking/Stay | T |
| `weekend_ratio` | Tỷ lệ đêm ở rơi vào thứ 6-CN trước T | Booking/Stay | T |
| `direct_booking_ratio` | Số booking qua kênh trực tiếp / tổng booking trước T | Booking/Stay | T |
| `days_to_checkin` | `Ngày check-in của booking hiện tại − T` | Booking/Stay | T *(context, không phải hành vi lịch sử)* |

*Lưu ý:* các feature hành vi (recency/frequency/monetary...) dùng dữ liệu **trước** T; `days_to_checkin` là context của chính lượt gợi ý, không tính vào lịch sử — xem thêm mục Data Leakage.

## A-02. RFM Design cho ngành khách sạn

- **Recency (R):** số ngày kể từ ngày check-out gần nhất đến T. Khách gần đây mới ở → R thấp → điểm cao.
- **Frequency (F):** số lượt stay hoàn thành trong cửa sổ 12-24 tháng (không tính booking huỷ/no-show).
- **Monetary (M):** tổng chi tiêu gồm cả phòng và dịch vụ tại chỗ (spa/nhà hàng) trong cùng cửa sổ — **không chỉ tiền phòng**, vì mục tiêu là upsell doanh thu phi phòng.

**Cách tính điểm:** chia mỗi chiều thành nhóm (VD 1-5) theo ngưỡng rule-based định trước (không dùng quintile tự động), vì:
- **Hạn chế của RFM chuẩn khi áp vào hospitality:** đa số khách chỉ ở 1 lần/năm → phân phối Frequency lệch mạnh về 1, chia quintile tự động (mỗi nhóm 20%) sẽ không có ý nghĩa như trong retail (nơi khách mua hàng chục lần/năm).
- **Seasonality:** khách nghỉ dưỡng theo mùa (hè/lễ) khiến Recency bị lệch — khách "trung thành" nhưng chỉ đi vào mùa hè có thể bị tính R cao (nhìn như khách lâu không quay lại) dù thực ra vẫn đang trong chu kỳ bình thường của họ. Cần đặt ngưỡng Recency theo mùa hoặc theo phân phối thực tế thay vì cố định.
- **Đề xuất cho POC:** dùng ngưỡng rule-based đặt tay theo domain (VD Frequency: 1 lần = thấp, 2-3 = trung bình, 4+ = cao) thay vì auto-quintile.

## A-03. So sánh Rule-based Segmentation và Clustering

| Tiêu chí | Rule-based | Clustering (VD K-Means) |
|---|---|---|
| Yêu cầu dữ liệu | Ít, chỉ cần vài feature đã hiểu rõ | Cần đủ lớn và sạch để cluster ổn định |
| Khả năng giải thích | Cao — điều kiện tường minh (VD "chi >X và ở >Y đêm → VIP") | Thấp hơn — cần gán nhãn nghiệp vụ thủ công sau khi có cluster |
| Độ phức tạp triển khai | Thấp | Cao hơn (chuẩn hoá feature, chọn K, xử lý outlier) |
| Độ ổn định theo thời gian | Ổn định, ngưỡng cố định | Có thể thay đổi hình dạng cluster khi refit trên data mới |
| Phát hiện pattern ẩn | Không — chỉ theo giả thuyết có sẵn | Có thể phát hiện nhóm hành vi không ngờ tới |
| Phù hợp giai đoạn | POC, dữ liệu ít, cần demo dễ hiểu cho stakeholder | Giai đoạn sau, khi đã có đủ dữ liệu và cần tinh chỉnh thêm |

**Kết luận:** ưu tiên **rule-based** cho POC lần này (khớp với Định Hướng Mặc Định trong backlog của Vương), dùng clustering như bước khám phá/đối chiếu song song chứ không phải segmentation chính thức.

## A-04. Khảo sát K-Means (để quyết định có dùng hay không)

- **Preprocessing cần thiết:** chuẩn hoá (standardize) các feature vì đơn vị khác nhau (tiền tệ vs số đêm vs tỷ lệ); log-transform `monetary_*` vì phân phối chi tiêu thường lệch phải (một số ít khách chi rất cao).
- **Chọn số cluster:** dùng elbow method hoặc silhouette score, nhưng với dữ liệu ít và lệch (xem A-02), silhouette có thể không rõ ràng — cần kiểm tra bằng mắt xem cluster có diễn giải được không, không chỉ dựa vào chỉ số.
- **Xử lý outlier:** khách VIP chi tiêu cực cao có thể kéo lệch centroid — cân nhắc cap hoặc tách riêng nhóm outlier trước khi cluster phần còn lại.
- **Kết luận:** K-Means khả thi về mặt kỹ thuật nhưng **không khuyến nghị làm chính thức cho POC** vì dữ liệu lịch sử còn ít/lệch (đồng nhất với A-03).

## A-05. Đề xuất Customer Segments (POC)

| Segment | Điều kiện (rule) | Đặc điểm | Giá trị/gợi ý phù hợp |
|---|---|---|---|
| **VIP / High-value** | `monetary_avg_per_stay` cao (VD top 20%) và `frequency_stays_12m >= 2` | Chi tiêu cao, quay lại đều | Gói dịch vụ cao cấp, nâng hạng phòng, ưu đãi cá nhân hóa |
| **Business traveler** | `avg_length_of_stay` ngắn (1-2 đêm), booking giữa tuần, `avg_lead_time_days` ngắn, `ancillary_spend_ratio` thấp | Ở ngắn, đặt gấp, ít dùng dịch vụ giải trí | Gợi ý tiện ích nhanh (express check-in, business center), ít gợi ý spa |
| **Family/Group leisure** | `avg_party_size` >= 3, ở cuối tuần/dịp lễ, `avg_length_of_stay` dài hơn | Đi theo nhóm, dịp lễ/hè | Gói gia đình, hoạt động trẻ em, combo phòng lớn |
| **Couple/Leisure ancillary-heavy** | `avg_party_size` = 2, `ancillary_spend_ratio` cao, ở cuối tuần | Ưu tiên trải nghiệm dịch vụ tại chỗ | Gói spa đôi, đặt bàn nhà hàng lãng mạn |
| **New/One-time guest (cold start)** | `frequency_stays_12m <= 1` hoặc chưa đủ lịch sử | Chưa đủ dữ liệu hành vi | Dùng gợi ý popularity/rule mặc định thay vì cá nhân hóa sâu |

## A-06. Feature/Segment bàn giao cho Recommendation (Output Contract cho Vương)

| Trường | Kiểu dữ liệu | Ý nghĩa | Dùng để làm gì trong recommendation |
|---|---|---|---|
| `customer_id` | string | Khóa định danh khách (theo email/SĐT chuẩn hóa) | Join với interaction/item |
| `segment` | enum (5 giá trị ở A-05) | Nhãn phân khúc tại thời điểm T | Làm context/filter để chọn tập item ứng viên phù hợp |
| `recency_days`, `frequency_stays_12m`, `monetary_avg_per_stay` | numeric | Điểm RFM thô | Làm trọng số ranking (VD ưu tiên gợi ý mạnh hơn cho khách frequency cao) |
| `preferred_room_type` | categorical | Loại phòng ưa thích | Content-based similarity |
| `ancillary_spend_ratio` | numeric [0-1] | Mức độ chi cho dịch vụ so với phòng | Quyết định có nên ưu tiên gợi ý dịch vụ ancillary hay không |
| `days_to_checkin` | numeric | Context của lượt gợi ý hiện tại | Input context-aware, không phải feature lịch sử |
| `is_cold_start` | boolean | `frequency_stays_12m <= 1` | Vương dùng để chuyển sang baseline popularity thay vì content-based |

*(Bản nháp — cần chốt cùng Vương ở S2-05 khi khớp feature dictionary với model input.)*

## A-07. Data Leakage Checklist

**Ví dụ hợp lệ:**
- Tính `monetary_total_12m` chỉ dùng giao dịch có timestamp trước ngày tạo gợi ý T.
- Dùng `days_to_checkin` của booking hiện tại làm context — đây là thông tin đã biết tại thời điểm gợi ý (hợp lệ vì gợi ý được tạo sau khi có booking).

**Ví dụ không hợp lệ (leakage):**
- Tính `frequency_stays_12m` mà vô tình gồm cả các booking có ngày **sau** T (kể cả bản thân booking đang được gợi ý) → khiến feature "biết trước" hành vi tương lai.
- Dùng kết quả "khách có chấp nhận gợi ý lần này hay không" làm feature đầu vào để dự đoán chính lượt gợi ý đó.
- Train/test split ngẫu nhiên (random split) thay vì theo thời gian — khiến model học được thông tin từ tương lai của cùng khách hàng xuất hiện trong tập train.

**Nguyên tắc chung:** luôn tính feature bằng dữ liệu `timestamp <= as-of date`, và chia train/test theo mốc thời gian (time-based split), không random split.

## A-08. Đánh giá chất lượng Segment

- **Metric kỹ thuật:** phân phối kích thước từng segment (tránh segment quá nhỏ <5% hoặc quá lớn >60% tổng khách — mất ý nghĩa phân khúc); nếu có dùng clustering để đối chiếu, thêm silhouette score.
- **Diễn giải nghiệp vụ:** mỗi segment phải gắn được với **một hành động gợi ý/marketing cụ thể** (xem cột "Giá trị/gợi ý" ở A-05); nếu không nghĩ ra hành động khác biệt cho 2 segment, nên gộp lại.
- **Review:** để business stakeholder (không chuyên kỹ thuật) đọc mô tả segment và xác nhận có "nhận ra" nhóm khách đó trong thực tế hay không — đây là kiểm tra định tính quan trọng hơn con số.

## A-09. Kết luận & Đề xuất cho POC

- **Phương pháp chọn cho POC:** RFM tính theo rule-based ngưỡng đặt tay (không dùng quintile tự động), kết hợp thành 5 segment ở A-05. Không dùng K-Means chính thức trong giai đoạn này do dữ liệu lịch sử còn ít và lệch — có thể thử nghiệm song song để đối chiếu nhưng không làm nền cho recommendation.
- **Điều kiện để chuyển sang clustering ở phase sau:** đủ dữ liệu (nhiều khách có `frequency_stays_12m` > 1), phân phối RFM bớt lệch, cluster ổn định qua các lần refit.
- **Open questions:**
  - Cửa sổ 12 tháng cho RFM có phù hợp với chu kỳ nghỉ dưỡng thực tế của chuỗi khách sạn này không, hay cần điều chỉnh theo mùa?
  - Ngưỡng cụ thể cho từng rule ở A-05 (VD "top 20% monetary") cần dữ liệu thật để calibrate — hiện là giả định.
  - Ancillary spend (POS spa/nhà hàng) có gắn được với `customer_id` trong dữ liệu thật không, hay cần Minh xử lý identity resolution riêng cho phần này (liên quan D-03)?
- **Cần review bởi:** Minh (đối chiếu với schema D-02) và Vương (đối chiếu output contract A-06 với R-01/R-04).
