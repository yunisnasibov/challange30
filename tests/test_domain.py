from datetime import date, datetime, timedelta
import math
from pathlib import Path
import shutil
import sqlite3

import pytest

from challenge30.database import DatabaseRecoveryError, Repository
from challenge30.domain import WorkdayService


@pytest.fixture
def repo(tmp_path):
    result = Repository(tmp_path / "challenge.sqlite3")
    yield result
    result.close()


def add(repo, unit="seconds", target=3600, start=date(2026, 1, 1), weekdays=None):
    return repo.add_challenge("Odak", unit, target, start, weekdays)


def test_defaults_seed_once_and_user_data_survive_restart(tmp_path):
    path = tmp_path / "veriler.sqlite3"
    repo = Repository(path)
    defaults = repo.list_challenges()
    assert [(c["name"], c["target"]) for c in defaults] == [
        ("Trading", 14400), ("Kodlama", 14400), ("İngilizce", 7200), ("Kitap Okuma", 900)]
    challenge = add(repo)
    repo.add_entry(challenge, date(2026, 1, 2), 3800, "Uzun çalışma")
    repo.set_note(challenge, date(2026, 1, 2), "Türkçe: ğ, ı, Ş")
    repo.close()
    repo = Repository(path)
    assert len(repo.list_challenges()) == 5
    assert repo.progress(challenge, date(2026, 1, 2)) == 3800
    assert repo.get_note(challenge, date(2026, 1, 2)) == "Türkçe: ğ, ı, Ş"
    repo.close()


def test_archived_defaults_are_not_recreated_on_restart(tmp_path):
    path = tmp_path / "arsiv.sqlite3"
    repo = Repository(path)
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"])
    repo.close()
    repo = Repository(path)
    assert repo.list_challenges() == []
    assert len(repo.list_challenges(include_archived=True)) == 4
    repo.close()


def test_exact_thirty_calendar_days_without_automatic_renewal(repo):
    challenge = add(repo, start=date(2026, 1, 15))
    assert repo.day_goal(challenge, date(2026, 1, 14)) is None
    assert repo.day_goal(challenge, date(2026, 1, 15)) is not None
    assert repo.day_goal(challenge, date(2026, 2, 13)) is not None
    assert repo.day_goal(challenge, date(2026, 2, 14)) is None
    assert repo.periods(challenge)[0]["end_date"] == "2026-02-13"


def test_edit_goal_and_schedule_preserves_history(repo):
    challenge = add(repo, weekdays=[0, 1, 2, 3, 4])
    repo.add_entry(challenge, date(2026, 1, 2), 3800)
    repo.edit_challenge(challenge, target=7200, weekdays=[0, 1, 2, 3, 4, 5], effective_date=date(2026, 1, 10))
    assert repo.day_goal(challenge, date(2026, 1, 2))["target"] == 3600
    assert repo.day_goal(challenge, date(2026, 1, 3))["rest"]
    assert repo.day_goal(challenge, date(2026, 1, 10))["target"] == 7200
    assert not repo.day_goal(challenge, date(2026, 1, 10))["rest"]
    assert repo.day_goal(challenge, date(2026, 1, 11))["rest"]
    assert repo.progress(challenge, date(2026, 1, 2)) == 3800


def test_target_edit_keeps_prior_per_day_rest_schedule(repo):
    challenge = add(repo, weekdays=[0, 1, 2, 3, 4])
    repo.edit_challenge(challenge, weekdays=list(range(7)), effective_date=date(2026, 1, 20))
    repo.edit_challenge(challenge, target=7200, effective_date=date(2026, 1, 10))
    assert repo.day_goal(challenge, date(2026, 1, 10))["rest"]
    assert not repo.day_goal(challenge, date(2026, 1, 24))["rest"]


def test_restarting_explicitly_creates_new_period_and_keeps_history(repo):
    challenge = add(repo)
    repo.add_entry(challenge, date(2026, 1, 1), 5000)
    new_period = repo.restart_challenge(challenge, date(2026, 2, 5), weekdays=[0, 1])
    assert len(repo.periods(challenge)) == 2
    assert repo.day_goal(challenge, date(2026, 1, 31)) is None
    assert repo.day_goal(challenge, date(2026, 2, 5))["period_id"] == new_period
    assert repo.progress(challenge, date(2026, 1, 1)) == 5000
    assert repo.day_goal(challenge, date(2026, 3, 7)) is None


def test_restart_does_not_overwrite_existing_future_work(repo):
    challenge = add(repo)
    repo.add_entry(challenge, date(2026, 1, 25), 120)
    with pytest.raises(ValueError):
        repo.restart_challenge(challenge, date(2026, 1, 20))
    assert repo.day_goal(challenge, date(2026, 1, 25))["target"] == 3600
    assert repo.progress(challenge, date(2026, 1, 25)) == 120


