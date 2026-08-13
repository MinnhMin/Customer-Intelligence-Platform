# S3-ANL-01 — Contract Gaps: API Sprint 2 ↔ Mock Team C ↔ API v1 (DRAFT)

| Trường | Giá trị |
|---|---|
| **Task** | `S3-ANL-01` |
| **Owner** | Nguyễn Tuấn Minh |
| **Trạng thái** | `DRAFT — CHỜ REVIEW` |
| **Spec liên quan** | [customer_intelligence_api_v1_draft.md](customer_intelligence_api_v1_draft.md), [customer_intelligence_api_v1_draft.yaml](customer_intelligence_api_v1_draft.yaml) |

Ba nguồn được đối chiếu:

| Ký hiệu | Nguồn | Trạng thái thực tế |
|---|---|---|
| **S2 API** | `src/customer_intelligence/api/` + [customer_insight_api_spec.md](../../sprint2/minh/customer_insight_api_spec.md) | Đã triển khai và chạy được; path **không** version |
| **Mock C** | [team-c-api-contract/openapi.yaml](../../../team-c-api-contract/openapi.yaml) + [CONTEXT.md](../../../team-c-api-contract/CONTEXT.md) | **Preview fixture** cho Team C; score/segment/offer là dữ liệu tổng hợp, **không** phải business rule production |
| **v1 draft** | Tài liệu này + OpenAPI draft | Đề xuất, chưa chốt |

> **Nguyên tắc phân xử:** rule, fallback, offer code/title và `rule_version` lấy
> `S3-C360-02` làm nguồn chuẩn. Mock C **không** được dùng làm business rule
> production. S2 API là contract đang chạy, phải tôn trọng khi bàn về tương thích
> nội bộ nhưng không tự động quyết định shape của v1.

---

## 1. Bảng contract gaps

