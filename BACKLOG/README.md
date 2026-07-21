# Customer 360 & Recommendation Research Backlog

## Mục Tiêu

Backlog tổ chức giai đoạn research cho team 3 người trước khi chốt và triển khai POC.

```text
Sprint 0: Chốt phạm vi và thuật ngữ
    -> Sprint 1: Research song song theo chuyên môn
    -> Sprint 2: Ghép thiết kế và chọn baseline
    -> Product Backlog: Triển khai sau research
```

## Owner

| Owner | Vai trò | Phạm vi |
|---|---|---|
| Minh | Data/DevOps | Customer 360, schema, identity resolution, pipeline, data quality |
| Toàn | AI | Feature engineering, RFM, segmentation |
| Vương | AI | Recommendation algorithms, ranking, cold start, evaluation |

## Danh Sách Backlog

| Thứ tự | File | Nội dung | Thời lượng |
|---|---|---|---|
| 1 | [SPRINT_0_SCOPE.md](SPRINT_0_SCOPE.md) | Chốt use case, glossary, dữ liệu tối thiểu | 0.5-1 ngày |
| 2A | [SPRINT_1_DATA_DEVOPS.md](SPRINT_1_DATA_DEVOPS.md) | Customer 360 Data Platform | 3-5 ngày, song song |
| 2B | [SPRINT_1_AI_SEGMENT.md](SPRINT_1_AI_SEGMENT.md) | Customer Intelligence & Segmentation | 3-5 ngày, song song |
| 2C | [SPRINT_1_AI_RECOMMENDATION.md](SPRINT_1_AI_RECOMMENDATION.md) | Recommendation Algorithms | 3-5 ngày, song song |
| 3 | [SPRINT_2_INTEGRATION.md](SPRINT_2_INTEGRATION.md) | Review, ghép pipeline, chọn POC | 2-3 ngày |
| 4 | [PRODUCT_BACKLOG.md](PRODUCT_BACKLOG.md) | Công việc triển khai sau research | Chưa lập lịch |

## Nơi Nộp Bài

Xem quy ước và đường dẫn tại [`../SUBMISSIONS/README.md`](../SUBMISSIONS/README.md).

- Minh: `SUBMISSIONS/MINH/RESEARCH_DATA_PLATFORM.md`
- Toàn: `SUBMISSIONS/TOAN/RESEARCH_CUSTOMER_INTELLIGENCE.md`
- Vương: `SUBMISSIONS/VUONG/RESEARCH_RECOMMENDATION_ALGORITHMS.md`
- Cả team: `SUBMISSIONS/SHARED/`

## Trạng Thái

- `BACKLOG`: Chưa sẵn sàng.
- `TODO`: Có thể bắt đầu.
- `IN PROGRESS`: Đang thực hiện.
- `BLOCKED`: Đang bị chặn.
- `REVIEW`: Chờ review.
- `DONE`: Đạt acceptance criteria.
- `DEFERRED`: Hoãn khỏi phạm vi hiện tại.

## Definition Of Done

Một task được đánh dấu `DONE` khi:

- Có output được lưu trong workspace.
- Có ví dụ gắn với khách sạn/resort.
- Có kết luận, không chỉ tổng hợp lý thuyết.
- Assumption, dependency và giới hạn được ghi rõ.
- Đã được ít nhất một thành viên khác review.

Một sprint hoàn thành khi:

- Tất cả acceptance criteria đều đạt.
- Không còn task P0 ở trạng thái chưa hoàn thành.
- Blocker còn lại đã thành open question và có owner.
- Output dùng được làm input cho sprint kế tiếp.
