# Customer Intelligence - Sprint 1

Khung source cho Sprint 1: Customer 360 Foundation.

## Cài đặt

```powershell
python -m pip install -e ".[dev]"
```

## Chạy pipeline

Đặt `TEAM_A_BASE_URL` trong `.env`, sau đó chạy:

```powershell
customer-intelligence run-sprint1 --as-of-date 2026-07-23
```

Pipeline gọi ba API đọc của Team A:

```text
GET /customers
GET /hotels
GET /bookings
```

Raw response được lưu theo `run_id`; hai dataset Sprint 1 được xuất vào `data/output/<run_id>/`. Báo cáo quality dạng khung nằm tại `data/reports/<run_id>/`.

PostgreSQL trong `docker-compose.yml` và `storage/` mới là boundary chuẩn bị cho team triển khai; pipeline hiện chưa ghi database. Data Quality Report cũng được đánh dấu `TEMPLATE_INCOMPLETE` cho đến khi toàn bộ checklist Sprint 1 được triển khai.

## Kiểm thử

```powershell
python -m pytest
```

Transaction API, segmentation, scoring, recommendation, dashboard và public API chưa thuộc skeleton Sprint 1.
