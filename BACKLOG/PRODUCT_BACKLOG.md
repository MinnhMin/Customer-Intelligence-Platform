# Product Backlog Sau Research

Các task này chưa được đưa vào sprint cho đến khi chốt use case và dữ liệu.

## Checklist

- [ ] **P-01 [P0] [Minh]** Chọn và kiểm tra dataset thật hoặc mẫu. Bắt đầu sau S2-08.
- [ ] **P-02 [P0] [Minh]** Xây pipeline cleaning và identity resolution. Phụ thuộc: P-01.
- [ ] **P-03 [P0] [Minh]** Tạo Customer 360 table. Phụ thuộc: P-02.
- [ ] **P-04 [P0] [Toàn]** Tạo feature table và customer segments. Phụ thuộc: P-03.
- [ ] **P-05 [P0] [Vương]** Xây popularity/rule-based baseline. Phụ thuộc: P-03, P-04.
- [ ] **P-06 [P1] [Vương]** Xây content-based recommender. Phụ thuộc: P-05.
- [ ] **P-07 [P0] [Vương]** Xây offline evaluation pipeline. Phụ thuộc: P-05.
- [ ] **P-08 [P0] [Vương]** So sánh baseline và content-based. Phụ thuộc: P-06, P-07.
- [ ] **P-09 [P2] [Vương] [DEFERRED]** Thử collaborative filtering khi đạt điều kiện dữ liệu bên dưới.
- [ ] **P-10 [P1] [Tất cả]** Xây dashboard profile và recommendation. Phụ thuộc: P-08.
- [ ] **P-11 [P1] [Minh, Vương]** Thiết kế serving/inference workflow. Bắt đầu khi có model baseline.
- [ ] **P-12 [P2] [Minh]** Thiết kế monitoring và retraining. Bắt đầu khi có pipeline chạy thử.

## Điều Kiện Dùng Collaborative Filtering Hoặc Matrix Factorization

- [ ] Có đủ user và item.
- [ ] Có đủ interaction trên mỗi user/item.
- [ ] User-item matrix không quá thưa để đánh giá có ý nghĩa.
- [ ] Interaction có timestamp đáng tin cậy.
- [ ] Có thể chia train/test theo thời gian.
- [ ] Mô hình cải thiện kết quả so với baseline đơn giản.

## Luồng Triển Khai Dự Kiến

```text
Dataset
    -> Cleaning & Identity Resolution
    -> Customer 360
    -> Features & Segments
    -> Baseline Recommendation
    -> Offline Evaluation
    -> Content-Based Recommendation
    -> Dashboard / Serving
```
