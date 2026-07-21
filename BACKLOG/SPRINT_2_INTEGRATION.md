# Sprint 2: Integration & POC Decision

**Owner:** Tất cả  
**Nộp bài tại:** [`../SUBMISSIONS/SHARED/`](../SUBMISSIONS/SHARED/)  
**Thời lượng:** 2-3 ngày.

## Mục Tiêu

Ghép ba nghiên cứu thành một thiết kế thống nhất, kiểm tra các data contract và chọn phạm vi POC.

## Checklist

- [ ] **S2-01 [P0] [Minh, Toàn]** Review Data Platform và Customer Intelligence. Phụ thuộc: D-09, A-09. Output: Comments đã xử lý.
- [ ] **S2-02 [P0] [Toàn, Vương]** Review Customer Intelligence và Recommendation. Phụ thuộc: A-09, R-12. Output: Comments đã xử lý.
- [ ] **S2-03 [P0] [Vương, Minh]** Review Recommendation và Data Platform. Phụ thuộc: R-12, D-09. Output: Comments đã xử lý.
- [ ] **S2-04 [P0] [Minh, Vương]** Khớp interaction schema với recommendation input. Phụ thuộc: D-02, R-01. Output: Interaction contract.
- [ ] **S2-05 [P0] [Toàn, Vương]** Khớp feature dictionary với model input. Phụ thuộc: A-06, R-01. Output: Feature contract.
- [ ] **S2-06 [P0] [Tất cả]** Vẽ pipeline end-to-end. Phụ thuộc: S2-04, S2-05. Output: Architecture diagram.
- [ ] **S2-07 [P0] [Vương]** Chọn baseline recommendation. Phụ thuộc: S2-06. Output: Decision record.
- [ ] **S2-08 [P0] [Minh]** Chốt dữ liệu tối thiểu và dữ liệu thay thế. Phụ thuộc: S2-06. Output: Data readiness checklist.
- [ ] **S2-09 [P0] [Tất cả]** Chốt phạm vi POC và phase sau. Phụ thuộc: S2-07, S2-08. Output: Scope decision.
- [ ] **S2-10 [P0] [Tất cả]** Tổng hợp `SUBMISSIONS/SHARED/RESEARCH_SUMMARY.md`. Phụ thuộc: S2-01 đến S2-09. Output: Báo cáo chung.
- [ ] **S2-11 [P1] [Tất cả]** Chuẩn bị outline trình bày và demo flow. Phụ thuộc: S2-10. Output: Slide outline và demo script.

## Acceptance Criteria

- [ ] Có pipeline thống nhất từ dữ liệu thô đến recommendation.
- [ ] Input/output giữa ba phần không mâu thuẫn.
- [ ] Có quyết định rõ về baseline cho POC.
- [ ] Có danh sách làm ngay và hoãn sang phase sau.
- [ ] Có báo cáo tổng hợp để trình bày cho stakeholder.
