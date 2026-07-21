# Sprint 1: Customer 360 Data Platform

**Owner:** Minh  
**Nộp bài tại:** [`../SUBMISSIONS/MINH/RESEARCH_DATA_PLATFORM.md`](../SUBMISSIONS/MINH/RESEARCH_DATA_PLATFORM.md)  
**Thời lượng:** 3-5 ngày, làm song song với hai backlog Sprint 1 khác.

## Checklist

- [ ] **D-01 [P0]** Liệt kê PMS, booking, OTA, POS, CRM/loyalty, web/app và review. Phụ thuộc: S0-02. Hoàn thành khi bảng có source, dữ liệu, khóa định danh và rủi ro.
- [ ] **D-02 [P0]** Thiết kế `Customer`, `Booking/Stay`, `Transaction`, `Item/Service`, `Interaction`. Phụ thuộc: D-01. Hoàn thành khi mỗi bảng có field, kiểu dữ liệu và ý nghĩa.
- [ ] **D-03 [P0]** Nghiên cứu identity resolution. Phụ thuộc: D-01. Hoàn thành khi có rule theo ID, email, SĐT và trường hợp không merge.
- [ ] **D-04 [P0]** Vẽ pipeline từ source tới bảng AI. Phụ thuộc: D-02, D-03. Hoàn thành khi có ingestion, cleaning, matching, profile và feature/interaction.
- [ ] **D-05 [P0]** Xây data quality checklist. Phụ thuộc: D-02. Hoàn thành khi có check missing, duplicate, format và orphan interaction.
- [ ] **D-06 [P1]** So sánh batch và real-time cho POC. Phụ thuộc: D-04. Hoàn thành khi có lựa chọn khuyến nghị và lý do.
- [ ] **D-07 [P1]** So sánh tối thiểu hai phương án công nghệ. Phụ thuộc: D-04. Hoàn thành khi có trade-off về đơn giản, chi phí, mở rộng và vận hành.
- [ ] **D-08 [P0]** Định nghĩa training/inference data cho AI. Phụ thuộc: D-04. Hoàn thành khi có input/output contract với Toàn và Vương.
- [ ] **D-09 [P0]** Tổng hợp `SUBMISSIONS/MINH/RESEARCH_DATA_PLATFORM.md`. Phụ thuộc: D-01 đến D-08. Hoàn thành khi có kết luận và đề xuất POC.

## Deliverables

- Data source inventory.
- Customer 360 schema.
- User-item interaction schema.
- Identity resolution rules.
- Data quality checklist.
- Data pipeline diagram.
- Kiến trúc tối thiểu cho POC.
- `RESEARCH_DATA_PLATFORM.md`.

## Acceptance Criteria Sprint

- [ ] Schema đủ tạo customer profile và interaction dataset.
- [ ] Quy tắc merge customer có thể giải thích và kiểm tra.
- [ ] Output contract đáp ứng feature engineering và recommendation.
- [ ] Kiến trúc ưu tiên batch và công cụ đơn giản nếu chưa cần real-time.
- [ ] Tài liệu đã được một thành viên AI review.
