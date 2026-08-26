"""Dashboard pagination driven through real Streamlit interaction, not through paginate().

``tests/dashboard/test_dashboard.py`` already covers the pure slice: given a list, a page
number and a size, ``paginate()`` returns the right window, labels and flags. Those tests
pass whether or not a click ever reaches that function.

What they cannot see is the widget layer between the click and the slice: whether each
button is bound to its own key, whether the callback writes the page its own table reads,
and whether the two paginated tables on the Overview screen keep separate state. Both
tables render the same two labels ("Trang trước" / "Trang sau"), so that separation rests
entirely on the widget keys.

These tests render the two real render functions through ``AppTest`` and click the real
buttons. Data is synthetic and PII-free, built in memory; no artifact, no file under
``data/`` and no network is involved.
"""

import hashlib
import json
from decimal import Decimal
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from customer_intelligence.dashboard.aggregations import TopCustomer, TopCustomers
from customer_intelligence.dashboard.presentation import (
    DEFAULT_VIP_PAGE_SIZE,
    TOP_CUSTOMER_PAGE_SIZE,
)

# Dashboard widget wiring over synthetic rows; offline and daemon-free.
pytestmark = pytest.mark.integration_api

ROOT = Path(__file__).resolve().parents[2]

# Enough rows that each table has several pages at its own page size: 25 VIPs is 2 pages of
# 20, and 25 top customers is 3 pages of 10. The differing page counts are deliberate --
# they make a leak between the two paginators visible instead of coincidentally consistent.
VIP_COUNT = 25
TOP_COUNT = 25

VIP_PAGE_KEY = "vip_list_page"
VIP_PAGE_SIZE_KEY = "vip_list_page_size"
TOP_PAGE_KEY = "top_customers_page"


def _vip_rows(count: int) -> list[dict]:
    """VIP rows in the shape vip_list() publishes: score descending, id ascending."""
    return [
        {
            "customer_id": customer_id,
            "segment": "VIP",
            "customer_score": 100 - customer_id,
            "recency_score": 5,
            "frequency_score": 5,
            "monetary_score": 5,
            "rule_id": "SEG_VIP",
        }
        for customer_id in range(1, count + 1)
    ]


def _top_customers(count: int) -> TopCustomers:
    """Revenue ranking rows, already in the order top_customers_by_revenue() emits."""
    return TopCustomers(
        rows=[
            TopCustomer(
                customer_id=customer_id,
                segment="VIP",
                total_revenue=Decimal(str((count - customer_id + 1) * 100)),
                customer_score=100 - customer_id,
            )
            for customer_id in range(1, count + 1)
        ],
        excluded_unknown_revenue=0,
    )


def _overview_tables(vips, display_names, top_customers) -> None:
    """The two paginated tables of the Overview screen, rendered by the real functions.

    AppTest re-extracts this body into a script and re-executes it on every rerun, the way
    Streamlit re-executes app.py -- so it can only use its arguments and its own imports,
    and the rows are built by the caller and passed in.
    """
    from customer_intelligence.dashboard.app import _render_top_customers, _render_vip

    _render_vip(vips, display_names)
    _render_top_customers(top_customers, display_names)


def _run(vip_count: int = VIP_COUNT, top_count: int = TOP_COUNT) -> AppTest:
    vips = _vip_rows(vip_count)
    display_names = {
        row["customer_id"]: f"Demo Customer {row['customer_id']:03d}" for row in vips
    }
    app = AppTest.from_function(
        _overview_tables, args=(vips, display_names, _top_customers(top_count))
    )
    app.run(timeout=30)
    assert not app.exception
    return app


def _rerun(app: AppTest) -> AppTest:
    app.run(timeout=30)
    assert not app.exception
    return app


def _texts(app: AppTest) -> list[str]:
    return [element.value for element in app.markdown]


def _range_label(app: AppTest, noun: str) -> str:
    """The 'Hiển thị x–y / n <noun>' line the table above the controls writes.

    Matched on the exact trailing noun, not on a substring: the revenue ranking counts
    "khách" and the VIP list counts "khách VIP", so `noun in text` picks up both and would
    quietly read the wrong table's label.
    """
    suffix = f" {noun}"
    matches = [
        text for text in _texts(app) if text.startswith("Hiển thị") and text.endswith(suffix)
    ]
    assert len(matches) == 1, f"expected one range label for {noun!r}, got {matches}"
    return matches[0]


def _ranks(app: AppTest, index: int) -> list[int]:
    return [int(rank) for rank in app.dataframe[index].value["Hạng"].tolist()]


