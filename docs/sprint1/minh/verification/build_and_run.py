"""Sinh fixture 17 case của S1-ANL-03 và chạy pipeline lấy giá trị thực tế.

PowerShell:
    $env:PYTHONPATH = "src"
    python docs/sprint1/minh/verification/build_and_run.py [case_id ...]
    Remove-Item Env:PYTHONPATH

Fixture ghi ra docs/sprint1/minh/verification/case-NN/ để reviewer chạy lại được.
Output pipeline ghi vào thư mục tạm, không đụng output/ của repo.
"""

import json
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

import httpx

from customer_intelligence.clients.team_a import TeamAClient
from customer_intelligence.pipelines.admission import SourceMode
from customer_intelligence.pipelines.sprint1 import run_sprint1

HERE = Path(__file__).parent
AS_OF = date(2026, 7, 23)
TS = "2026-07-23T00:00:00Z"
DEFAULT_TX_CREATED = "2026-05-02T10:00:00+07:00"


def customer(cid):
    return {
        "id": cid, "full_name": f"Khach hang {cid}", "email": f"kh{cid}@seed.internal",
        "phone": f"09100000{cid:02d}", "date_of_birth": "1990-01-01", "gender": "male",
        "nationality": "Vietnamese", "created_at": TS, "updated_at": TS,
    }


def hotel(hid, city):
    return {
        "id": hid, "name": f"Hotel {hid}", "address": "N/A", "city": city,
        "country": "Vietnam", "star_rating": 4, "description": "N/A",
        "created_at": TS, "updated_at": TS,
    }


def booking(bid, cid, hid, status, bdate, total="100.00"):
    return {
        "id": bid, "customer_id": cid, "hotel_id": hid, "promotion_id": None,
        "booking_date": bdate, "check_in": bdate, "check_out": bdate,
        "status": status, "currency": "USD", "total_amount": total,
        "created_at": TS, "updated_at": TS,
    }


def tx(tid, bid, amount, currency="USD", status="paid", created=DEFAULT_TX_CREATED):
    return {
        "id": tid, "booking_id": bid, "payment_method": "credit_card", "amount": amount,
        "currency": currency, "status": status, "provider_ref": None,
        "created_at": created, "updated_at": TS,
    }


DN = "Da Nang"
HN = "Ha Noi"

