# Brief: Customer 360 & Recommendation cho Chuỗi Khách sạn/Resort

**Loại dự án:** POC (Proof of Concept)
**Thời gian dự kiến:** 4 tuần
**Ngành:** Du lịch & Khách sạn

---

## 1. Bối cảnh

Chuỗi khách sạn/resort hiện có dữ liệu khách hàng phân mảnh theo nhiều hệ thống vận hành (PMS, POS dịch vụ tại chỗ, booking web/app, kênh OTA...), chưa được hợp nhất thành một hồ sơ khách hàng duy nhất. Điều này khiến việc cá nhân hóa trải nghiệm và gợi ý dịch vụ phù hợp cho từng khách hàng còn hạn chế.

Dự án này nhằm chứng minh tính khả thi của việc xây dựng **Customer 360** làm nền tảng dữ liệu thống nhất, từ đó phát triển một **module gợi ý (Recommendation)** cá nhân hóa cho khách hàng.

## 2. Bài toán cần giải quyết

> Xây dựng POC Customer 360 cho chuỗi khách sạn/resort, hợp nhất dữ liệu khách hàng từ các điểm chạm sẵn có thành một hồ sơ thống nhất, làm nền tảng cho module gợi ý cá nhân hóa nhằm **[cần chốt: tăng doanh thu phi phòng / tăng tỷ lệ đặt phòng trực tiếp / tăng tỷ lệ khách quay lại]**.

*Lưu ý: mục tiêu kinh doanh chính cần được chốt sớm với stakeholder để demo có câu chuyện thuyết phục và metric đo lường rõ ràng.*

## 3. Mục tiêu POC

- Chứng minh khả năng hợp nhất dữ liệu khách hàng từ (ít nhất) một nguồn dữ liệu booking thành hồ sơ Customer 360 cơ bản
- Xây dựng phân khúc khách hàng đơn giản dựa trên hành vi và lịch sử lưu trú
- Xây dựng module gợi ý cá nhân hóa dựa trên hồ sơ khách hàng
- Trình bày demo trực quan (dashboard) minh họa toàn bộ luồng: dữ liệu thô → hồ sơ 360 → gợi ý

## 4. Phạm vi

### Trong phạm vi (In-scope)
- Một nguồn dữ liệu booking chính (dữ liệu thật từ PMS nếu có quyền truy cập, hoặc dataset mẫu công khai nếu chưa sẵn sàng)
- Customer 360 mức cơ bản: hợp nhất theo email/SĐT, làm giàu bằng các thuộc tính suy ra được (tần suất lưu trú, chi tiêu trung bình, loại phòng ưa thích, mùa hay đi, độ dài kỳ nghỉ trung bình)
- Phân khúc khách hàng đơn giản (rule-based hoặc clustering nhẹ, ví dụ: khách công tác / khách gia đình / khách VIP chi tiêu cao)
- Recommendation module dạng content-based hoặc rule-based (dễ giải thích, không đòi hỏi lượng dữ liệu tương tác lớn)
- Demo trực quan: hồ sơ khách 360 + gợi ý tương ứng

### Ngoài phạm vi (Out-of-scope) — để giai đoạn sau
- Tích hợp real-time đa hệ thống, đa chi nhánh
- Hợp nhất định danh khách qua kênh OTA (identity resolution phức tạp)
- Recommendation engine nâng cao (collaborative filtering, deep learning — cần khối lượng dữ liệu lớn hơn)
- Tích hợp chương trình loyalty/thành viên (hiện chưa xác nhận có hay không)

## 5. Thách thức dữ liệu cần lưu ý

| Hệ thống | Dữ liệu | Rủi ro/Thách thức |
|---|---|---|
| PMS (Property Management System) | Đặt phòng, check-in/out, loại phòng, giá | Mỗi chi nhánh có thể dùng hệ thống khác nhau |
| POS nhà hàng/spa | Chi tiêu tại chỗ, dịch vụ đã dùng | Thường không gắn với ID khách ở PMS |
| Booking web/app trực tiếp | Hành vi tìm kiếm, giỏ hàng | Có thể tách biệt với dữ liệu OTA |
| Kênh OTA (Agoda, Booking.com...) | Booking nhưng thông tin khách bị giới hạn | Khó định danh khách xuyên kênh — để ngoài phạm vi POC |
| Khảo sát/Feedback | Đánh giá sau lưu trú | Thường rời rạc, chưa gắn ID khách |

## 6. Cách tiếp cận đề xuất

1. **Xác định & chuẩn hóa dữ liệu**: chọn nguồn dữ liệu khả dụng, định nghĩa "một khách hàng" (theo email/SĐT), thiết kế schema Customer 360
2. **Xây dựng pipeline hợp nhất**: ETL đơn giản để gộp dữ liệu thành hồ sơ khách hàng, tính toán các thuộc tính suy ra (RFM: Recency, Frequency, Monetary...)
3. **Phân khúc khách hàng**: áp dụng rule-based hoặc clustering nhẹ để nhóm khách hàng theo hành vi
4. **Xây dựng recommendation**: dựa trên phân khúc + lịch sử, gợi ý loại phòng/gói dịch vụ/thời điểm phù hợp
5. **Đóng gói demo**: dashboard trực quan thể hiện toàn bộ luồng, kèm số liệu minh họa

## 7. Timeline dự kiến (4 tuần)

| Tuần | Nội dung |
|---|---|
| Tuần 1 | Xác nhận nguồn dữ liệu, định nghĩa customer ID, thiết kế schema Customer 360 |
| Tuần 2 | Xây dựng pipeline hợp nhất dữ liệu, tạo hồ sơ khách hàng + phân khúc |
| Tuần 3 | Xây dựng recommendation module, kiểm thử với các kịch bản khách mẫu |
| Tuần 4 | Đóng gói demo (dashboard), đo thử metric giả định, chuẩn bị trình bày & đề xuất giai đoạn tiếp theo |

## 8. Câu hỏi cần chốt sớm với stakeholder

1. **Dữ liệu thật có lấy được không?** Ai là người cấp quyền truy cập dữ liệu PMS/booking? (rủi ro lớn nhất của dự án)
2. **Mục tiêu kinh doanh ưu tiên số 1** là gì — tăng doanh thu phi phòng, tăng đặt phòng trực tiếp, hay tăng tỷ lệ khách quay lại?
3. **Chuỗi khách sạn đã có chương trình loyalty/thành viên chưa?** — ảnh hưởng đến cách định danh khách hàng xuyên kênh
4. Nếu không có dữ liệu thật kịp thời, có chấp nhận dùng dataset mẫu công khai để chứng minh pipeline không?

## 9. Chỉ số thành công của POC

- Pipeline chạy được đầu-cuối: từ dữ liệu thô → hồ sơ Customer 360 → gợi ý
- Demo trực quan, dễ hiểu cho người không chuyên kỹ thuật
- Ít nhất 2-3 kịch bản gợi ý hợp lý, có thể giải thích được lý do gợi ý
- Đề xuất rõ ràng cho giai đoạn tiếp theo (mở rộng nguồn dữ liệu, nâng cấp recommendation engine, tích hợp real-time...)
