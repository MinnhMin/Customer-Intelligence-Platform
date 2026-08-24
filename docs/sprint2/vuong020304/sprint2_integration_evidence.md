# Bằng Chứng Tích Hợp Sprint 2

## Phạm Vi

Tài liệu này là evidence review cho `S2-INT-01`: Customer Profile và Customer
Feature Dataset đi qua pre-validation, scoring RFM-only, segmentation, Customer
Score Dataset, Customer Insight API và Dashboard.

Evidence dùng synthetic fixture, không dùng dữ liệu khách hàng thật. Consumer ở
phần deployment là **designated downstream HTTP consumer** thực hiện request qua
Render, không phải xác nhận tích hợp từ Team C. API Sprint 2 chưa có authentication;
chỉ URL demo chứa synthetic data được public.

## Snapshot Và Artifact

Acceptance pipeline run ngày `2026-08-10` dùng Team A-compatible HTTP mock qua
`TeamAClient`:

| Giá trị | ID / kết quả |
|---|---|
| `SOURCE_RUN_ID` | `20260810T074930Z-169b182f` |
| `PREVALIDATION_RUN_ID` | `20260810T074930Z-8eaa0c6c` |
| `SCORE_DATASET_RUN_ID` | `20260810T074931Z-51d686b8` |
| Validation Report run ID | `20260810T075058Z-09e30305` |
| `as_of_date` | `2026-07-23` |
| `data_version` | `sprint1` |
| Source mode | `http`, Team A mock `http://127.0.0.1:8001/api/v1` |

Fixture tạo 100 Customer Score Dataset rows từ 100 customer, 100 booking, 100 paid
transaction và 15 hotel reference. Phân bố segment:

| VIP | High Value | Potential | New Customer | Churn Risk | Inactive |
|---:|---:|---:|---:|---:|---:|
| 5 | 15 | 30 | 35 | 10 | 5 |

`score_dataset_result.json` của run có `status = COMPLETE`, checksum
`99594ca535529e31ad7b9d2ea02ad4d70dadc52119195a9f9925f36539b45eb0` và
reproducibility checksum
`d30f52f25491f65551d2c16dbd0841379caa0401fe492ff2002e8a838f7dbbab`.

## Pipeline Quality Gates

Reconciliation report của `SCORE_DATASET_RUN_ID=20260810T074931Z-51d686b8` có
`passed = true`; tất cả sáu check đều `PASS` và không có difference:

1. `segment_distribution_vs_dataset`
2. `revenue_distribution_vs_source`
3. `vip_list_vs_dataset`
4. `api_vs_dataset`
5. `segments_catalog_vs_contract`
6. `metadata_consistency`

Validation Report `20260810T075058Z-09e30305` có:

```json
{
  "status": "COMPLETE",
  "validation_status": "PASS",
  "counts": {
    "input_row_count": 100,
    "valid_count": 100,
    "rejected_count": 0,
    "quarantined_count": 0
  },
  "reconciliation": {
    "status": "AVAILABLE",
    "passed": true,
    "failed_checks": []
  }
}
```

`AVAILABLE` ở Validation Report nghĩa là reconciliation artifact đã được nạp;
kết quả quality gate là `reconciliation.passed = true`.

## Render Deployment

Hai Render Web Service đang chạy từ commit `8fd8193` (`fix: pin Render to Python
3.13`):

| Service | URL | Health |
|---|---|---|
| Customer Insight API | `https://customer-intelligence-api-demo.onrender.com` | `GET /health` trả `200` |
| Customer Intelligence Dashboard | `https://customer-intelligence-dashboard-demo.onrender.com` | `GET /_stcore/health` trả `200` |

Render build chạy `scripts/build_render_demo_artifacts.py`. Script chạy fixture
deterministic, loại `email`, `phone`, `birthday` và `date_of_birth` khỏi Customer
Profile, thay tên thành `Demo Customer NNN`, sau đó tính lại dataset checksum.
Mỗi service dùng cùng stable snapshot:

```text
SOURCE_RUN_ID=render-demo-source-v1
SCORE_DATASET_RUN_ID=render-demo-score-v1
as_of_date=2026-07-23
data_version=sprint1
```

Deployment bundle là bản synthetic, deterministic của fixture acceptance; nó dùng
stable run IDs thay cho run IDs runtime nêu ở phần Snapshot. Không commit artifact
được sinh vào Git.

## Downstream HTTP Evidence