CASES = {
    1: {"customers": [1], "hotels": [(10, DN)], "bookings": [], "transactions": []},
    2: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [booking(801, 1, 10, "completed", "2026-05-01")],
        "transactions": [tx(901, 801, "50.00")],
    },
    3: {
        "customers": [1], "hotels": [(10, DN), (5, HN)],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01"),
            booking(802, 1, 10, "completed", "2026-06-10"),
            booking(803, 1, 5, "confirmed", "2026-07-20"),
        ],
        "transactions": [tx(901, 801, "60.00"), tx(902, 802, "30.00"), tx(903, 803, "30.00")],
    },
    4: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01"),
            booking(804, 1, 10, "cancelled", "2026-06-01"),
        ],
        "transactions": [tx(901, 801, "50.00"), tx(904, 804, "70.00")],
    },
    5: {
        "customers": [1], "hotels": [(10, DN), (5, HN)],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01"),
            booking(802, 1, 5, "completed", "2026-06-10"),
        ],
        "transactions": [],
    },
    6: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [booking(801, 1, 10, "completed", "2026-05-01")],
        "transactions": [tx(901, 801, "50.00"), tx(905, 801, "1000000", currency="VND")],
    },
    7: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01"),
            booking(802, 1, 10, "completed", "2026-06-10"),
        ],
        "transactions": [tx(901, 801, "50.00"), tx(902, 802, "30.00"), tx(902, 802, "30.00")],
    },
    8: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01"),
            booking(802, 1, 10, "completed", "2026-06-10"),
        ],
        "transactions": [tx(901, 801, "50.00"), tx(902, 802, "30.00"), tx(902, 802, "90.00")],
    },
    9: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01"),
            booking(802, 1, 10, "completed", "2026-06-10"),
        ],
        "transactions": [tx(901, 801, "0.00"), tx(906, 802, "-25.00")],
    },
    10: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [booking(801, 1, 10, "completed", "2026-05-01")],
        "transactions": [tx(901, 801, "50.00"), tx(907, 999, "40.00")],
    },
    11: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01"),
            booking(802, 1, 10, "completed", "2026-06-10"),
        ],
        "transactions": [
            tx(908, 801, "50.00", created="2026-07-23T16:59:59Z"),
            tx(909, 802, "70.00", created="2026-07-23T17:00:00Z"),
        ],
    },
    12: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [booking(801, 1, 10, "completed", "2026-05-01")],
        "transactions": [tx(901, 801, "50.00"), tx(910, 801, "30.00", created="2026-05-02T10:00:00")],
    },
    13: {
        "customers": [1, 2, 3], "hotels": [(10, "   "), (5, " Ha Noi ")],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01"),
            booking(811, 2, 7, "completed", "2026-05-01"),
            booking(821, 3, 5, "completed", "2026-05-01"),
        ],
        "transactions": [],
    },
    14: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01", "100.00"),
            booking(801, 1, 10, "completed", "2026-05-01", "100.00"),
            booking(802, 1, 10, "completed", "2026-06-10", "80.00"),
        ],
        "transactions": [tx(901, 801, "50.00")],
    },
    15: {
        "customers": [1], "hotels": [(10, DN), (5, HN)],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01", "100.00"),
            booking(801, 1, 5, "completed", "2026-05-01", "100.00"),
            booking(802, 1, 10, "completed", "2026-06-10", "80.00"),
        ],
        "transactions": [tx(901, 801, "50.00"), tx(902, 802, "30.00")],
    },
    16: {
        "customers": [1, 2], "hotels": [(10, DN), (5, HN)],
        "bookings": [
            booking(801, 1, 10, "completed", "2026-05-01"),
            booking(802, 1, 10, "completed", "2026-06-10"),
            booking(803, 1, 5, "confirmed", "2026-07-20"),
        ] + [booking(820 + i, 2, 10, "completed", "2026-06-10") for i in range(1, 9)],
        "transactions": [
            tx(901, 801, "40.00"), tx(902, 802, "30.00"), tx(903, 803, "30.00"),
        ] + [tx(920 + i, 820 + i, "1.00") for i in range(1, 5)]
          + [tx(920 + i, 820 + i, "0.25") for i in range(5, 9)],
    },
    17: {
        "customers": [1], "hotels": [(10, DN)],
        "bookings": [booking(801, 1, 10, "confirmed", "2026-08-01")],
        "transactions": [tx(901, 801, "120.00")],
    },
}


def envelope(data):
    return {"success": True, "message": "ok", "data": data}