| ID | Chủ đề | S2 API | Mock C | v1 draft (đề xuất) | Ảnh hưởng | Owner chốt | Điểm mở |
|---|---|---|---|---|---|---|---|
| `GAP-01` | Response envelope | `data` / `meta` / `error` | `success` / `message` / `data` | `success` / `message` / `request_id` / `data` | **Cao** — quyết định toàn bộ client Team C và mọi response của `S3-ANL-02` | Vương + Team C | `OPEN-01` |
| `GAP-02` | `request_id` | Không có | Không có | **Bắt buộc** ở mọi response (success + error), đặt ở envelope | Trung bình — cần cho đối soát log; backlog `S3-ANL-02` yêu cầu | Minh (đề xuất) + Team C | `OPEN-01` |
| `GAP-03` | Vị trí metadata snapshot | Trong `meta` (`as_of_date`, `data_version`, `run_id`, `generated_at`) | Trong `data` (`as_of_date`, `data_version`, `rule_version`) | Trong `data`, trừ `request_id` ở envelope | Cao — đọc sai vị trí là lỗi tích hợp | Vương + Team C | `OPEN-01` |
| `GAP-04` | `run_id` / `generated_at` | Có trong `meta` | Không có | **Không** trả trong v1 (định danh vận hành nội bộ) | Thấp — đối soát vẫn dùng S2 API + dataset | Vương | `OPEN-11` |
| `GAP-05` | Thang điểm score | `customer_score` integer `0..100` | `score.total` number `3..15`, `score_scale: '3..15'` | `score.customer_score` integer `0..100`, `score_scale: '0..100'` | **Cao** — Team C đang hiển thị theo `3..15` | Team C | `OPEN-07` |
| `GAP-06` | `formula_version` | `sprint2-score-rfm-v1` | `sprint1-rfm-experimental-v1` (preview) | `sprint2-score-rfm-v1` (đọc từ dataset, không hard-code) | Trung bình | Vương | — |
| `GAP-07` | Tên hiển thị | `profile.name` (không mask, consumer nội bộ) | `display_name` | `display_name`, **nullable**, CONDITIONAL theo phê duyệt PII | Trung bình — đổi tên field sau là breaking | Vương | `OPEN-09` |
| `GAP-08` | Enum segment | 6 segment chính thức (`VIP`, `High Value`, `Potential`, `New Customer`, `Inactive`, `Churn Risk`) | `GOLD` / `SILVER` / `BRONZE` (preview, không production) | 6 segment chính thức; `label` = `code` cho tới khi có display catalog | **Cao** — client Team C đang map tier preview | Vương + Team C | `OPEN-05` |
| `GAP-09` | Ngữ nghĩa `rule_version` phẳng | Không có field phẳng; `/segment` trả `rule_version` = segmentation | Một `rule_version` phẳng dùng chung cho segment và recommendation (`team-b-mock-v1`) | `data.rule_version` = **ruleset recommendation**; segmentation ở `segment.rule_version`; `/insight` không có `rule_version` phẳng | **Cao** — cùng tên field, khác nghĩa | Vương + Team C | `OPEN-06` |
| `GAP-10` | Endpoint `/insight` | Tách thành `/profile` + `/segment` + `/score` | **Không có** | Có, gộp profile + segment + RFM + feature evidence | Trung bình — chưa rõ Team C có dùng | Team C | `OPEN-02` |
| `GAP-11` | `evidence.matched_conditions`, `evidence.missing_features` | Không áp dụng | **Bắt buộc** trong `RecommendationEvidence` | **Optional, `x-status: PROPOSED`**; chỉ chốt sau khi `S3-DATA-01` xác nhận | **Cao** — mock đang bắt buộc field chưa có nguồn | Vương + Toàn (`S3-DATA-01`) | `OPEN-03` |
| `GAP-12` | Tên field điểm trong evidence | Không áp dụng | `evidence.total_score` (`3..15`) | `evidence.customer_score` (`0..100`) | Cao — đổi cả tên lẫn thang | Team C | `OPEN-07` |
| `GAP-13` | Offer code/title | Không áp dụng | `LUXURY_RESORT_PACKAGE`, `MOCK_TIER_OFFER`, `NO_SPECIALIZED_OFFER` (fixture) | Production matrix `S3-C360-02` §7: `WIN_BACK_OFFER`, `LUXURY_PACKAGE`, `PREMIUM_UPGRADE`, `REACTIVATION_OFFER`, `DISCOVERY_OFFER` | **Cao** — mọi offer code của mock đều khác production | Vương (nguồn chuẩn `S3-C360-02`) | — |
| `GAP-14` | Fallback contract | Không áp dụng | `rule_id: SYSTEM_FALLBACK`, code `NO_SPECIALIZED_OFFER`, `rule_version: team-b-mock-v1`, không có `evidence.detail` | `SYSTEM_FALLBACK`, `rank: 1`, `GENERAL_OFFER` / `Ưu đãi phổ thông`, active `rule_version` (`"1.0"`), `evidence.detail` = `Không có rule đủ điều kiện nào khớp customer.`, explanation đã render | **Cao** — mock lệch chuẩn `S3-C360-02` | Vương | — |
| `GAP-15` | `409 SCORE_NOT_READY` | Có (`/segment`, `/score`) | **Không có** (chỉ `400`/`404`/`500`) | Có ở cả 3 endpoint | **Cao** — client Team C chưa xử lý `409` | Team C | `OPEN-08` |
| `GAP-16` | Mã lỗi cho Recommendation Dataset chưa sẵn sàng | Không áp dụng | Không có | Dùng chung `409 SCORE_NOT_READY` trong draft | Trung bình — không phân biệt nguyên nhân khi vận hành | Vương | `OPEN-08` |
| `GAP-17` | Error object | `error: { code, message, customer_id }` lồng trong envelope; `meta` vẫn có mặt | `code`/`message` phẳng, `data: null` | `code`/`message`/`request_id` phẳng, `data: null`; **không** echo `customer_id` (giảm bề mặt dữ liệu) | Trung bình | Vương + Team C | `OPEN-01` |
| `GAP-18` | Ngôn ngữ | `message` tiếng Anh, `explanation` tiếng Việt | `message` tiếng Anh, explanation tiếng Anh (fixture) | `message` tiếng Anh; `explanation` tiếng Việt vì render từ `explanation_template` của ruleset | Trung bình — AI Concierge hiển thị lẫn hai ngôn ngữ | Team C | `OPEN-10` |
| `GAP-19` | Versioning path | Không version | `/v1` | `/v1` | Thấp — cần chính sách coexistence với S2 API | Vương | `OPEN-11` |
| `GAP-20` | Authentication / timeout / retry | Ngoài phạm vi Sprint 2 | "not part of this mock" | Chưa chốt; `x-authentication-status: PENDING_TEAM_A_CONFIRMATION` | **Cao** cho `S3-DOC-01` | Team A + Team C + Vương | `OPEN-04` |
| `GAP-21` | `feature_availability` (quarantine) | Có ở `/profile` (`AVAILABLE` / `UNAVAILABLE_PREVALIDATION`) | Không có | Không có; customer quarantine trả `404` theo §3.1 | Trung bình — v1 không phân biệt "profile có, feature không" | Vương | `OPEN-11` |

---

## 2. Điều v1 draft **không** lấy từ mock Team C

Ghi lại rõ để tránh hiểu nhầm mock là contract production:

- Tier `GOLD` / `SILVER` / `BRONZE` — không phải segment production.
- Thang điểm `3..15` và `sprint1-rfm-experimental-v1` — preview của Sprint 1.
- Offer `LUXURY_RESORT_PACKAGE`, `MOCK_TIER_OFFER`, `MOCK_GOLD_LUXURY_001`,
  `MOCK_LOW_TIER_OFFER_001`, `NO_SPECIALIZED_OFFER` — fixture tổng hợp.
- `rule_version: team-b-mock-v1` — không phải version ruleset production.
- `evidence.matched_conditions` / `missing_features` **bắt buộc** — mock không
  chứng minh được nguồn dữ liệu; v1 để optional cho tới khi `S3-DATA-01` xác nhận.