def period_data_snapshot(repo):
    """Include metadata and closure summaries when checking a rejected change."""
    tables = ("challenges", "periods", "goal_versions", "daily_goals", "challenge_archives",
              "manual_entries", "sessions", "session_allocations", "closures", "closure_events", "settings")
    return {table: [tuple(row) for row in repo.conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
            for table in tables}


@pytest.mark.parametrize("offset", [0, 14, 29])
def test_new_challenge_cannot_add_goals_to_closed_period_dates_and_rejection_is_atomic(repo, offset):
    from challenge30.reports import StatsService
    start = date(2026, 1, 1)
    closed_day = start + timedelta(days=offset)
    existing = add(repo, "pages", 10, start=start)
    repo.add_entry(existing, closed_day, 10)
    WorkdayService(repo).close_day(datetime.combine(closed_day, datetime.min.time()).replace(hour=12))
    before = period_data_snapshot(repo)
    assert StatsService(repo).day(closed_day)["completion"] == 100
    with pytest.raises(ValueError, match="yeniden açın"):
        repo.add_challenge("Geçmişe yeni hedef", "pages", 10, start)
    assert period_data_snapshot(repo) == before
    assert StatsService(repo).day(closed_day)["completion"] == 100
    assert not repo.conn.in_transaction
    repo.reopen_day(closed_day)
    new = repo.add_challenge("Geçmişe yeni hedef", "pages", 10, start)
    assert repo.day_goal(new, closed_day)["target"] == 10
    assert StatsService(repo).day(closed_day)["completion"] == 50


def test_restart_cannot_replace_closed_goals_or_archive_metadata_before_reopen(repo):
    challenge = add(repo, "pages", 10)
    repo.archive_challenge(challenge, date(2026, 1, 10))
    closed_day = date(2026, 1, 15)
    WorkdayService(repo).close_day(datetime(2026, 1, 15, 12))
    old = repo.day_goal(challenge, closed_day, include_archived=True)
    before = period_data_snapshot(repo)
    with pytest.raises(ValueError, match="yeniden açın"):
        repo.restart_challenge(challenge, closed_day, weekdays=[])
    assert period_data_snapshot(repo) == before
    assert repo.day_goal(challenge, closed_day, include_archived=True) == old
    assert repo.get_challenge(challenge)["archived"]
    repo.reopen_day(closed_day)
    new_period = repo.restart_challenge(challenge, closed_day, weekdays=[])
    goal = repo.day_goal(challenge, closed_day)
    assert goal["period_id"] == new_period and goal["rest"]
    assert repo.periods(challenge)[0]["end_date"] == "2026-01-14"
    assert not repo.get_challenge(challenge)["archived"]


def test_restart_guards_closed_dates_later_in_new_period_and_keeps_earlier_closed_history(repo):
    challenge = add(repo, "pages", 10)
    repo.add_entry(challenge, date(2026, 1, 1), 10)
    workdays = WorkdayService(repo)
    workdays.close_day(datetime(2026, 1, 1, 12))
    workdays.close_day(datetime(2026, 2, 20, 12))
    before = period_data_snapshot(repo)
    with pytest.raises(ValueError, match="yeniden açın"):
        repo.restart_challenge(challenge, date(2026, 2, 5), weekdays=[])
    assert period_data_snapshot(repo) == before
    repo.reopen_day(date(2026, 2, 20))
    repo.restart_challenge(challenge, date(2026, 2, 5), weekdays=[])
    assert date(2026, 1, 1) in repo.closed_days()
    assert repo.progress(challenge, date(2026, 1, 1)) == 10
    assert repo.day_goal(challenge, date(2026, 1, 1))["target"] == 10
    assert repo.day_goal(challenge, date(2026, 2, 20))["rest"]


def test_periods_wholly_outside_closed_dates_can_still_be_added(repo):
    WorkdayService(repo).close_day(datetime(2026, 1, 1, 12))
    before = add(repo, start=date(2025, 12, 2))  # Ends the day before the closure.
    after = add(repo, start=date(2026, 1, 2))
    assert repo.periods(before)[0]["end_date"] == "2025-12-31"
    assert repo.periods(after)[0]["start_date"] == "2026-01-02"
    assert repo.closed_days() == {date(2026, 1, 1)}


def test_archive_and_restart_preserve_historical_archive_gap(repo):
    challenge = add(repo)
    repo.archive_challenge(challenge, effective_date=date(2026, 1, 10))
    assert repo.day_goal(challenge, date(2026, 1, 9)) is not None
    assert repo.day_goal(challenge, date(2026, 1, 10)) is None
    assert challenge not in [c["id"] for c in repo.list_challenges()]
    repo.restart_challenge(challenge, date(2026, 2, 1))
    assert repo.day_goal(challenge, date(2026, 1, 11)) is None
    assert repo.day_goal(challenge, date(2026, 2, 1)) is not None
    assert not repo.get_challenge(challenge)["archived"]


def test_archive_cannot_hide_closed_goals_and_rejection_is_atomic_until_reopen(repo):
    from challenge30.reports import StatsService
    closed_day = date(2026, 1, 1)
    completed = add(repo, "pages", 10)
    incomplete = add(repo, "pages", 10)
    repo.add_entry(completed, closed_day, 10)
    WorkdayService(repo).close_day(datetime(2026, 1, 1, 12))
    assert StatsService(repo).day(closed_day)["completion"] == 50
    before = period_data_snapshot(repo)
    with pytest.raises(ValueError, match="yeniden açın"):
        repo.archive_challenge(incomplete, closed_day)
    assert period_data_snapshot(repo) == before
    assert StatsService(repo).day(closed_day)["completion"] == 50
    assert repo.day_goal(incomplete, closed_day) is not None
    repo.reopen_day(closed_day)
    repo.archive_challenge(incomplete, closed_day)
    assert repo.day_goal(incomplete, closed_day) is None
    assert repo.day_goal(incomplete, closed_day, include_archived=True)["target"] == 10
    assert repo.progress(completed, closed_day) == 10
    assert StatsService(repo).day(closed_day)["completion"] == 100


def test_archiving_current_logical_day_keeps_earlier_closed_goals_visible(repo):
    from challenge30.reports import StatsService
    challenge = add(repo, "pages", 10)
    closed_day = date(2026, 1, 1)
    repo.add_entry(challenge, closed_day, 10)
    workdays = WorkdayService(repo)
    workdays.close_day(datetime(2026, 1, 1, 12))
    current_day = workdays.logical_day(datetime(2026, 1, 1, 13))
    repo.archive_challenge(challenge, current_day)
    assert current_day == date(2026, 1, 2)
    assert repo.day_goal(challenge, closed_day) is not None
    assert repo.day_goal(challenge, current_day) is None
    assert StatsService(repo).day(closed_day)["completion"] == 100
    assert closed_day in repo.closed_days()


def test_archive_guard_does_not_require_reopening_dates_already_hidden_by_archive_gap(repo):
    challenge = add(repo, "pages", 10)
    repo.archive_challenge(challenge, date(2026, 1, 10))
    repo.restart_challenge(challenge, date(2026, 2, 1))
    closed_day = date(2026, 1, 15)
    WorkdayService(repo).close_day(datetime(2026, 1, 15, 12))
    summary = dict(repo.conn.execute("SELECT * FROM closures WHERE work_date=?", (closed_day.isoformat(),)).fetchone())
    assert repo.day_goal(challenge, closed_day) is None
    repo.archive_challenge(challenge, date(2026, 1, 10))
    assert repo.get_challenge(challenge)["archived"]
    assert repo.day_goal(challenge, closed_day) is None
    assert repo.day_goal(challenge, date(2026, 1, 9)) is not None
    assert dict(repo.conn.execute("SELECT * FROM closures WHERE work_date=?", (closed_day.isoformat(),)).fetchone()) == summary


@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf"), "yanlış"])
def test_invalid_manual_entries_do_not_change_records(repo, bad):
    challenge = add(repo)
    with pytest.raises(ValueError):
        repo.add_entry(challenge, date(2026, 1, 2), bad)
    assert repo.entries(challenge, date(2026, 1, 2)) == []


def test_manual_entries_check_pages_and_corrections(repo):
    pages = add(repo, "pages", 15)
    check = add(repo, "check", 9)
    assert repo.day_goal(check, date(2026, 1, 2))["target"] == 1
    first = repo.add_entry(pages, date(2026, 1, 2), 20, "20 sayfa")
    assert repo.progress(pages, date(2026, 1, 2)) == 20
    assert repo.daily_seconds(pages, date(2026, 1, 2)) == 0
    repo.delete_entry(first)
    assert repo.progress(pages, date(2026, 1, 2)) == 0
    with pytest.raises(ValueError):
        repo.add_entry(check, date(2026, 1, 2), 2)
    repo.add_entry(check, date(2026, 1, 2), 1)
    assert repo.progress(check, date(2026, 1, 2)) == 1


def test_workday_cutoff_is_exact(repo):
    workday = WorkdayService(repo)
    assert workday.logical_day(datetime(2026, 1, 2, 0)) == date(2026, 1, 1)
    assert workday.logical_day(datetime(2026, 1, 2, 3, 59, 59)) == date(2026, 1, 1)
    assert workday.logical_day(datetime(2026, 1, 2, 4)) == date(2026, 1, 2)
    repo.set_setting("cutoff", "06:30")
    assert workday.logical_day(datetime(2026, 1, 2, 6, 29)) == date(2026, 1, 1)
    assert workday.logical_day(datetime(2026, 1, 2, 6, 30)) == date(2026, 1, 2)
    with pytest.raises(ValueError):
        repo.set_setting("cutoff", "24:10")


def test_close_advances_monotonic_cursor_and_reopen_does_not_rewind(repo):
    workday = WorkdayService(repo)
    assert workday.close_day(datetime(2026, 1, 2, 2)) == date(2026, 1, 1)
    assert workday.logical_day(datetime(2026, 1, 2, 2, 1)) == date(2026, 1, 2)
    assert workday.close_day(datetime(2026, 1, 2, 2, 5)) == date(2026, 1, 2)
    assert workday.logical_day(datetime(2026, 1, 2, 3)) == date(2026, 1, 3)
    repo.reopen_day(date(2026, 1, 1))
    assert date(2026, 1, 1) not in repo.closed_days()
    assert workday.logical_day(datetime(2026, 1, 2, 3)) == date(2026, 1, 3)
    assert workday.logical_day(datetime(2026, 1, 10, 8)) == date(2026, 1, 10)


def test_closed_manual_day_requires_explicit_reopen(repo):
    challenge = add(repo)
    entry = repo.add_entry(challenge, date(2026, 1, 1), 600)
    WorkdayService(repo).close_day(datetime(2026, 1, 1, 22))
    with pytest.raises(ValueError, match="yeniden açın"):
        repo.add_entry(challenge, date(2026, 1, 1), 100)
    with pytest.raises(ValueError):
        repo.delete_entry(entry)
    with pytest.raises(ValueError):
        repo.set_note(challenge, date(2026, 1, 1), "Düzeltme")
    repo.reopen_day(date(2026, 1, 1))
    repo.delete_entry(entry)
    repo.add_entry(challenge, date(2026, 1, 1), 900)
    assert repo.progress(challenge, date(2026, 1, 1)) == 900


def test_interval_crosses_midnight_and_cutoff_not_midnight(repo):
    workday = WorkdayService(repo)
    start = datetime(2026, 1, 1, 23, 30)
    end = datetime(2026, 1, 2, 4, 30)
    assert workday.split_interval(start, end, 18000) == [(date(2026, 1, 1), 16200), (date(2026, 1, 2), 1800)]


def test_session_is_split_at_actual_manual_close_timestamp(repo):
    challenge = add(repo)
    workday = WorkdayService(repo)
    workday.close_day(datetime(2026, 1, 2, 2, 15))
    start, end = datetime(2026, 1, 2, 2), datetime(2026, 1, 2, 2, 30)
    assert workday.split_interval(start, end, 1800) == [(date(2026, 1, 1), 900), (date(2026, 1, 2), 900)]
    repo.record_session(challenge, start, end, 1800, session_id="sınır", allow_closed_days=True)
    assert repo.progress(challenge, date(2026, 1, 1)) == 900
    assert repo.progress(challenge, date(2026, 1, 2)) == 900
    assert date(2026, 1, 1) in repo.closed_days()


def test_confirmed_closure_cannot_close_a_different_day_after_cutoff(repo):
    workday = WorkdayService(repo)
    confirmed = workday.logical_day(datetime(2026, 1, 5, 3, 59, 59))
    assert confirmed == date(2026, 1, 4)
    with pytest.raises(ValueError, match="onay sırasında değişti"):
        workday.close_day(datetime(2026, 1, 5, 4, 0, 1), expected_day=confirmed)
    assert repo.closed_days() == set()
    assert repo.conn.execute("SELECT COUNT(*) FROM closure_events").fetchone()[0] == 0
    assert repo.get_setting("logical_day_cursor") is None
    assert workday.close_day(datetime(2026, 1, 5, 4, 0, 2), expected_day="2026-01-05") == date(2026, 1, 5)


def test_stale_closure_confirmation_is_rejected_after_another_closure(repo):
    workday = WorkdayService(repo)
    confirmed = workday.logical_day(datetime(2026, 1, 1, 12))
    workday.close_day(datetime(2026, 1, 1, 12), expected_day=confirmed)
    with pytest.raises(ValueError, match="onay sırasında değişti"):
        workday.close_day(datetime(2026, 1, 1, 12, 1), expected_day=confirmed)
    assert repo.closed_days() == {date(2026, 1, 1)}
    assert repo.conn.execute("SELECT COUNT(*) FROM closure_events").fetchone()[0] == 1


def test_new_session_after_clock_rollback_cannot_change_closed_day(repo):
    challenge = add(repo)
    repo.record_session(challenge, datetime(2026, 1, 1, 10), datetime(2026, 1, 1, 10, 1), 60,
                        session_id="önceki çalışma")
    workday = WorkdayService(repo)
    workday.close_day(datetime(2026, 1, 1, 12))
    closure = dict(repo.conn.execute("SELECT * FROM closures").fetchone())
    rolled_back = datetime(2026, 1, 1, 11)
    assert workday.logical_day(rolled_back) == date(2026, 1, 2)
    with pytest.raises(ValueError, match="yeniden açın"):
        repo.record_session(challenge, rolled_back, rolled_back+timedelta(seconds=5), 5,
                            session_id="geri alınmış saat")
    assert repo.progress(challenge, date(2026, 1, 1)) == 60
    assert [session["id"] for session in repo.list_sessions()] == ["önceki çalışma"]
    assert dict(repo.conn.execute("SELECT * FROM closures").fetchone()) == closure
    # Trusted live sampling captures its logical day before counting any work.
    repo.record_session(challenge, rolled_back, rolled_back+timedelta(seconds=5), 5,
                        session_id="yeni çalışma", minimum_day=workday.logical_day(rolled_back),
                        allow_closed_days=True)
    assert repo.progress(challenge, date(2026, 1, 1)) == 60
    assert repo.progress(challenge, date(2026, 1, 2)) == 5


def test_closed_session_rejection_is_atomic_and_trusted_delayed_work_keeps_original_date(repo):
    challenge = add(repo)
    workday = WorkdayService(repo)
    workday.close_day(datetime(2026, 1, 2, 2, 15))
    start, end = datetime(2026, 1, 2, 2), datetime(2026, 1, 2, 2, 30)
    with pytest.raises(ValueError, match="yeniden açın"):
        repo.record_session(challenge, start, end, 1800, session_id="reddedilen")
    assert repo.list_sessions() == []
    assert repo.conn.execute("SELECT COUNT(*) FROM session_allocations").fetchone()[0] == 0
    repo.record_session(challenge, start, end, 1800, session_id="ölçülmüş", allow_closed_days=True)
    assert repo.record_session(challenge, start, end, 1800, session_id="ölçülmüş") == "ölçülmüş"
    assert repo.list_sessions()[0]["allocations"] == [
        {"date": "2026-01-01", "amount": 900}, {"date": "2026-01-02", "amount": 900}]
    preclose_start, preclose_end = datetime(2026, 1, 1, 12), datetime(2026, 1, 1, 12, 1)
    repo.record_session(challenge, preclose_start, preclose_end, 60, allow_closed_days=True)
    assert repo.progress(challenge, date(2026, 1, 1)) == 960
    assert repo.progress(challenge, date(2026, 1, 2)) == 900


@pytest.mark.parametrize("change", [
    {"target": 20}, {"unit": "items", "target": 10}, {"weekdays": [1, 2, 3]},
])
def test_changed_closed_goal_requires_reopen_and_rolls_back_entire_edit(repo, change):
    challenge = add(repo, "pages", 10)
    repo.add_entry(challenge, date(2026, 1, 5), 10)
    WorkdayService(repo).close_day(datetime(2026, 1, 5, 12))
    tables = ("challenges", "daily_goals", "periods", "goal_versions", "closures", "manual_entries")
    def snapshot():
        return {table: [tuple(row) for row in repo.conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in tables}
    before = snapshot()
    with pytest.raises(ValueError, match="yeniden açın"):
        repo.edit_challenge(challenge, name="Değiştirilen ad", effective_date=date(2026, 1, 1), **change)
    assert snapshot() == before
    repo.reopen_day(date(2026, 1, 5))
    repo.edit_challenge(challenge, effective_date=date(2026, 1, 1), **change)
    changed = repo.day_goal(challenge, date(2026, 1, 5))
    if "target" in change:
        assert changed["target"] == change["target"]
    if "unit" in change:
        assert changed["unit"] == change["unit"]
    if "weekdays" in change:
        assert changed["rest"]  # Monday has become a rest day after the explicit reopen.
        assert not repo.day_goal(challenge, date(2026, 1, 1))["rest"]


def test_metadata_and_unchanged_goal_can_be_saved_without_reopening_closed_days(repo):
    challenge = add(repo, "pages", 10)
    WorkdayService(repo).close_day(datetime(2026, 1, 1, 12))
    goal = repo.day_goal(challenge, date(2026, 1, 1))
    repo.edit_challenge(challenge, name="Yeni ad", color="#123456", target=10,
                        effective_date=date(2026, 1, 1))
    assert repo.day_goal(challenge, date(2026, 1, 1)) == goal
    assert repo.get_challenge(challenge)["name"] == "Yeni ad"


def test_interval_segments_expose_exact_cutoff_and_closure_boundaries(repo):
    workday = WorkdayService(repo)
    workday.close_day(datetime(2026, 1, 2, 2, 15))
    assert workday.interval_segments(datetime(2026, 1, 2, 2), datetime(2026, 1, 2, 5)) == [
        (datetime(2026, 1, 2, 2), datetime(2026, 1, 2, 2, 15), date(2026, 1, 1)),
        (datetime(2026, 1, 2, 2, 15), datetime(2026, 1, 2, 4), date(2026, 1, 2)),
        (datetime(2026, 1, 2, 4), datetime(2026, 1, 2, 5), date(2026, 1, 2)),
    ]
    parts = workday.split_interval(datetime(2026, 1, 2, 2), datetime(2026, 1, 2, 5), 0.123456789,
                                  minimum_day="2026-01-02")
    assert parts == [(date(2026, 1, 2), pytest.approx(0.123456789))]


def test_multiple_closures_split_exact_allocations_and_conserve_duration(repo):
    workday = WorkdayService(repo)
    workday.close_day(datetime(2026, 1, 2, 2, 10))
    workday.close_day(datetime(2026, 1, 2, 2, 20))
    parts = workday.split_interval(datetime(2026, 1, 2, 2), datetime(2026, 1, 2, 2, 30), 173.21)
    assert [day for day, _ in parts] == [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)]
    assert math.isclose(sum(value for _, value in parts), 173.21)
    assert parts[0][1] == pytest.approx(173.21 / 3)


def test_session_idempotent_atomic_allocation_and_conflict_detection(repo):
    challenge = add(repo)
    start, end = datetime(2026, 1, 2, 3, 50), datetime(2026, 1, 2, 4, 10)
    for _ in range(3):
        assert repo.record_session(challenge, start, end, 1200, session_id="aynı") == "aynı"
    assert repo.progress(challenge, date(2026, 1, 1)) == 600
    assert repo.progress(challenge, date(2026, 1, 2)) == 600
    assert len(repo.list_sessions()) == 1
    with pytest.raises(ValueError):
        repo.record_session(challenge, start, end, 1300, session_id="aynı")
    assert repo.progress(challenge, date(2026, 1, 2)) == 600


def test_new_zero_sessions_are_skipped_without_losing_fractional_work(repo):
    challenge = add(repo)
    instant = datetime(2026, 1, 2, 12)
    for duration in (0, 0.0, "0"):
        assert repo.record_session(challenge, instant, instant, duration, session_id="boş") is None
    assert repo.list_sessions() == []
    assert repo.conn.execute("SELECT COUNT(*) FROM session_allocations").fetchone()[0] == 0
    assert repo.record_session(challenge, instant, instant+timedelta(seconds=0.125), 0.125,
                               session_id="kısa") == "kısa"
    assert repo.progress(challenge, instant.date()) == pytest.approx(0.125)
    assert repo.daily_seconds(challenge, instant.date()) == pytest.approx(0.125)
    with pytest.raises(ValueError, match="kimliği"):
        repo.record_session(challenge, instant, instant+timedelta(seconds=0.125), 0, session_id="kısa")
    with pytest.raises(ValueError, match="bulunamadı"):
        repo.record_session(999, instant, instant, 0)


def test_reopen_keeps_legacy_zero_sessions_and_allocations(tmp_path):
    path = tmp_path / "eski-veriler.sqlite3"
    repo = Repository(path)
    challenge = add(repo)
    instant = datetime(2026, 1, 2, 12).isoformat()
    with repo.transaction():
        repo.conn.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?)",
                          ("eski-sıfır", challenge, instant, instant, 0, "Eski kayıt: ğ, İ, ş", instant))
        repo.conn.execute("INSERT INTO session_allocations VALUES(?,?,?)", ("eski-sıfır", "2026-01-02", 0))
    before = repo.list_sessions()
    repo.close()
    reopened = Repository(path)
    try:
        assert reopened.list_sessions() == before
        assert reopened.record_session(challenge, instant, instant, 0, session_id="eski-sıfır") == "eski-sıfır"
        assert reopened.list_sessions() == before
        assert reopened.record_session(challenge, instant, instant, 0, session_id="yeni-sıfır") is None
        assert reopened.list_sessions() == before
    finally:
        reopened.close()


