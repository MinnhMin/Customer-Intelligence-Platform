# S3-ANL-01 - Contract Alignment Record

| Trường | Giá trị |
|---|---|
| **Task** | `S3-ANL-01` |
| **Trạng thái** | `DRAFT - CHỜ REVIEW`; chưa đủ điều kiện `DONE` |
| **Nguồn chuẩn** | [`team-c-api-contract/openapi.yaml`](../../../team-c-api-contract/openapi.yaml) |
| **Contract đã thống nhất** | [`S3-INT-01`](../vuong020304/customer_intelligence_api_contract_v1.md) |

## 1. Các điểm đã xử lý

| Chủ đề | Quyết định canonical |
|---|---|
| Envelope | `{data, meta, error}` |
| Snapshot metadata | `meta.as_of_date`, `meta.data_version`, `meta.rule_version`, `meta.request_id` |
| Error 409 | `DATA_NOT_READY` |
| Segment | `segment.value` với sáu segment canonical, gồm `New Customer` |
| Recommendation | Tối đa một item, `rank = 1` |
| Fallback | `SYSTEM_FALLBACK`, `NO_ELIGIBLE_RULE_MATCHED`, `evidence.detail`, `GENERAL_OFFER` |
| Score | RFM-only; công thức `ROUND_HALF_UP`; customer chưa booking có `R=F=M=1`, score `0` |
| Customer ID | String ASCII pattern `^[1-9][0-9]*$` |
| OpenAPI ownership | Chỉ `team-c-api-contract/openapi.yaml`; không duy trì draft YAML thứ hai |

Mọi response canonical dùng envelope `{data, meta, error}`; không dùng
`success/message/request_id/data`.

## 2. Không dùng làm contract

- Sprint 2 route không version (`/customer/{id}/profile`, `/segment`, `/score`, `/segments`) không phải public route v1.
- Mock tier cũ `GOLD`, `SILVER`, `BRONZE`, score `3..15` và `SCORE_NOT_READY` không thuộc canonical v1.
- `matched_conditions` và `missing_features` chỉ được sử dụng theo schema canonical đã có; runtime implementation vẫn thuộc `S3-DATA-01`.
- `New Customer` không được suy diễn chỉ từ `booking_count = 0`; upstream phải xác nhận lifecycle.

## 3. Điều kiện chuyển trạng thái

`S3-ANL-01` vẫn giữ `BACKLOG`/`REVIEW` trong tracker. Chưa đánh dấu `DONE`.
Trước khi chuyển trạng thái cần:

- Owner và Team C review `team-c-api-contract/openapi.yaml`.
- `S3-ANL-02` xác nhận runtime response khớp canonical envelope/schema/error.
- `S3-DATA-01` và `S3-DATA-02` cung cấp evidence/output thật cho recommendation.
- Contract test và runtime test cùng pass; test tài liệu riêng không đủ.