- Rule `booking_count = 0 -> New Customer` — CONTEXT.md của Team C đã cấm; v1 giữ
  nguyên lệnh cấm này (`created_at` không được dùng để tự suy diễn New Customer).

---

## 3. Checklist review gửi Cao Đặng Quốc Vương

- [ ] `OPEN-01` — Chốt envelope v1: `success/message/request_id/data` (draft) hay hợp nhất `data/meta/error` như S2 API? (`GAP-01`, `GAP-02`, `GAP-03`, `GAP-17`)
- [ ] `OPEN-05` — `segment.code` giữ chuỗi canonical Sprint 2 (`High Value`) hay bổ sung mã uppercase (`HIGH_VALUE`)? (`GAP-08`)
- [ ] `OPEN-06` — `data.rule_version` phẳng có nghĩa là ruleset recommendation; xác nhận `/insight` không có field này, hoặc đổi tên thành `recommendation_rule_version`. (`GAP-09`)
- [ ] `OPEN-03` — `evidence.matched_conditions` / `missing_features`: giữ optional (draft), nâng thành required, hay bỏ? Cần thống nhất với `S3-DATA-01`. (`GAP-11`)
- [ ] `OPEN-08` — Recommendation Dataset chưa sẵn sàng: dùng chung `409 SCORE_NOT_READY` hay thêm `RECOMMENDATION_NOT_READY`? (`GAP-15`, `GAP-16`)
- [ ] `OPEN-09` — `display_name` có được lộ ra ngoài phạm vi Team B không? Nếu không, field trả `null`. (`GAP-07`)
- [ ] `OPEN-11` — Chính sách coexistence/deprecation giữa 4 endpoint Sprint 2 không version và `/v1`; có cần trả `run_id` / `feature_availability` trong v1 không? (`GAP-04`, `GAP-19`, `GAP-21`)
- [ ] Xác nhận evidence bắt buộc trong `/recommendation` đủ để truy vết theo `S3-C360-01` §7 (segment, segmentation rule metadata, RFM, `customer_score`, `secondary_flags`, `formula_version`, `as_of_date`).
- [ ] Xác nhận fallback trong OpenAPI draft khớp `S3-C360-02` §10 (`SYSTEM_FALLBACK`, `rank: 1`, active `rule_version`, `GENERAL_OFFER` / `Ưu đãi phổ thông`, `NO_ELIGIBLE_RULE_MATCHED`, `detail`, explanation đã render).
- [ ] Xác nhận quy tắc tương thích `/v1` và điều kiện tạo `/v2` (spec §2.3–§2.4).

## 4. Checklist review gửi Team C

- [ ] `OPEN-01` — Client hiện tại đọc envelope nào? Chi phí đổi sang envelope được chốt? (`GAP-01`)
- [ ] `OPEN-02` — Team C có dùng `GET /v1/customer/{id}/insight` trong AI Concierge không? Nếu không, endpoint vẫn phát hành nhưng độ ưu tiên test thấp hơn. (`GAP-10`)
- [ ] `OPEN-07` — Xác nhận đổi từ `score.total` `3..15` sang `score.customer_score` `0..100`, và `evidence.total_score` → `evidence.customer_score`; client cần sửa chỗ nào? (`GAP-05`, `GAP-12`)
- [ ] `OPEN-08` / `GAP-15` — Bổ sung nhánh xử lý `409 SCORE_NOT_READY` (mock hiện chỉ có `400`/`404`/`500`).
- [ ] `GAP-08` — Xác nhận bỏ tier preview `GOLD`/`SILVER`/`BRONZE`, chuyển sang 6 segment chính thức; client không được hard-code enum.
- [ ] `GAP-13`, `GAP-14` — Xác nhận offer code/title production và fallback `GENERAL_OFFER` / `Ưu đãi phổ thông` (mock đang dùng `NO_SPECIALIZED_OFFER`).
- [ ] `OPEN-03` — Client có cần hiển thị `matched_conditions` / `missing_features` không? Nếu có, phải đợi `S3-DATA-01`; nếu không, client không được coi hai field này là bắt buộc. (`GAP-11`)
- [ ] `OPEN-04` — Chốt timeout, chính sách retry an toàn (chỉ `GET` idempotent) và cơ chế authentication khi Team A xác nhận. (`GAP-20`)
- [ ] `OPEN-10` — Chấp nhận `message` tiếng Anh + `explanation` tiếng Việt, hay cần thống nhất một ngôn ngữ? (`GAP-18`)
- [ ] `GAP-02` — Xác nhận Team C log `request_id` để hai bên đối soát khi có sự cố.
- [ ] Xác nhận bộ fixture customer dùng cho contract test tích hợp (`S3-INT-02`).

---

## 5. Trạng thái

Không gap nào trong tài liệu này được coi là đã chốt. `S3-ANL-01` chỉ được chuyển
sang `DONE` sau khi Vương và Team C xác nhận các mục `OPEN-01` … `OPEN-11` và
biên bản thống nhất `S3-INT-01` được ghi nhận.
