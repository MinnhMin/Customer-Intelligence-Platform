# Context: Team C Mock Preview

## Mục đích

Bộ này giúp Team C phát triển client và luồng hiển thị AI Concierge song song
với Team B. Đây là contract preview, không phải Customer Intelligence backend
production.

## Phạm vi API

Chỉ có hai route:

```text
GET /v1/customer/{id}/summary
GET /v1/customer/{id}/recommendation
```

Không thêm `/insight`, `/profile`, `/segment`, `/score` hoặc `/segments` vì
Team C hiện chỉ yêu cầu summary và recommendation.

## Cái gì đã có căn cứ từ Sprint 1?

- Customer Profile và canonical `customer_id`.
- Customer Feature Dataset với booking, revenue, recency và favorite hotel.
- Data Quality Report, audit event và xử lý record lỗi.
- RFM experimental với ba thành phần Recency, Frequency và Monetary; điểm tổng
  có dải `3..15`.

Các nội dung trên đã được kiểm tra bằng contract-backed mock/test của Sprint 1.
Team A live API và production data chưa được smoke test hoặc đối soát.

## Cái gì chỉ là preview?

Score/tier và recommendation trong response là fixture tổng hợp để Team C
kiểm tra mapping, loading, fallback và error handling. `score_scale`,
`formula_version`, `data_version` và `rule_version` phải được đọc từ response,
không hard-code vào business logic.

Customer Score, Segmentation, Recommendation rules và AI Concierge integration
chưa phải output production của Sprint 1. Các giá trị trong mock có thể thay đổi
khi Business Rule Sprint 2/3 được Lead phê duyệt.

Không dùng rule `booking_count = 0 -> New Customer`: Sprint 1 đã ghi rõ
`booking_count = 0` không đồng nghĩa customer chưa từng đặt phòng.

## Quy tắc tích hợp cho Team C

- Giữ client theo envelope `success/message/data`.
- Xử lý HTTP `400`, `404` và `500`.
- Hiển thị recommendation theo `rank`.
- Có nhánh `SYSTEM_FALLBACK` khi `evidence.outcome` là
  `NO_ELIGIBLE_RULE_MATCHED`.
- Không dùng score/tier/recommendation mock để ra quyết định kinh doanh.