def test_unit_goals_do_not_count_timer_seconds_as_pages(repo):
    challenge = add(repo, "pages", 15)
    repo.add_entry(challenge, date(2026, 1, 2), 12)
    repo.record_session(challenge, datetime(2026, 1, 2, 12), datetime(2026, 1, 2, 13), 3600)
    assert repo.progress(challenge, date(2026, 1, 2)) == 12
    assert repo.daily_seconds(challenge, date(2026, 1, 2)) == 3600


def test_archive_retains_progress_unit_without_combining_pages_and_seconds(repo):
    challenge = add(repo, "pages", 15)
    repo.add_entry(challenge, date(2026, 1, 2), 12)
    repo.record_session(challenge, datetime(2026, 1, 2, 12), datetime(2026, 1, 2, 13), 3600)
    repo.archive_challenge(challenge, date(2026, 1, 2))
    assert repo.day_goal(challenge, date(2026, 1, 2)) is None
    assert repo.progress(challenge, date(2026, 1, 2)) == 12
    assert repo.daily_seconds(challenge, date(2026, 1, 2)) == 3600


def test_historical_manual_correction_uses_snapshot_unit_after_unit_change_and_archive(repo):
    challenge = add(repo, "pages", 15)
    repo.edit_challenge(challenge, unit="seconds", target=3600, effective_date=date(2026, 1, 10))
    repo.archive_challenge(challenge, date(2026, 1, 5))
    goal = repo.day_goal(challenge, date(2026, 1, 6), include_archived=True)
    assert goal["unit"] == "pages"
    repo.add_entry(challenge, date(2026, 1, 6), 19)
    assert repo.entries(challenge, date(2026, 1, 6))[0]["unit"] == "pages"
    assert repo.progress(challenge, date(2026, 1, 6)) == 19
    assert repo.daily_seconds(challenge, date(2026, 1, 6)) == 0