def _customer_ids(app: AppTest, index: int) -> list[int]:
    return [int(cid) for cid in app.dataframe[index].value["Customer ID"].tolist()]


# Render order inside _overview_tables: VIP table first, revenue table second.
VIP_TABLE = 0
TOP_TABLE = 1


# --- Top Customers --------------------------------------------------------------------


def test_top_customers_next_click_advances_rows_ranks_and_range_label():
    app = _run()

    assert _ranks(app, TOP_TABLE) == list(range(1, TOP_CUSTOMER_PAGE_SIZE + 1))
    assert _customer_ids(app, TOP_TABLE) == list(range(1, 11))
    assert _range_label(app, "khách") == "Hiển thị 1–10 / 25 khách"

    app.button(key="top_next").click()
    _rerun(app)

    # Rank keeps the customer's position in the full ranking, so page 2 starts at 11 --
    # it does not restart the numbering per page.
    assert _ranks(app, TOP_TABLE) == list(range(11, 21))
    assert _customer_ids(app, TOP_TABLE) == list(range(11, 21))
    assert _range_label(app, "khách") == "Hiển thị 11–20 / 25 khách"
    assert app.session_state[TOP_PAGE_KEY] == 2


def test_top_customers_previous_click_returns_to_the_page_it_came_from():
    app = _run()

    app.button(key="top_next").click()
    _rerun(app)
    app.button(key="top_prev").click()
    _rerun(app)

    assert app.session_state[TOP_PAGE_KEY] == 1
    assert _customer_ids(app, TOP_TABLE) == list(range(1, 11))
    assert _range_label(app, "khách") == "Hiển thị 1–10 / 25 khách"


def test_top_customers_controls_are_disabled_at_both_ends():
    app = _run()

    # First page: there is nowhere back to go.
    assert app.button(key="top_prev").disabled is True
    assert app.button(key="top_next").disabled is False

    app.button(key="top_next").click()
    _rerun(app)
    assert app.button(key="top_prev").disabled is False
    assert app.button(key="top_next").disabled is False

    # Last page (25 rows at size 10 -> 3 pages): there is nowhere forward to go.
    app.button(key="top_next").click()
    _rerun(app)
    assert app.session_state[TOP_PAGE_KEY] == 3
    assert app.button(key="top_prev").disabled is False
    assert app.button(key="top_next").disabled is True
    assert _customer_ids(app, TOP_TABLE) == list(range(21, 26))


# --- VIP ------------------------------------------------------------------------------


def test_vip_controls_appear_only_once_the_list_outgrows_one_page():
    """Below one page the controls would only ever be disabled, so they are not rendered.

    This is also what makes the VIP interaction tests need more than 20 rows: on the
    reconciliation fixture's 5 VIPs there is no control to click at all.
    """
    single_page = _run(vip_count=DEFAULT_VIP_PAGE_SIZE)
    assert [button.key for button in single_page.button] == ["top_prev", "top_next"]
    assert not single_page.selectbox

    paged = _run(vip_count=DEFAULT_VIP_PAGE_SIZE + 1)
    assert {"vip_prev", "vip_next"} <= {button.key for button in paged.button}
    assert paged.selectbox(key=VIP_PAGE_SIZE_KEY) is not None


def test_vip_next_and_previous_move_the_vip_page():
    app = _run()

    assert _customer_ids(app, VIP_TABLE) == list(range(1, 21))
    assert _range_label(app, "khách VIP") == "Hiển thị 1–20 / 25 khách VIP"
    assert app.button(key="vip_prev").disabled is True

    app.button(key="vip_next").click()
    _rerun(app)

    assert app.session_state[VIP_PAGE_KEY] == 2
    assert _customer_ids(app, VIP_TABLE) == list(range(21, 26))
    assert _ranks(app, VIP_TABLE) == list(range(21, 26))
    assert _range_label(app, "khách VIP") == "Hiển thị 21–25 / 25 khách VIP"
    assert app.button(key="vip_next").disabled is True

    app.button(key="vip_prev").click()
    _rerun(app)

    assert app.session_state[VIP_PAGE_KEY] == 1
    assert _customer_ids(app, VIP_TABLE) == list(range(1, 21))


def test_changing_vip_page_size_returns_to_the_first_page():
    """A reader on page 2 of 2 must not land on a page that no longer exists."""
    app = _run()

    app.button(key="vip_next").click()
    _rerun(app)
    assert app.session_state[VIP_PAGE_KEY] == 2

    # 25 VIPs at size 10 is 3 pages; page 2 would still be valid, so a passing assertion
    # here has to come from the reset, not from clamping.
    app.selectbox(key=VIP_PAGE_SIZE_KEY).select(10).run(timeout=30)
    assert not app.exception

    assert app.session_state[VIP_PAGE_KEY] == 1
    assert _customer_ids(app, VIP_TABLE) == list(range(1, 11))
    assert _range_label(app, "khách VIP") == "Hiển thị 1–10 / 25 khách VIP"


