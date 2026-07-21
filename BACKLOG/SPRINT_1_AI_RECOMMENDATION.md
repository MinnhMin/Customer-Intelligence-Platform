# Sprint 1: Recommendation Algorithms

**Owner:** Vương  
**Nộp bài tại:** [`../SUBMISSIONS/VUONG/RESEARCH_RECOMMENDATION_ALGORITHMS.md`](../SUBMISSIONS/VUONG/RESEARCH_RECOMMENDATION_ALGORITHMS.md)  
**Thời lượng:** 3-5 ngày, làm song song với hai backlog Sprint 1 khác.

## Checklist

- [ ] **R-01 [P0]** Định nghĩa `User`, `Item`, `Interaction`, `Context` cho use case. Phụ thuộc: S0-02, S0-03. Hoàn thành khi có bảng định nghĩa và ví dụ.
- [ ] **R-02 [P0]** Phân biệt explicit và implicit feedback. Phụ thuộc: R-01. Hoàn thành khi có loại interaction và trọng số ban đầu.
- [ ] **R-03 [P0]** Nghiên cứu popularity/rule-based baseline. Phụ thuộc: R-01. Hoàn thành khi có scoring/rule minh họa và lý do cần baseline.
- [ ] **R-04 [P0]** Nghiên cứu content-based filtering. Phụ thuộc: R-01, A-06. Hoàn thành khi có item profile, user profile, similarity và explainability.
- [ ] **R-05 [P0]** Nghiên cứu collaborative filtering. Phụ thuộc: R-01, R-02. Hoàn thành khi so sánh user-based, item-based và yêu cầu dữ liệu.
- [ ] **R-06 [P1]** Nghiên cứu matrix factorization. Phụ thuộc: R-02, R-05. Hoàn thành khi giải thích latent factors, sparsity, cold start và điều kiện dùng.
- [ ] **R-07 [P1]** Nghiên cứu hybrid và context-aware recommendation. Phụ thuộc: R-03, R-04, R-05. Hoàn thành khi có ít nhất hai cách kết hợp và thời điểm dùng.
- [ ] **R-08 [P0]** Nghiên cứu cold start, popularity bias và diversity. Phụ thuộc: R-03 đến R-07. Hoàn thành khi có phương án xử lý user/item mới và item phổ biến.
- [ ] **R-09 [P1]** Thiết kế candidate generation và ranking ở mức khái niệm. Phụ thuộc: R-03 đến R-07. Hoàn thành khi có input, output, filter và rank.
- [ ] **R-10 [P0]** Chọn metric và train/test split theo thời gian. Phụ thuộc: R-01, R-02. Hoàn thành khi có offline/online metrics và cách tránh leakage.
- [ ] **R-11 [P0]** Đề xuất decision tree chọn thuật toán. Phụ thuộc: R-03 đến R-10. Hoàn thành khi dẫn tới baseline phù hợp khi dữ liệu ít.
- [ ] **R-12 [P0]** Tổng hợp `SUBMISSIONS/VUONG/RESEARCH_RECOMMENDATION_ALGORITHMS.md`. Phụ thuộc: R-01 đến R-11. Hoàn thành khi nêu rõ dùng gì cho POC và để gì phase sau.

## Deliverables

- Bảng so sánh thuật toán.
- Định nghĩa recommendation problem.
- Recommendation decision tree.
- Baseline recommendation cho POC.
- Phương án nâng cấp khi dữ liệu tăng.
- Bộ metric và nguyên tắc evaluation.
- Ví dụ gợi ý kèm lý do.
- `RESEARCH_RECOMMENDATION_ALGORITHMS.md`.

## Định Hướng Mặc Định Cho POC

1. Popularity hoặc rule-based làm baseline.
2. Content-based để cá nhân hóa khi dữ liệu interaction còn ít.
3. Collaborative filtering hoặc matrix factorization chỉ khi interaction đủ lớn và đủ dày.
4. Hybrid sau khi đã đánh giá được các mô hình thành phần.

## Acceptance Criteria Sprint

- [ ] Có bảng so sánh thuật toán theo dữ liệu, explainability, cold start và độ phức tạp.
- [ ] Có định nghĩa user, item, interaction và context gắn với khách sạn.
- [ ] Có cách đánh giá offline không dùng dữ liệu tương lai.
- [ ] Có đề xuất baseline cụ thể.
- [ ] Tài liệu đã được Minh và Toàn review.