def test_session_corrections_preserve_original_cutoff_and_require_reopen(repo):
    challenge = add(repo)
    repo.record_session(challenge, datetime(2026, 1, 2, 3), datetime(2026, 1, 2, 5), 7200, session_id="düzelt")
    repo.set_setting("cutoff", "06:00")
    repo.update_session("düzelt", 10800, "Gerçek süre")
    assert repo.progress(challenge, date(2026, 1, 1)) == 5400
    assert repo.progress(challenge, date(2026, 1, 2)) == 5400
    WorkdayService(repo).close_day(datetime(2026, 1, 2, 4))
    with pytest.raises(ValueError):
        repo.delete_session("düzelt")
    with pytest.raises(ValueError):
        repo.update_session("düzelt", 100)
    repo.reopen_day(date(2026, 1, 1))
    repo.delete_session("düzelt")
    assert repo.list_sessions() == []
    assert repo.progress(challenge, date(2026, 1, 2)) == 0


def test_nested_session_and_timer_checkpoint_roll_back_together(repo):
    challenge = add(repo)
    with pytest.raises(RuntimeError):
        with repo.transaction():
            repo.record_session(challenge, datetime(2026, 1, 2, 12), datetime(2026, 1, 2, 13), 3600, session_id="atomik")
            repo.save_timer_state({"challenge_id": challenge, "elapsed": 3600})
            raise RuntimeError("Disk yazma örneği")
    assert repo.list_sessions() == []
    assert repo.load_timer_state() is None


