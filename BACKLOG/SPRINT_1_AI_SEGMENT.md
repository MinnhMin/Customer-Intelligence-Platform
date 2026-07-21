# Sprint 1: Customer Intelligence & Segmentation

**Owner:** Toàn  
**Nộp bài tại:** [`../SUBMISSIONS/TOAN/RESEARCH_CUSTOMER_INTELLIGENCE.md`](../SUBMISSIONS/TOAN/RESEARCH_CUSTOMER_INTELLIGENCE.md)  
**Thời lượng:** 3-5 ngày, làm song song với hai backlog Sprint 1 khác.

## Checklist

- [ ] **A-01 [P0]** Lập feature dictionary từ booking, stay, transaction và interaction. Phụ thuộc: S0-03, bản nháp D-02. Hoàn thành khi mỗi feature có nguồn, công thức và thời điểm tính.
- [ ] **A-02 [P0]** Thiết kế RFM cho ngành khách sạn. Phụ thuộc: A-01. Hoàn thành khi có định nghĩa, cách tính và hạn chế.
- [ ] **A-03 [P0]** So sánh rule-based segmentation và clustering. Phụ thuộc: A-01. Hoàn thành khi có trade-off về dữ liệu, giải thích, phức tạp và ổn định.
- [ ] **A-04 [P1]** Khảo sát K-Means đủ để quyết định có dùng hay không. Phụ thuộc: A-03. Hoàn thành khi nêu preprocessing, cách chọn số cluster và metric.
- [ ] **A-05 [P0]** Đề xuất 3-5 customer segments cho use case chung. Phụ thuộc: A-02, A-03. Hoàn thành khi mỗi segment có điều kiện, đặc điểm và giá trị.
- [ ] **A-06 [P0]** Xác định feature và segment cung cấp cho recommendation. Phụ thuộc: A-01, A-05. Hoàn thành khi có output contract cho Vương.
- [ ] **A-07 [P0]** Nghiên cứu data leakage trong customer feature. Phụ thuộc: A-01. Hoàn thành khi có ví dụ hợp lệ và không hợp lệ.
- [ ] **A-08 [P1]** Mô tả cách đánh giá chất lượng segment. Phụ thuộc: A-03, A-05. Hoàn thành khi kết hợp metric kỹ thuật và diễn giải nghiệp vụ.
- [ ] **A-09 [P0]** Tổng hợp `SUBMISSIONS/TOAN/RESEARCH_CUSTOMER_INTELLIGENCE.md`. Phụ thuộc: A-01 đến A-08. Hoàn thành khi có kết luận chọn phương pháp POC.

## Deliverables

- Feature dictionary.
- RFM design.
- Bảng so sánh segmentation.
- Đề xuất segmentation cho POC.
- Customer segment profiles.
- Danh sách feature/segment bàn giao cho Vương.
- Data leakage checklist.
- `RESEARCH_CUSTOMER_INTELLIGENCE.md`.

## Acceptance Criteria Sprint

- [ ] Feature có nguồn dữ liệu và thời điểm tính rõ ràng.
- [ ] Segment có thể diễn giải, không chỉ có nhãn cluster.
- [ ] Có đề xuất rõ dùng rule-based hay clustering cho POC.
- [ ] Feature không dùng dữ liệu tương lai của thời điểm recommendation.
- [ ] Tài liệu đã được Minh và Vương review.
