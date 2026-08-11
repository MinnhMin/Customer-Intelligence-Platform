# S2-C360-06 JSON Rule Engine Experiment

| Thuộc tính | Giá trị |
|---|---|
| Trạng thái | Experimental, JSON-only |
| Mục đích | Chứng minh rule, precedence và fallback thay đổi từ config mà không sửa source |
| Config | [segmentation_rules_experiment.json](segmentation_rules_experiment.json) |
| Không thay thế | `segment_customer()` và logic Sprint 2 đã phê duyệt |

## 1. Phạm vi

Prototype đọc JSON bằng Python standard library, validate toàn bộ config rồi
đánh giá facts đã được tính từ trước. Nó không tính RFM/profile age, không gọi
pipeline/API/Dashboard và không có YAML, CLI, reload hay rollback.

## 2. Config và precedence

Config mẫu có năm rule chuyên biệt theo thứ tự:

1. `SEG_CHURN_RISK` -> Churn Risk
2. `SEG_VIP` -> VIP
3. `SEG_HIGH_VALUE` -> High Value
4. `SEG_NEW_CUSTOMER` -> New Customer
5. `SEG_INACTIVE` -> Inactive

Không có rule chuyên biệt nào khớp thì fallback trả:

```json
{"rule_id": "SEG_POTENTIAL_FALLBACK", "segment": "Potential"}
```

Mọi condition trong cùng rule dùng AND. Rule đầu tiên khớp trong `precedence`
thắng, nên facts vừa đạt Churn Risk và VIP trả Churn Risk.

Root JSON gồm `version`, `precedence`, `rules`, `fallback`. Mỗi rule có
`segment`, `conditions`, `explanation_template`; mỗi condition có `field`,
`operator`, và `value` trừ `is_null`. Operator hỗ trợ: `eq`, `gt`, `gte`,
`lte`, `is_null`.

## 3. Sử dụng

```python
from customer_intelligence.experiments.rule_engine import (
    evaluate_rules,
    load_rule_config,
)

config = load_rule_config("docs/sprint2/vuong020304/segmentation_rules_experiment.json")
result = evaluate_rules(config, {
    "has_valid_booking": True,
    "recency_days": 10,
    "rfm_sum": 10,
    "m_score": 3,
    "frequency_cnt": 5,
    "profile_age_days": 100,
    "booking_count": 5,
    "avg_spending": "100.00",
})
assert result["rule_id"] == "SEG_VIP"
```

Output luôn có `rule_id`, `rule_version`, `segment`, và `explanation`.

## 4. Thay đổi config không sửa source

Với facts ví dụ ở trên, `SEG_VIP` khớp vì condition `rfm_sum gte 10`.
Đổi `value` của condition đó thành `11` trong một bản sao JSON hợp lệ, load lại
config và evaluate cùng facts sẽ trả Potential. Không có thay đổi Python source
code; test `test_changed_json_threshold_changes_result` chứng minh hành vi này.

## 5. Validation và lỗi

`load_rule_config()` từ chối JSON malformed, duplicate key ở mọi object và
non-standard JSON constants `NaN`, `Infinity`, `-Infinity`; root field
thừa/thiếu, precedence trùng, rule không khớp precedence, `fallback.rule_id`
trùng rule thường, operator không hỗ trợ, condition thiếu field, template sai
cú pháp/positional placeholder và fallback thiếu field. Placeholder chỉ được
tham chiếu keyword facts identifier như `{rfm_sum}`; `{}` và `{0}` bị từ chối
khi load. Mỗi lỗi có path, ví dụ:

```text
rules.SEG_VIP.conditions[0].operator: unsupported operator 'between'
```

`evaluate_rules()` từ chối missing fact thay vì bỏ rule hoặc dùng fallback sai:

```text
rules.SEG_CHURN_RISK.conditions[0].field: missing fact 'has_valid_booking'
```

Nếu `explanation_template` tham chiếu facts không có, evaluator cũng báo path
của template. Đây là lựa chọn có chủ đích cho thử nghiệm Sprint 2; không có
`NOT_EVALUATED_MISSING_FEATURE` của Rule Processor Sprint 3.

## 6. Giới hạn

Config là experimental và có rule representation tối thiểu. Nó không thay thế
approved segmentation rule, không đọc YAML, không phải production rule loader,
và không cung cấp reload/rollback hay integration runtime. Các khả năng đó là
phạm vi Sprint 3.