def test_nested_savepoint_failure_does_not_abort_outer_transaction(repo):
    with repo.transaction():
        repo.set_setting("ilk", 1)
        with pytest.raises(RuntimeError):
            with repo.transaction():
                repo.set_setting("ikinci", 2)
                raise RuntimeError("İç işlem")
        repo.set_setting("üçüncü", 3)
    assert repo.get_setting("ilk") == 1
    assert repo.get_setting("ikinci") is None
    assert repo.get_setting("üçüncü") == 3


def test_timer_state_and_closure_survive_restart(tmp_path):
    path = tmp_path / "state.sqlite3"
    repo = Repository(path)
    WorkdayService(repo).close_day(datetime(2026, 1, 2, 2))
    repo.save_timer_state({"state": "running", "elapsed": 92.5, "metadata": {"note": "İş"}})
    repo.close()
    repo = Repository(path)
    assert repo.load_timer_state()["elapsed"] == 92.5
    assert WorkdayService(repo).logical_day(datetime(2026, 1, 2, 3)) == date(2026, 1, 2)
    repo.save_timer_state(None)
    assert repo.load_timer_state() is None
    repo.close()


def test_corrupt_database_original_bytes_are_never_reset(tmp_path):
    path = tmp_path / "bozuk.sqlite3"
    original = b"Kurtarilacak veri; SQLITE DEGiL\x00" * 200
    path.write_bytes(original)
    with pytest.raises(DatabaseRecoveryError):
        Repository(path)
    assert path.read_bytes() == original


def test_schema_damage_is_detected_at_startup_without_changing_original(tmp_path):
    path = tmp_path / "eksik.sqlite3"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE challenges(id INTEGER PRIMARY KEY)")
    connection.execute("PRAGMA user_version=1")
    connection.close()
    before = path.read_bytes()
    with pytest.raises(DatabaseRecoveryError):
        Repository(path)
    assert path.read_bytes() == before


def file_set_bytes(path):
    return {suffix: Path(str(path) + suffix).read_bytes()
            for suffix in ("", "-wal", "-shm", "-journal") if Path(str(path) + suffix).is_file()}


def crashed_wal_copy(tmp_path, damage=None):
    """Retain a genuine committed, uncheckpointed WAL as after process exit."""
    original = tmp_path / "writer.sqlite3"
    repository = Repository(original)
    challenge = add(repository)
    repository.close()
    main_before = original.read_bytes()
    writer = sqlite3.connect(original)
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        if damage == "missing_table":
            writer.execute("DROP TABLE closure_events")
        elif damage == "future_version":
            writer.execute("PRAGMA user_version=2")
        elif damage == "cutoff":
            writer.execute("UPDATE settings SET value='\"99:00\"' WHERE key='cutoff'")
        else:
            writer.execute("INSERT INTO manual_entries(challenge_id,work_date,amount,unit,note,created_at) "
                           "VALUES(?,?,?,?,?,?)", (challenge, "2026-01-02", 1200, "seconds", "WAL kaydı", "2026-01-02T12:00:00"))
        writer.commit()
        assert original.read_bytes() == main_before  # Changes exist only in WAL.
        copied = tmp_path / "crashed.sqlite3"
        for suffix in ("", "-wal", "-shm"):
            source = Path(str(original) + suffix)
            if source.exists():
                shutil.copyfile(source, Path(str(copied) + suffix))
        assert Path(str(copied) + "-wal").stat().st_size > 32
        assert Path(str(copied) + "-shm").is_file()
        return copied, challenge
    finally:
        writer.close()


@pytest.mark.parametrize("damage", ["missing_table", "future_version", "cutoff"])
@pytest.mark.parametrize("has_shm", [True, False])
def test_failed_startup_keeps_genuine_wal_main_and_shm_byte_for_byte(tmp_path, damage, has_shm, monkeypatch):
    path, _ = crashed_wal_copy(tmp_path, damage)
    if not has_shm:
        Path(str(path) + "-shm").unlink()
    before = file_set_bytes(path)
    def original_must_not_be_opened(_repository):
        pytest.fail("SQLite özgün hatalı dosya setini açmamalı.")
    monkeypatch.setattr(Repository, "_connect", original_must_not_be_opened)
    with pytest.raises(DatabaseRecoveryError):
        Repository(path)
    assert file_set_bytes(path) == before


def test_valid_startup_recovers_committed_wal_records_and_reopens_normally(tmp_path):
    path, challenge = crashed_wal_copy(tmp_path)
    repository = Repository(path)
    try:
        assert repository.progress(challenge, "2026-01-02") == 1200
        assert repository.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        repository.add_entry(challenge, "2026-01-02", 300)
    finally:
        repository.close()
    reopened = Repository(path)
    try:
        assert reopened.progress(challenge, "2026-01-02") == 1500
    finally:
        reopened.close()


@pytest.mark.parametrize("key,encoded", [
    ("cutoff", '"99:00"'), ("cutoff", '"04:60"'), ("cutoff", '4'),
    ("notifications", '"false"'), ("target_notifications", '1'), ("end_notifications", 'null'),
    ("startup", '[]'), ("seeded", '1'), ("backup_directory", 'false'),
    ("logical_day_cursor", '"2026-02-30"'), ("logical_day_cursor", '"20260102"'),
    ("custom_metadata", '{'), ("custom_metadata", 'NaN'), ("timer_state", '"running"'),
])
def test_startup_rejects_invalid_stored_preferences_without_rewriting_file(tmp_path, key, encoded):
    path = tmp_path / "settings.sqlite3"
    repository = Repository(path)
    repository.close()
    connection = sqlite3.connect(path)
    try:
        connection.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) "
                           "DO UPDATE SET value=excluded.value", (key, encoded))
        connection.commit()
    finally:
        connection.close()
    before = file_set_bytes(path)
    with pytest.raises(DatabaseRecoveryError):
        Repository(path)
    assert file_set_bytes(path) == before


def test_preference_write_validation_is_atomic_and_keeps_unknown_valid_json(repo):
    before = period_data_snapshot(repo)
    for key, value in (("cutoff", "99:00"), ("startup", "false"),
                       ("backup_directory", False), ("logical_day_cursor", "2026-02-30"),
                       ("custom", float("inf"))):
        with pytest.raises(ValueError):
            repo.set_setting(key, value)
        assert period_data_snapshot(repo) == before
    repo.set_setting("custom_metadata", {"Türkçe": [1, None, True]})
    assert repo.get_setting("custom_metadata") == {"Türkçe": [1, None, True]}


