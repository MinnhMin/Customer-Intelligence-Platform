"""S1 admission guard: may this run start at all?

Nothing here looks at a record, a metric or a cut-off. The transaction cut-off
keeps its own tests; this module only covers whether a run is admitted.
"""

from datetime import date, datetime, timedelta, timezone

import pytest

from customer_intelligence.pipelines.admission import (
    SNAPSHOT_TIMEZONE,
    AsOfDateNotAdmissible,
    SourceMode,
    check_as_of_date_is_admissible,
    parse_source_mode,
    today_in_snapshot_timezone,
)

# Team A ingestion admission policy: source mode and the as-of date it allows.
pytestmark = [pytest.mark.core_dq, pytest.mark.integration_api]

# A fixed moment, so the tests do not depend on the day they run.
NOW = datetime(2026, 8, 22, 10, 0, tzinfo=SNAPSHOT_TIMEZONE)
TODAY = date(2026, 8, 22)
YESTERDAY = TODAY - timedelta(days=1)
TOMORROW = TODAY + timedelta(days=1)


@pytest.mark.parametrize("as_of_date", [YESTERDAY, TODAY])
def test_live_admits_today_and_earlier(as_of_date):
    """Today is admissible: the snapshot date may be the day in progress."""
    assert check_as_of_date_is_admissible(SourceMode.live, as_of_date, now=NOW) is SourceMode.live


def test_live_refuses_a_future_as_of_date():
    with pytest.raises(AsOfDateNotAdmissible) as error:
        check_as_of_date_is_admissible(SourceMode.live, TOMORROW, now=NOW)

    assert str(error.value) == (
        "Live source mode rejects as_of_date 2026-08-23 because it is after "
        "2026-08-22 in Asia/Ho_Chi_Minh."
    )


@pytest.mark.parametrize("mode", [SourceMode.fixture, SourceMode.backtest])
def test_fixture_and_backtest_may_use_a_future_as_of_date(mode):
    """Fixture data is deterministic and a backtest re-derives history; neither
    is reading a source that is still filling up."""
    assert check_as_of_date_is_admissible(mode, TOMORROW, now=NOW) is mode


@pytest.mark.parametrize("given", ["live", "fixture", "backtest"])
def test_a_mode_given_as_a_string_resolves_to_the_enum(given):
    assert parse_source_mode(given) is SourceMode(given)


@pytest.mark.parametrize("given", ["", "LIVE", "prod", "mock_transport", None])
def test_an_unknown_mode_fails_instead_of_falling_back(given):
    """No silent default: an unrecognised mode must never be read as live or fixture."""
    with pytest.raises(ValueError) as error:
        check_as_of_date_is_admissible(given, YESTERDAY, now=NOW)

    assert "expected one of: live, fixture, backtest" in str(error.value)


# --- the day boundary ------------------------------------------------------


@pytest.mark.parametrize(
    ("moment_utc", "expected_day"),
    [
        # 17:00 UTC is already the next calendar day in Vietnam (+07:00). Read in
        # UTC these two would be the same day, which is exactly the mistake this
        # guards against.
        (datetime(2026, 8, 21, 16, 59, tzinfo=timezone.utc), date(2026, 8, 21)),
        (datetime(2026, 8, 21, 17, 0, tzinfo=timezone.utc), date(2026, 8, 22)),
    ],
)
def test_the_day_is_resolved_in_vietnam_not_in_utc(moment_utc, expected_day):
    # Both moments are 2026-08-21 in UTC; only the earlier one is still that day
    # in Vietnam. Reading the clock in UTC would answer 2026-08-21 for both.
    assert moment_utc.date() == date(2026, 8, 21)

    assert today_in_snapshot_timezone(moment_utc) == expected_day


def test_a_date_that_is_tomorrow_in_utc_terms_is_already_today_in_vietnam():
    """The practical consequence: just after 17:00 UTC, a live run may legitimately
    ask for the date that UTC still calls tomorrow."""
    just_past_vietnam_midnight = datetime(2026, 8, 21, 17, 30, tzinfo=timezone.utc)

    assert just_past_vietnam_midnight.date() == date(2026, 8, 21)
    assert check_as_of_date_is_admissible(
        SourceMode.live, date(2026, 8, 22), now=just_past_vietnam_midnight
    ) is SourceMode.live


def test_a_naive_now_is_refused_rather_than_guessed():
    """A clock without a timezone cannot name a day; guessing would silently use
    whichever timezone the machine running the job happens to have."""
    with pytest.raises(ValueError, match="timezone-aware"):
        today_in_snapshot_timezone(datetime(2026, 8, 22, 10, 0))


def test_without_an_injected_moment_the_real_clock_is_read_in_vietnam():
    """The default path is exercised too, without pinning it to a calendar day.

    Bracketed rather than compared against a second clock read: midnight in Vietnam
    landing between two reads would fail a correct implementation. The timezone
    itself is pinned by the injected-moment tests above, which cannot be flaky.
    """
    before = datetime.now(tz=SNAPSHOT_TIMEZONE).date()
    today = today_in_snapshot_timezone()
    after = datetime.now(tz=SNAPSHOT_TIMEZONE).date()

    assert today in {before, after}
