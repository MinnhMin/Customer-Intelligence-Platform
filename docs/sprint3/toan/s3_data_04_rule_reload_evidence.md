# S3-DATA-04 - Bằng chứng reload và rollback Recommendation Rule

| Trường | Giá trị |
|---|---|
| Task | `S3-DATA-04` - Chứng minh thay đổi rule có hiệu lực mà không sửa source code |
| Owner | Nguyễn Khánh Toàn |
| Trạng thái | `DONE` - acceptance và regression verification đã đạt |
| Contract áp dụng | `recommendation_rule_schema.md` mục 11-12 |
| Source of truth | `recommendation_rules_v1.yaml`; JSON là mirror tương đương |

## Phạm vi kiểm chứng

Acceptance test
`tests/integration/test_sprint3_recommendations.py::test_rule_reload_changes_only_the_configured_offer_and_rollback_restores_output`
chạy Recommendation Pipeline nhiều lần trên cùng một Sprint 1/2 snapshot:

1. Chạy ruleset canonical `1.0` để lấy dataset, ruleset checksum và
   reproducibility checksum baseline.
2. Tạo ruleset hợp lệ `1.1` chỉ bằng config: tăng `version`, đồng bộ
   `fallback.rule_version`, rồi đổi recommendation của một production rule đang
   có match trong snapshot.
3. Chạy lại cùng input và xác nhận chỉ customer do rule mục tiêu chi phối đổi
   recommendation/evidence/explanation; mọi row mang `rule_version = 1.1`.
4. Thử activate candidate `1.2` malformed do
   `fallback.rule_version != version`; validator từ chối toàn bộ candidate,
   active version vẫn là `1.1` và output đang active không đổi.
5. Rollback bằng ruleset canonical `1.0` trên cùng snapshot; ruleset checksum,
   reproducibility checksum và toàn bộ dataset (trừ `run_id`) khớp baseline.

Rule/offer dùng trong test được chọn từ production rule thực sự có match trong
fixture, không hardcode một persona mà fixture có thể không chứa. Offer thay đổi
chỉ tồn tại trong file config tạm của test và không trở thành production rule.

## Bằng chứng không sửa runtime source để kích hoạt rule

Thay đổi của task chỉ gồm acceptance test, tài liệu evidence và tracker. Lệnh
sau phải không có output đối với implementation runtime:

```powershell
git diff -- src/customer_intelligence
```

Rule thay đổi được truyền qua `rules_path` vào pipeline hiện hành. Không có
Business Rule hoặc offer thử nghiệm nào được thêm vào `src/customer_intelligence`.

## Kết quả verification

Focused acceptance:

```text
python -B -m pytest -p no:cacheprovider tests/integration/test_sprint3_recommendations.py::test_rule_reload_changes_only_the_configured_offer_and_rollback_restores_output -q
1 passed
```

Regression suite liên quan:

```text
python -B -m pytest -p no:cacheprovider tests/unit/test_recommendation_rules.py tests/unit/test_recommendation_dataset.py tests/integration/test_sprint3_recommendations.py -q
145 passed
```

## Đối chiếu tiêu chí nghiệm thu

| Tiêu chí | Bằng chứng | Kết quả |
|---|---|---|
| Đổi recommendation trong YAML/JSON hợp lệ và tăng version | Candidate JSON tạm `1.1` sinh từ YAML canonical | PASS |
| Chạy lại cùng input, output đổi đúng phạm vi | Tập customer đổi decision bằng đúng tập customer của target `rule_id` | PASS |
| Không sửa source code để kích hoạt rule | Runtime nhận `rules_path`; diff `src/customer_intelligence` rỗng | PASS |
| Rollback khôi phục output cũ | Ruleset checksum, reproducibility checksum và normalized rows khớp baseline | PASS |
| Config lỗi không thay active version | Candidate `1.2` sai fallback version bị reject; version/output `1.1` được giữ | PASS |