def test_note_only_session_correction_preserves_legacy_zero_allocations_and_closed_guard(repo):
    challenge = add(repo)
    instant = datetime(2026, 1, 2, 12).isoformat()
    with repo.transaction():
        repo.conn.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?)",
                          ("eski-sıfır", challenge, instant, instant, 0, "Eski not", instant))
        repo.conn.execute("INSERT INTO session_allocations VALUES(?,?,?)", ("eski-sıfır", "2026-01-02", 0))
    before = [tuple(row) for row in repo.conn.execute("SELECT * FROM session_allocations")]
    repo.update_session("eski-sıfır", 0, "Yeni not: ğ, İ, ş")
    assert repo.list_sessions()[0]["note"] == "Yeni not: ğ, İ, ş"
    assert [tuple(row) for row in repo.conn.execute("SELECT * FROM session_allocations")] == before
    WorkdayService(repo).close_day(datetime(2026, 1, 2, 13))
    with pytest.raises(ValueError, match="yeniden açın"):
        repo.update_session("eski-sıfır", 0, "Kapalı günü değiştirme")
    assert repo.list_sessions()[0]["note"] == "Yeni not: ğ, İ, ş"
    assert [tuple(row) for row in repo.conn.execute("SELECT * FROM session_allocations")] == before


def test_note_only_session_correction_preserves_fractional_allocations_exactly(repo):
    challenge = add(repo)
    repo.record_session(challenge, datetime(2026, 1, 2, 3, 50), datetime(2026, 1, 2, 4, 20),
                        0.123456789, session_id="kesirli")
    before = [tuple(row) for row in repo.conn.execute("SELECT * FROM session_allocations")]
    repo.update_session("kesirli", 0.123456789, "Yalnızca not")
    assert [tuple(row) for row in repo.conn.execute("SELECT * FROM session_allocations")] == before


def test_startup_recovery_preserves_corrupt_database_and_sidecars_and_restores_verified_backup(tmp_path):
    backup = tmp_path / "sağlam # yedek.sqlite3"
    original = Repository(backup)
    challenge = add(original)
    original.add_entry(challenge, date(2026, 1, 2), 4800)
    original.close()
    destination = tmp_path / "bozuk.sqlite3"
    contents = {"": b"Bozuk ama kurtarilabilir veri", "-wal": b"Bekleyen islemler",
                "-shm": b"Paylasilan indeks", "-journal": b"Bekleyen rollback verileri"}
    for suffix, content in contents.items():
        destination.with_name(destination.name + suffix).write_bytes(content)
    rescue = Repository.recover_database(destination, backup)
    for suffix, content in contents.items():
        assert (rescue / (destination.name + suffix)).read_bytes() == content
    assert not destination.with_name(destination.name + "-wal").exists()
    restored = Repository(destination)
    assert restored.progress(challenge, date(2026, 1, 2)) == 4800
    restored.close()


def test_startup_recovery_invalid_backup_never_touches_original(tmp_path):
    destination = tmp_path / "bozuk.sqlite3"
    destination.write_bytes(b"ozgun veriler")
    sidecar = tmp_path / "bozuk.sqlite3-wal"
    sidecar.write_bytes(b"bekleyen veriler")
    invalid = tmp_path / "gecersiz.sqlite3"
    invalid.write_bytes(b"gecersiz yedek")
    with pytest.raises(ValueError):
        Repository.recover_database(destination, invalid)
    assert destination.read_bytes() == b"ozgun veriler"
    assert sidecar.read_bytes() == b"bekleyen veriler"


def test_startup_recovery_replace_failure_restores_original_sidecars(tmp_path, monkeypatch):
    import challenge30.database as storage
    backup = tmp_path / "yedek.sqlite3"
    original = Repository(backup)
    original.close()
    destination = tmp_path / "bozuk.sqlite3"
    destination.write_bytes(b"ozgun dosya")
    sidecar = tmp_path / "bozuk.sqlite3-wal"
    sidecar.write_bytes(b"ozgun WAL")
    journal = tmp_path / "bozuk.sqlite3-journal"
    journal.write_bytes(b"ozgun rollback journal")
    def locked(*args):
        raise PermissionError("Dosya başka uygulamada açık")
    monkeypatch.setattr(storage.os, "replace", locked)
    with pytest.raises(PermissionError):
        Repository.recover_database(destination, backup)
    assert destination.read_bytes() == b"ozgun dosya"
    assert sidecar.read_bytes() == b"ozgun WAL"
    assert journal.read_bytes() == b"ozgun rollback journal"
    assert list((tmp_path / "kurtarma").glob("*/bozuk.sqlite3"))[0].read_bytes() == b"ozgun dosya"


def test_first_run_seeding_failure_rolls_back_schema_and_can_be_retried(tmp_path, monkeypatch):
    original = Repository._seed
    def interrupted(repo):
        original(repo)
        raise sqlite3.OperationalError("Yazma sırasında kesinti")
    path = tmp_path / "ilk.sqlite3"
    monkeypatch.setattr(Repository, "_seed", interrupted)
    with pytest.raises(DatabaseRecoveryError):
        Repository(path)
    monkeypatch.setattr(Repository, "_seed", original)
    repo = Repository(path)
    assert len(repo.list_challenges()) == 4
    repo.close()


def test_restore_replaces_data_safely_and_retains_connection_handle(repo, tmp_path):
    challenge = add(repo)
    backup = tmp_path / "yedek.sqlite3"
    target = sqlite3.connect(backup)
    repo.conn.backup(target)
    target.close()
    repo.add_entry(challenge, date(2026, 1, 2), 1800)
    connection = repo.conn
    repo.restore_from(backup)
    assert repo.conn is connection
    assert repo.progress(challenge, date(2026, 1, 2)) == 0
    repo.add_entry(challenge, date(2026, 1, 2), 600)
    bad = tmp_path / "kotu.sqlite3"
    bad.write_bytes(b"corrupt")
    with pytest.raises((sqlite3.DatabaseError, ValueError)):
        repo.restore_from(bad)
    assert repo.progress(challenge, date(2026, 1, 2)) == 600


def test_sessions_range_filter_uses_allocated_workdays(repo):
    challenge = add(repo)
    repo.record_session(challenge, datetime(2026, 1, 2, 3, 45), datetime(2026, 1, 2, 4, 15), 1800, session_id="iki gün")
    assert len(repo.list_sessions(date(2026, 1, 1), date(2026, 1, 1))) == 1
    assert len(repo.list_sessions(date(2026, 1, 2), date(2026, 1, 2))) == 1
    assert repo.list_sessions(date(2026, 1, 3), date(2026, 1, 3)) == []
    assert sum(a["amount"] for a in repo.list_sessions()[0]["allocations"]) == 1800


def test_session_limit_applies_to_sessions_before_bulk_allocations(repo):
    challenge = add(repo)
    repo.record_session(challenge, datetime(2026, 1, 2, 3, 45), datetime(2026, 1, 2, 4, 15), 1800, session_id="ilk")
    repo.record_session(challenge, datetime(2026, 1, 3, 3, 45), datetime(2026, 1, 3, 4, 15), 2400, session_id="son")
    statements = []
    repo.conn.set_trace_callback(statements.append)
    result = repo.list_sessions(limit=1)
    repo.conn.set_trace_callback(None)
    assert [row["id"] for row in result] == ["son"]
    assert result[0]["allocations"] == [{"date": "2026-01-02", "amount": 1200}, {"date": "2026-01-03", "amount": 1200}]
    assert len(statements) == 1
    assert repo.list_sessions(date(2026, 1, 1), date(2026, 1, 1), limit=1)[0]["id"] == "ilk"
    assert repo.list_sessions(limit=0) == []
    with pytest.raises(ValueError):
        repo.list_sessions(limit=-1)


