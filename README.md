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

Pipeline gọi bốn API đọc của Team A:

```text
GET /customers
GET /hotels
GET /bookings
GET /transactions
```

Raw response được lưu thành bốn snapshot và `manifest.json` tại `data/raw/<run_id>/`. Hai dataset Sprint 1 được xuất vào `data/output/<run_id>/`; Data Quality Report hoàn chỉnh nằm tại `data/reports/<run_id>/data_quality_report.json` với trạng thái `COMPLETE`. Bằng chứng tích hợp đầu-cuối được ghi tại [Sprint 1 Integration Evidence](docs/sprint1/vuong020304/sprint1_integration_evidence.md).

PostgreSQL trong `docker-compose.yml` và `storage/` mới là boundary chuẩn bị cho team triển khai; pipeline hiện chưa ghi database.

## Kiểm thử

```powershell
python -m pytest
```

Segmentation, scoring, recommendation, dashboard và public API chưa thuộc phạm vi Sprint 1.
