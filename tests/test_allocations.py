"""Interval allocation keeps finite measurements and every workday nonnegative."""
from datetime import date, datetime, timedelta
import math

import pytest

from challenge30.database import Repository
from challenge30.domain import WorkdayService


@pytest.mark.parametrize("days", [30, 365, 3650])
@pytest.mark.parametrize("seconds", [1.0, 3600.0, 1_000_000.0])
def test_long_interval_with_tiny_final_segment_keeps_nonnegative_exact_total(days, seconds):
    repo = Repository(":memory:")
    try:
        start = datetime(2026, 1, 1, 4)
        end = start + timedelta(days=days, microseconds=1)
        parts = WorkdayService(repo).split_interval(start, end, seconds)
        assert len(parts) == days + 1
        assert parts[0][0] == start.date() and parts[-1][0] == end.date()
        assert all(math.isfinite(amount) and amount >= 0 for _, amount in parts)
        assert math.fsum(amount for _, amount in parts) == pytest.approx(seconds, rel=1e-14)
        assert parts[-1][1] <= seconds * 1e-10
    finally:
        repo.close()


@pytest.mark.parametrize("floor", [None, date(2026, 1, 4)])
def test_cumulative_allocation_keeps_cutoff_closure_and_logical_floor(floor):
    repo = Repository(":memory:")
    try:
        workdays = WorkdayService(repo)
        workdays.close_day(datetime(2026, 1, 2, 2))
        # 01:59:59–02:00 closes the previous day; the natural 04:00
        # cutoff must not advance it again after that explicit closure.
        parts = workdays.split_interval(datetime(2026, 1, 2, 1, 59, 59),
                                       datetime(2026, 1, 2, 4, 0, 1), 7202,
                                       minimum_day=floor)
        expected = ([(date(2026, 1, 1), 1), (date(2026, 1, 2), 7201)] if floor is None
                    else [(floor, 7202)])
        assert parts == expected
        assert math.fsum(amount for _, amount in parts) == 7202
    finally:
        repo.close()


def test_large_finite_measurement_crossing_cutoff_cannot_overflow():
    repo = Repository(":memory:")
    try:
        start = datetime(2026, 1, 2, 3, 59, 50)
        parts = WorkdayService(repo).split_interval(start, start + timedelta(seconds=20), 1e308)
        assert parts == [(date(2026, 1, 1), 5e307), (date(2026, 1, 2), 5e307)]
        assert math.fsum(amount for _, amount in parts) == 1e308
    finally:
        repo.close()


def test_long_session_remains_valid_for_startup_and_backup_checks():
    repo = Repository(":memory:")
    try:
        challenge = repo.list_challenges()[0]["id"]
        start = datetime(2026, 1, 1, 4)
        end = start + timedelta(days=3650, microseconds=1)
        identity = repo.record_session(challenge, start, end, 3600, session_id="long-history")
        rows = repo.conn.execute("SELECT amount FROM session_allocations WHERE session_id=?", (identity,)).fetchall()
        assert all(row[0] >= 0 for row in rows)
        assert math.fsum(row[0] for row in rows) == pytest.approx(3600, rel=1e-14)
        Repository._check_database(repo.conn)
    finally:
        repo.close()