def test_recent_sessions_returns_complete_groups_across_stream_chunks(repo):
    from challenge30.integrations import grouped_sessions
    challenge = add(repo)
    timestamp = datetime(2026, 1, 2, 10)
    for group, count in enumerate((15, 310, 520, 280, 300)):
        for segment in range(count):
            end = timestamp + timedelta(seconds=5)
            repo.record_session(challenge, timestamp, end, 5, note=f"Odak {group}", session_id=f"grup-{group}-{segment:04d}")
            timestamp = end
        timestamp += timedelta(seconds=10)
    expected = grouped_sessions(repo.list_sessions())[:3]
    statements = []
    repo.conn.set_trace_callback(statements.append)
    recent = repo.recent_sessions(3)
    repo.conn.set_trace_callback(None)
    assert len(statements) == 1
    assert all("session_allocations" not in statement for statement in statements)
    for actual, wanted in zip(recent, expected):
        assert {key: actual[key] for key in ("id", "ids", "challenge_id", "start", "end", "seconds", "note")} == {
            key: wanted[key] for key in ("id", "ids", "challenge_id", "start", "end", "seconds", "note")}
    assert [row["seconds"] for row in recent] == [1500, 1400, 2600]
    assert repo.recent_sessions(0) == []
    with pytest.raises(ValueError):
        repo.recent_sessions(-1)


def test_recent_sessions_gap_and_challenge_boundaries_match_history(repo):
    from challenge30.integrations import grouped_sessions
    first, second = add(repo), add(repo)
    samples = [
        (first, datetime(2026, 1, 2, 10), datetime(2026, 1, 2, 10, 1), "A"),
        (first, datetime(2026, 1, 2, 10, 1, 2), datetime(2026, 1, 2, 10, 2), "A"),
        (second, datetime(2026, 1, 2, 10, 2), datetime(2026, 1, 2, 10, 3), "A"),
        (second, datetime(2026, 1, 2, 10, 3, 3), datetime(2026, 1, 2, 10, 4), "A"),
        (second, datetime(2026, 1, 2, 10, 4), datetime(2026, 1, 2, 10, 5), "B"),
    ]
    for index, (challenge, start, end, note) in enumerate(samples):
        repo.record_session(challenge, start, end, (end-start).total_seconds(), note, f"s-{index}")
    expected = grouped_sessions(repo.list_sessions())
    actual = repo.recent_sessions(10)
    assert [(r["ids"], r["seconds"]) for r in actual] == [(r["ids"], r["seconds"]) for r in expected]
    assert len(actual) == 4


def test_recent_sessions_zero_duration_ties_have_same_order_as_history(repo):
    from challenge30.integrations import grouped_sessions
    challenge = add(repo)
    instant = datetime(2026, 1, 2, 12)
    for identity, note in (("a", "Bir"), ("b", "İki"), ("c", "Üç")):
        # Represent historical records created by earlier versions; upgrades keep them.
        with repo.transaction():
            repo.conn.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?)",
                              (identity, challenge, instant.isoformat(), instant.isoformat(), 0, note, instant.isoformat()))
            repo.conn.execute("INSERT INTO session_allocations VALUES(?,?,?)", (identity, "2026-01-02", 0))
    assert [r["id"] for r in repo.recent_sessions(2)] == [r["id"] for r in grouped_sessions(repo.list_sessions())[:2]]


def crashed_rollback_copy(tmp_path, invalid_committed=False):
    """Copy a genuinely spilled transaction and its hot rollback journal."""
    original = tmp_path / "rollback-writer.sqlite3"
    repository = Repository(original)
    cid = add(repository)
    repository.add_entry(cid, date(2026, 1, 2), 1200)
    for offset in range(60):
        repository.set_note(cid, date(2026, 1, 1)+timedelta(days=offset), "Committed " * 600)
    repository.close()
    writer = sqlite3.connect(original, isolation_level=None)
    try:
        writer.execute("PRAGMA journal_mode=DELETE")
        writer.execute("PRAGMA cache_size=5")
        writer.execute("PRAGMA cache_spill=ON")
        committed = '"99:00"' if invalid_committed else '"04:00"'
        pending = '"04:00"' if invalid_committed else '"99:00"'
        writer.execute("UPDATE settings SET value=? WHERE key='cutoff'", (committed,))
        main_before = original.read_bytes()
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE settings SET value=? WHERE key='cutoff'", (pending,))
        writer.execute("UPDATE notes SET note=?", ("Uncommitted " * 2000,))
        assert writer.in_transaction
        assert original.read_bytes() != main_before  # Dirty pages really reached the main file.
        journal = Path(str(original)+"-journal")
        assert journal.stat().st_size > 512
        copied = tmp_path / "crashed-rollback.sqlite3"
        shutil.copyfile(original, copied)
        shutil.copyfile(journal, Path(str(copied)+"-journal"))
        return copied, cid
    finally:
        writer.close()


def test_validation_replays_hot_rollback_only_on_isolated_copy(tmp_path):
    from contextlib import closing
    path, cid = crashed_rollback_copy(tmp_path)
    before = file_set_bytes(path)
    with closing(Repository._validated_backup(path)) as snapshot:
        assert snapshot.execute("SELECT value FROM settings WHERE key='cutoff'").fetchone()[0] == '"04:00"'
        assert snapshot.execute("SELECT amount FROM manual_entries WHERE challenge_id=?", (cid,)).fetchone()[0] == 1200
        assert snapshot.execute("SELECT note FROM notes LIMIT 1").fetchone()[0].startswith("Committed ")
    assert file_set_bytes(path) == before
    repository = Repository(path)
    try:
        assert repository.get_setting("cutoff") == "04:00"
        assert repository.progress(cid, "2026-01-02") == 1200
        assert repository.get_note(cid, "2026-01-01").startswith("Committed ")
    finally:
        repository.close()


def test_failed_hot_rollback_preflight_preserves_every_original_byte(tmp_path, monkeypatch):
    path, _ = crashed_rollback_copy(tmp_path, invalid_committed=True)
    before = file_set_bytes(path)
    def original_must_not_open(_repository):
        pytest.fail("Invalid committed data must be rejected on the isolated rollback copy.")
    monkeypatch.setattr(Repository, "_connect", original_must_not_open)
    with pytest.raises(DatabaseRecoveryError):
        Repository(path)
    assert file_set_bytes(path) == before


def test_unarchive_restores_the_goal_without_a_new_period_and_keeps_the_gap(repo):
    challenge = add(repo)
    repo.add_entry(challenge, date(2026, 1, 5), 3600)
    repo.archive_challenge(challenge, date(2026, 1, 10))
    assert repo.day_goal(challenge, date(2026, 1, 12)) is None
    repo.unarchive_challenge(challenge, date(2026, 1, 15))
    restored = repo.get_challenge(challenge)
    assert not restored["archived"] and restored["archive_date"] is None
    assert len(repo.periods(challenge)) == 1
    assert repo.day_goal(challenge, date(2026, 1, 9)) is not None
    assert repo.day_goal(challenge, date(2026, 1, 12)) is None          # arşivde geçen gün sayılmaz
    assert repo.day_goal(challenge, date(2026, 1, 15)) is not None
    assert repo.progress(challenge, date(2026, 1, 5)) == 3600
    repo.unarchive_challenge(challenge, date(2026, 1, 20))              # etkin hedefte işlem yapmaz
    assert repo.day_goal(challenge, date(2026, 1, 16)) is not None
    Repository._check_database(repo.conn)