Designated downstream HTTP consumer gọi URL API ngày `2026-08-10`. Tất cả request
dùng HTTP thật tới Render và trả `200`.

| Request | HTTP | `generated_at` |
|---|---:|---|
| `GET /customer/1/profile` | 200 | `2026-08-10T09:32:01.915564+00:00` |
| `GET /customer/1/segment` | 200 | `2026-08-10T09:32:03.329993+00:00` |
| `GET /customer/1/score` | 200 | `2026-08-10T09:32:03.334448+00:00` |
| `GET /segments` | 200 | `2026-08-10T09:32:03.332898+00:00` |

### Profile Response Đã Khử Nhạy Cảm

```json
{
  "data": {
    "feature_availability": "AVAILABLE",
    "profile": {
      "customer_id": 1,
      "name": "[REDACTED]",
      "gender": "female",
      "nationality": "Vietnamese",
      "created_at": "2024-05-14T00:00:00+00:00",
      "updated_at": "2024-05-14T00:00:00+00:00"
    },
    "features": {
      "booking_count": 5,
      "total_revenue": "300.00",
      "avg_spending": "60.00",
      "last_booking_date": "2026-07-13",
      "days_since_last_booking": 10,
      "favorite_hotel_id": 1,
      "favorite_location": "Phú Quốc"
    }
  },
  "meta": {
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "run_id": "render-demo-source-v1"
  },
  "error": null
}
```

`email`, `phone`, `birthday`, `date_of_birth`, credential, authorization header và
cookie không được lưu trong evidence.

### Segment Và Score Response

```json
{
  "segment": {
    "customer_id": 1,
    "segment": "VIP",
    "customer_score": 83,
    "secondary_flags": [],
    "rule_id": "SEG_VIP",
    "rule_version": "s2-segmentation-draft-v1",
    "explanation": "Customer đạt RFM sum 13 (>=10), M score 4 (>=3), frequency 5 (>=5) và recency 10 ngày (<=180); đủ điều kiện VIP theo s2-segmentation-draft-v1.",
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "meta_run_id": "render-demo-score-v1"
  },
  "score": {
    "customer_id": 1,
    "recency_score": 5,
    "frequency_score": 4,
    "monetary_score": 4,
    "engagement_score": null,
    "customer_score": 83,
    "score_basis": "RFM_ONLY",
    "active_components": ["R", "F", "M"],
    "formula_version": "sprint2-score-rfm-v1",
    "as_of_date": "2026-07-23",
    "data_version": "sprint1",
    "meta_run_id": "render-demo-score-v1"
  }
}
```

Các field snapshot, `customer_score` và score run ID khớp giữa `/segment` và
`/score`. `/profile.meta.run_id` dùng đúng source run ID. `/segments` trả đúng sáu
segment: Churn Risk, VIP, High Value, New Customer, Inactive và Potential.

## Dashboard Evidence

Vương xác nhận thao tác `Làm mới dữ liệu` trên Render Dashboard hiển thị đủ ba khu
vực trên cùng stable snapshot:

| Khu vực | Kết quả xác nhận |
|---|---|
| Segment Distribution | Tổng 100 customer; phân bố 5/15/30/35/10/5 theo acceptance fixture |
| Revenue by Segment | Tổng `6000.00`; VIP `2400.00`, High Value `1200.00`, Potential `900.00`, New Customer `0`, Churn Risk `1000.00`, Inactive `500.00` |
| VIP List | Có 5 VIP, thứ tự `2, 4, 1, 3, 5` theo `customer_score` giảm dần rồi customer ID tăng dần |

Sidebar hiển thị `render-demo-score-v1`, source run `render-demo-source-v1`,
`as_of_date = 2026-07-23` và `data_version = sprint1`.

## Tái Lập Và Verification

```powershell
pytest tests/deployment/test_render_demo_artifacts.py -q
pytest -q
ruff check scripts/build_render_demo_artifacts.py tests/deployment/test_render_demo_artifacts.py
git diff --check
```

Render build/redeploy dùng Blueprint `render.yaml`. Free tier có thể cold-start sau
15 phút inactivity; request đầu tiên có thể chậm nhưng không thay đổi artifact
synthetic đã được tạo ở build time.

## Giới Hạn

- Đây là synthetic demo, không chứng minh Team A production hay Team C consumer đã
  tích hợp.
- API Sprint 2 chưa có authentication/authorization hoặc rate limit; không deploy dữ
  liệu thật lên URL public này.
- Render Free có thể sleep/restart; evidence không khẳng định SLA hoặc availability
  production.