# --- the two paginators are independent -----------------------------------------------


def test_each_paginator_carries_its_own_widget_key():
    app = _run()

    keys = [button.key for button in app.button]
    assert keys == ["vip_prev", "vip_next", "top_prev", "top_next"]
    # No auto-generated ids: every paginator button is addressable by name, so its state
    # binding cannot shift when its label, type or width changes.
    assert all(key is not None for key in keys)
    assert len(set(keys)) == len(keys)
    assert VIP_PAGE_KEY != TOP_PAGE_KEY


def test_paging_the_vip_list_leaves_the_revenue_ranking_where_it_was():
    """The property the separate keys exist for, asserted from both directions."""
    app = _run()

    app.button(key="top_next").click()
    _rerun(app)
    app.button(key="top_next").click()
    _rerun(app)
    assert app.session_state[TOP_PAGE_KEY] == 3
    assert app.session_state[VIP_PAGE_KEY] == 1

    app.button(key="vip_next").click()
    _rerun(app)

    assert app.session_state[VIP_PAGE_KEY] == 2
    # The revenue ranking did not move, and still shows its own last page.
    assert app.session_state[TOP_PAGE_KEY] == 3
    assert _customer_ids(app, TOP_TABLE) == list(range(21, 26))
    assert _customer_ids(app, VIP_TABLE) == list(range(21, 26))
    # Same rows by coincidence of the fixture sizes; the labels prove they are two tables
    # counting different things at different page sizes.
    assert _range_label(app, "khách VIP") == "Hiển thị 21–25 / 25 khách VIP"
    assert _range_label(app, "khách") == "Hiển thị 21–25 / 25 khách"


def test_changing_the_vip_page_size_does_not_reset_the_revenue_ranking():
    app = _run()

    app.button(key="top_next").click()
    _rerun(app)
    assert app.session_state[TOP_PAGE_KEY] == 2

    app.selectbox(key=VIP_PAGE_SIZE_KEY).select(50).run(timeout=30)
    assert not app.exception

    # _reset_vip_page must touch the VIP page only.
    assert app.session_state[VIP_PAGE_KEY] == 1
    assert app.session_state[TOP_PAGE_KEY] == 2
    assert _customer_ids(app, TOP_TABLE) == list(range(11, 21))


# --- switching screens, through the real entry point -----------------------------------
#
# `_select_view` resets the VIP page, but only when the view actually changes. Both halves
# matter to a reader: leaving Overview and coming back should not strand them mid-list, and
# clicking the screen they are already on should not throw them back to page 1.
#
# These run `app.py` itself rather than a helper that renders the VIP table unconditionally.
# That distinction is the point: in `main()` the VIP table exists only on Overview, so a
# harness that always renders it cannot show the controls disappearing on the way out, and
# would report "came back to page 1" even for a build that never left.

APP_PATH = ROOT / "src" / "customer_intelligence" / "dashboard" / "app.py"

SOURCE_RUN_ID = "view-switch-source"
SCORE_RUN_ID = "view-switch-score"
RULE_VERSION = "s2-segmentation-draft-v1"
FORMULA_VERSION = "sprint2-score-rfm-v1"
AS_OF_DATE = "2026-08-24"
DATA_VERSION = "sprint1"


def _write_json(path: Path, rows: list[dict]) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(rows, ensure_ascii=False, indent=2).encode("utf-8")
    path.write_bytes(payload)
    return payload