def test_unarchive_on_the_archive_day_leaves_no_gap(repo):
    challenge = add(repo)
    repo.archive_challenge(challenge, date(2026, 1, 10))
    repo.unarchive_challenge(challenge, date(2026, 1, 10))
    assert repo.day_goal(challenge, date(2026, 1, 10)) is not None
    assert repo.conn.execute("SELECT COUNT(*) FROM challenge_archives WHERE challenge_id=?",
                             (challenge,)).fetchone()[0] == 0


def test_restart_on_the_open_workday_carries_todays_work_into_the_new_period(repo):
    today = WorkdayService(repo).logical_day(datetime.now())
    challenge = add(repo, start=today - timedelta(days=16))
    repo.add_entry(challenge, today, 1200)
    period = repo.restart_challenge(challenge, today)
    assert repo.day_goal(challenge, today)["period_id"] == period
    assert repo.progress(challenge, today) == 1200
    assert repo.day_goal(challenge, today + timedelta(days=29)) is not None
    assert repo.day_goal(challenge, today - timedelta(days=1))["period_id"] != period
    other = add(repo, start=today - timedelta(days=16))
    repo.add_entry(other, today + timedelta(days=1), 60)
    with pytest.raises(ValueError):
        repo.restart_challenge(other, today)


def test_restarting_every_active_goal_is_atomic_and_skips_fresh_periods(repo):
    today = WorkdayService(repo).logical_day(datetime.now())
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"], today - timedelta(days=400))
    old = add(repo, start=today - timedelta(days=16))
    fresh = add(repo, start=today)
    assert repo.restart_active_challenges(today) == 1
    assert repo.periods(old)[-1]["start_date"] == today.isoformat()
    assert len(repo.periods(fresh)) == 1
    blocked = add(repo, start=today - timedelta(days=5))
    repo.add_entry(blocked, today + timedelta(days=2), 60)
    third = add(repo, start=today - timedelta(days=5))
    with pytest.raises(ValueError):
        repo.restart_active_challenges(today)
    assert len(repo.periods(third)) == 1 and len(repo.periods(blocked)) == 1


def test_erase_all_removes_goals_and_records_but_keeps_preferences(repo):
    challenge = add(repo)
    repo.add_entry(challenge, date(2026, 1, 2), 600, "not")
    repo.set_note(challenge, date(2026, 1, 2), "gün notu")
    repo.record_session(challenge, datetime(2026, 1, 3, 10), datetime(2026, 1, 3, 11), 3600)
    WorkdayService(repo).close_day(datetime(2026, 1, 3, 23))
    repo.archive_challenge(challenge, date(2026, 1, 20))
    repo.set_setting("cutoff", "05:30")
    repo.save_timer_state({"state": "paused"})
    repo.erase_all()
    assert repo.list_challenges(include_archived=True) == [] and repo.list_sessions() == []
    assert repo.closed_days() == set() and repo.load_timer_state() is None
    assert repo.get_setting("logical_day_cursor") is None
    assert repo.get_setting("cutoff") == "05:30" and repo.get_setting("seeded") is True
    for table in ("manual_entries", "notes", "periods", "daily_goals", "goal_versions", "challenge_archives",
                  "session_allocations", "closures", "closure_events"):
        assert repo.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    Repository._check_database(repo.conn)
    fresh = repo.add_challenge("Yeni", "seconds", 600, date(2026, 2, 1))
    assert repo.day_goal(fresh, date(2026, 2, 1)) is not None


def test_natural_day_ignores_early_closures_and_session_days_lists_allocations(repo):
    workdays = WorkdayService(repo)
    now = datetime(2026, 3, 10, 22, 0)
    assert workdays.natural_day(now) == workdays.logical_day(now) == date(2026, 3, 10)
    assert workdays.natural_day(datetime(2026, 3, 11, 3, 59)) == date(2026, 3, 10)
    cid = repo.add_challenge("Gece", "seconds", 3600, date(2026, 3, 10))
    first = repo.record_session(cid, datetime(2026, 3, 10, 21), datetime(2026, 3, 10, 21, 30), 1800)
    workdays.close_day(now)
    assert workdays.logical_day(now) == date(2026, 3, 11) and workdays.natural_day(now) == date(2026, 3, 10)
    second = repo.record_session(cid, datetime(2026, 3, 10, 23), datetime(2026, 3, 10, 23, 10), 600)
    assert repo.session_days([first]) == [date(2026, 3, 10)]
    assert repo.session_days([first, second]) == [date(2026, 3, 10), date(2026, 3, 11)]
    assert repo.session_days([]) == []


def test_an_early_day_end_can_be_taken_back_until_new_work_is_recorded(repo):
    workdays = WorkdayService(repo)
    cid = repo.add_challenge("Gece", "seconds", 3600, date(2026, 3, 10))
    repo.record_session(cid, datetime(2026, 3, 10, 21), datetime(2026, 3, 10, 21, 30), 1800)
    with pytest.raises(ValueError, match="erken bitirilmiş"):
        workdays.undo_close(datetime(2026, 3, 10, 22))
    workdays.close_day(datetime(2026, 3, 10, 22))
    assert workdays.logical_day(datetime(2026, 3, 10, 22, 5)) == date(2026, 3, 11)
    assert workdays.undo_close(datetime(2026, 3, 10, 22, 5)) == date(2026, 3, 10)
    assert workdays.logical_day(datetime(2026, 3, 10, 22, 6)) == date(2026, 3, 10)
    assert repo.closed_days() == set()
    # Geri açılan günde kaydedilen çalışma yine o güne yazılır.
    repo.record_session(cid, datetime(2026, 3, 10, 22, 10), datetime(2026, 3, 10, 22, 20), 600,
                        minimum_day=workdays.logical_day(datetime(2026, 3, 10, 22, 10)))
    assert repo.progress(cid, date(2026, 3, 10)) == 2400 and repo.progress(cid, date(2026, 3, 11)) == 0
    # Yeni güne çalışma yazıldıktan sonra geri alınamaz.
    workdays.close_day(datetime(2026, 3, 10, 23))
    repo.record_session(cid, datetime(2026, 3, 10, 23, 5), datetime(2026, 3, 10, 23, 15), 600)
    assert repo.progress(cid, date(2026, 3, 11)) == 600
    with pytest.raises(ValueError, match="geri açılamaz"):
        workdays.undo_close(datetime(2026, 3, 10, 23, 30))
    assert workdays.logical_day(datetime(2026, 3, 10, 23, 30)) == date(2026, 3, 11)
    # Takvim günü geldikten sonra geri alınacak bir şey kalmaz.
    with pytest.raises(ValueError, match="erken bitirilmiş"):
        workdays.undo_close(datetime(2026, 3, 11, 9))


def test_session_first_day_survives_checkpoint_compaction(repo):
    cid = repo.add_challenge("Gece", "seconds", 3600, date(2026, 3, 10))
    start = datetime(2026, 3, 11, 3, 59, 50)                # ten seconds before the cutoff
    for index in range(4):
        repo.record_session(cid, start + timedelta(seconds=5 * index), start + timedelta(seconds=5 * index + 5), 5,
                            session_id=f"abc:{index}")
    repo.record_session(cid, start, start + timedelta(seconds=5), 5, session_id="abcd:0", minimum_day=date(2026, 3, 12))
    assert repo.session_first_day("abc") == date(2026, 3, 10)
    assert repo.session_first_day("abcd") == date(2026, 3, 12)
    assert repo.session_first_day("missing") is None
    assert repo.compact_sessions() >= 1
    assert repo.session_first_day("abc") == date(2026, 3, 10)
    assert repo.progress(cid, date(2026, 3, 10)) == 10 and repo.progress(cid, date(2026, 3, 11)) == 10