def write_fixture(case_id):
    spec = CASES[case_id]
    out = HERE / f"case-{case_id:02d}"
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "customers.json": envelope([customer(c) for c in spec["customers"]]),
        "hotels.json": envelope([hotel(h, c) for h, c in spec["hotels"]]),
        "bookings.json": envelope(spec["bookings"]),
        "transactions.json": envelope(spec["transactions"]),
    }
    for name, payload in files.items():
        (out / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def run_case(case_dir):
    def transport(request):
        name = request.url.path.rsplit("/", 1)[-1] + ".json"
        payload = json.loads((case_dir / name).read_text(encoding="utf-8"))
        return httpx.Response(200, json=payload, request=request)

    tmp = Path(tempfile.mkdtemp(prefix="verify-"))
    try:
        with httpx.Client(base_url="http://team-a/api/v1", transport=httpx.MockTransport(transport)) as http:
            with TeamAClient("http://team-a/api/v1", client=http) as client:
                result = run_sprint1(
                    client, tmp / "raw", tmp / "out", tmp / "rep", AS_OF,
                    source_mode=SourceMode.backtest,
                )
        run_id = result["run_id"]
        features = json.loads((tmp / "out" / run_id / "customer_feature_dataset.json").read_text(encoding="utf-8"))
        report = json.loads((tmp / "rep" / run_id / "data_quality_report.json").read_text(encoding="utf-8"))
        return features, report
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


FIELDS = ["booking_count", "total_revenue", "avg_spending", "first_booking_date",
          "last_booking_date", "days_since_last_booking", "favorite_hotel_id", "favorite_location"]


def expected(booking_count, total_revenue, avg_spending, first, last, days, hotel_id, location):
    return (booking_count, total_revenue, avg_spending, first, last, days, hotel_id, location)


EXPECTED = {
    1: {1: expected(0, "0", None, None, None, None, None, None), "issues": {}},
    2: {1: expected(1, "50.00", "50.00", "2026-05-01", "2026-05-01", 83, 10, DN), "issues": {}},
    3: {1: expected(3, "120.00", "40.00", "2026-05-01", "2026-07-20", 3, 10, DN), "issues": {}},
    4: {1: expected(1, "50.00", "50.00", "2026-05-01", "2026-05-01", 83, 10, DN), "issues": {"cancelled_parent_booking": 1}},
    5: {1: expected(2, "0", None, "2026-05-01", "2026-06-10", 43, 5, HN), "issues": {}},
    6: {1: expected(1, "50.00", "50.00", "2026-05-01", "2026-05-01", 83, 10, DN), "issues": {"non_usd_currency": 1}},
    7: {1: expected(2, "80.00", "40.00", "2026-05-01", "2026-06-10", 43, 10, DN), "issues": {"duplicate_transaction_same_contribution": 1}},
    8: {1: expected(2, "50.00", "50.00", "2026-05-01", "2026-06-10", 43, 10, DN), "issues": {"duplicate_transaction_conflicting": 1}},
    9: {1: expected(2, "0.00", "0.00", "2026-05-01", "2026-06-10", 43, 10, DN), "issues": {"invalid_amount": 1}},
    10: {1: expected(1, "50.00", "50.00", "2026-05-01", "2026-05-01", 83, 10, DN), "issues": {"orphan_transaction_booking": 1}},
    11: {1: expected(2, "50.00", "50.00", "2026-05-01", "2026-06-10", 43, 10, DN), "issues": {}},
    12: {1: expected(1, "50.00", "50.00", "2026-05-01", "2026-05-01", 83, 10, DN), "issues": {"invalid_timezone": 1}},
    13: {
        1: expected(1, "0", None, "2026-05-01", "2026-05-01", 83, 10, None),
        2: expected(1, "0", None, "2026-05-01", "2026-05-01", 83, 7, None),
        3: expected(1, "0", None, "2026-05-01", "2026-05-01", 83, 5, HN),
        "issues": {"favorite_hotel_city_missing": 1, "orphan_booking_hotel": 1, "favorite_hotel_unmapped": 1},
    },
    14: {1: expected(2, "50.00", "50.00", "2026-05-01", "2026-06-10", 43, 10, DN), "issues": {"duplicate_booking_same_contribution": 1}},
    15: {1: expected(1, "30.00", "30.00", "2026-06-10", "2026-06-10", 43, 10, DN), "issues": {"duplicate_booking_conflicting": 1, "orphan_transaction_booking": 1}},
    16: {
        1: expected(3, "100.00", "33.33", "2026-05-01", "2026-07-20", 3, 10, DN),
        2: expected(8, "5.00", "0.63", "2026-06-10", "2026-06-10", 43, 10, DN),
        "issues": {},
    },
    17: {1: expected(0, "120.00", "120.00", None, None, None, None, None), "issues": {}},
}


def assert_expected(case_id, features, report):
    expected_case = EXPECTED[case_id]
    actual_features = {
        row["customer_id"]: tuple(row[field] for field in FIELDS)
        for row in features
    }
    expected_features = {
        customer_id: values
        for customer_id, values in expected_case.items()
        if customer_id != "issues"
    }
    assert actual_features == expected_features, f"Case {case_id} feature mismatch"

    report_row = report[0] if isinstance(report, list) else report
    actual_issues = {
        event_type: details["count"]
        for event_type, details in report_row["issue_summary"].items()
    }
    assert actual_issues == expected_case["issues"], f"Case {case_id} DQ mismatch"
    assert report_row["audit_event_count"] == sum(expected_case["issues"].values())


def main():
    ids = [int(a) for a in sys.argv[1:]] or sorted(CASES)
    for case_id in ids:
        case_dir = write_fixture(case_id)
        features, report = run_case(case_dir)
        assert_expected(case_id, features, report)
        print(f"\n===== CASE {case_id} =====")
        for row in features:
            vals = " | ".join(f"{f}={row.get(f)!r}" for f in FIELDS)
            print(f"  customer {row.get('customer_id')}: {vals}")
        rep = report[0] if isinstance(report, list) else report
        print(f"  DQ audit_event_count = {rep.get('audit_event_count')}")
        print(f"  issue_summary        = {json.dumps(rep.get('issue_summary'), ensure_ascii=False)}")
        print(f"  quarantined          = booking {rep.get('quarantined_booking_count')}, "
              f"transaction {rep.get('quarantined_transaction_count')}, "
              f"customer {rep.get('quarantined_customer_count')}")
        print(f"  output rows          = {rep.get('output_row_counts')}")


if __name__ == "__main__":
    main()