def _published_workspace(tmp_path: Path, vip_count: int = VIP_COUNT) -> tuple[Path, Path]:
    """A published Sprint 1 + Sprint 2 snapshot whose VIP list is long enough to page.

    The shared reconciliation fixture publishes five VIPs, and the VIP controls only render
    above twenty, so this builds its own rows. Synthetic and PII-free: ids, a display name
    and scores, nothing else.
    """
    output_dir = tmp_path / "output"
    report_dir = tmp_path / "reports"

    customer_ids = list(range(1, vip_count + 1))
    _write_json(
        output_dir / SOURCE_RUN_ID / "customer_dataset.json",
        [
            {"customer_id": cid, "name": f"Demo Customer {cid:03d}", "gender": None,
             "nationality": None, "created_at": None, "updated_at": None}
            for cid in customer_ids
        ],
    )
    _write_json(
        output_dir / SOURCE_RUN_ID / "customer_feature_dataset.json",
        [
            {"customer_id": cid, "booking_count": 5, "total_revenue": "350.00",
             "avg_spending": "70.00", "first_booking_date": "2026-01-10",
             "last_booking_date": "2026-07-20", "days_since_last_booking": 3,
             "favorite_hotel_id": 10, "favorite_location": "Da Nang",
             "as_of_date": AS_OF_DATE, "data_version": DATA_VERSION}
            for cid in customer_ids
        ],
    )

    score_path = output_dir / "sprint2" / SCORE_RUN_ID / "customer_score_dataset.json"
    score_bytes = _write_json(
        score_path,
        [
            {
                "run_id": SCORE_RUN_ID, "customer_id": cid, "segment": "VIP",
                "rule_id": "SEG_VIP", "rule_version": RULE_VERSION, "secondary_flags": [],
                "explanation": "Synthetic VIP row.", "as_of_date": AS_OF_DATE,
                "data_version": DATA_VERSION, "recency_score": 5, "frequency_score": 4,
                "monetary_score": 4, "engagement_score": None,
                # Descending score, so the published order is stable and page 2 is a
                # different set of ids rather than a reshuffle of the same ones.
                "customer_score": 100 - cid, "score_basis": "RFM_ONLY",
                "active_components": ["R", "F", "M"], "formula_version": FORMULA_VERSION,
            }
            for cid in customer_ids
        ],
    )
    _write_json(
        report_dir / "sprint2" / SCORE_RUN_ID / "score_dataset_result.json",
        [{
            "run_id": SCORE_RUN_ID, "source_run_id": SOURCE_RUN_ID, "status": "COMPLETE",
            "dataset_path": f"sprint2/{SCORE_RUN_ID}/customer_score_dataset.json",
            "dataset_checksum": hashlib.sha256(score_bytes).hexdigest(),
            "valid_count": vip_count, "quarantined_count": 0,
        }],
    )
    return output_dir, report_dir


def _run_dashboard(tmp_path: Path, monkeypatch) -> AppTest:
    output_dir, report_dir = _published_workspace(tmp_path)
    monkeypatch.setenv("OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("REPORT_DIR", str(report_dir))
    monkeypatch.setenv("SOURCE_RUN_ID", SOURCE_RUN_ID)
    monkeypatch.setenv("SCORE_DATASET_RUN_ID", SCORE_RUN_ID)
    monkeypatch.delenv("RECOMMENDATION_DATASET_RUN_ID", raising=False)
    monkeypatch.delenv("ARTIFACT_BUCKET", raising=False)

    app = AppTest.from_file(str(APP_PATH))
    app.run(timeout=60)
    assert not app.exception
    return app


def _vip_controls_present(app: AppTest) -> bool:
    return any(button.key == "vip_next" for button in app.button)


def test_the_vip_controls_only_exist_on_the_overview_screen(tmp_path, monkeypatch):
    """The premise the reset test rests on: leaving Overview really does unmount them."""
    app = _run_dashboard(tmp_path, monkeypatch)
    assert _vip_controls_present(app)

    app.button(key="nav_view_1").click().run(timeout=60)
    assert not app.exception

    assert not _vip_controls_present(app)


def test_leaving_overview_and_returning_restarts_the_vip_list_at_page_one(tmp_path, monkeypatch):
    """A reader who comes back should land at the top, not mid-list."""
    app = _run_dashboard(tmp_path, monkeypatch)

    app.button(key="vip_next").click().run(timeout=60)
    assert not app.exception
    assert app.session_state[VIP_PAGE_KEY] == 2

    app.button(key="nav_view_1").click().run(timeout=60)
    assert not _vip_controls_present(app)

    app.button(key="nav_view_0").click().run(timeout=60)
    assert not app.exception

    assert app.session_state[VIP_PAGE_KEY] == 1
    assert _vip_controls_present(app)


def test_clicking_the_screen_already_open_leaves_the_vip_page_alone(tmp_path, monkeypatch):
    """The no-op case the callback documents: same view in, same page out."""
    app = _run_dashboard(tmp_path, monkeypatch)

    app.button(key="vip_next").click().run(timeout=60)
    assert app.session_state[VIP_PAGE_KEY] == 2

    # Overview is already the active screen.
    app.button(key="nav_view_0").click().run(timeout=60)
    assert not app.exception

    assert app.session_state[VIP_PAGE_KEY] == 2
    assert _vip_controls_present(app)
