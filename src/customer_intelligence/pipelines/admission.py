"""Admission checks that decide whether a Sprint 1 run may start at all.

Separate from the data quality checks that run *during* a batch: nothing here
looks at a record. These answer a narrower question -- is this run allowed to
begin -- and they run before any request, any run id and any file on disk.
"""

from datetime import date, datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

# The day boundary Team A's data is anchored to. Vietnam has had no daylight
# saving since 1975, so this matches the fixed +07:00 offset used by the
# transaction cutoff; the named zone is used here so the rule stays correct if
# that ever changes.
SNAPSHOT_TIMEZONE_NAME = "Asia/Ho_Chi_Minh"
SNAPSHOT_TIMEZONE = ZoneInfo(SNAPSHOT_TIMEZONE_NAME)


class SourceMode(StrEnum):
    """Where the data for a run comes from, declared by the caller.

    Never inferred from a URL, a hostname, a transport or an output directory:
    a mock server and the real Team A deployment look alike from inside the
    pipeline, and guessing wrong in either direction is worse than being told.
    """

    live = "live"
    fixture = "fixture"
    backtest = "backtest"


class AsOfDateNotAdmissible(RuntimeError):
    """Raised when a live run asks for a snapshot date that has not happened yet.

    `as_of_date` is the date the snapshot is taken *as of* -- the cut-off every
    metric is measured against -- not the date the job happens to run. Asking a
    live source for a future as-of date produces a snapshot that looks complete
    while silently missing every booking and payment still to come, so the run
    is refused rather than published.
    """


def today_in_snapshot_timezone(now: datetime | None = None) -> date:
    """Return today's date in Asia/Ho_Chi_Minh.

    `now` exists so tests can pin a moment; it must be timezone-aware, because
    the whole point is to avoid reading the clock of whatever machine happens to
    run the job.
    """
    moment = datetime.now(tz=SNAPSHOT_TIMEZONE) if now is None else now
    if moment.tzinfo is None:
        raise ValueError("`now` must be timezone-aware to resolve a calendar day.")
    return moment.astimezone(SNAPSHOT_TIMEZONE).date()


def parse_source_mode(source_mode: SourceMode | str) -> SourceMode:
    """Return the SourceMode, or fail loudly. Never falls back to a default."""
    try:
        return SourceMode(source_mode)
    except ValueError:
        valid = ", ".join(mode.value for mode in SourceMode)
        raise ValueError(
            f"Unknown source mode {source_mode!r}; expected one of: {valid}."
        ) from None


def check_as_of_date_is_admissible(
    source_mode: SourceMode | str, as_of_date: date, *, now: datetime | None = None
) -> SourceMode:
    """Refuse a future as-of date on a live source. Returns the resolved mode.

    Fixture and backtest runs are allowed a future date on purpose: fixture data
    is deterministic and carries whatever dates it declares, and a backtest is
    re-deriving history rather than reading a source that is still filling up.
    """
    mode = parse_source_mode(source_mode)
    if mode is not SourceMode.live:
        return mode
    today = today_in_snapshot_timezone(now)
    if as_of_date > today:
        raise AsOfDateNotAdmissible(
            f"Live source mode rejects as_of_date {as_of_date.isoformat()} because it is "
            f"after {today.isoformat()} in {SNAPSHOT_TIMEZONE_NAME}."
        )
    return mode
