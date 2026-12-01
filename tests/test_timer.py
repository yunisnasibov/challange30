from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timedelta
import sqlite3
import threading

import pytest

from challenge30.timer import TimerEngine


class Clocks:
    def __init__(self, wall=None):
        self.wall = wall or datetime(2026, 10, 8, 10)
        self.mono = 100.0

    def advance(self, seconds, *, wall_seconds=None):
        self.mono += seconds
        self.wall += timedelta(seconds=seconds if wall_seconds is None else wall_seconds)


class MemoryRepository:
    """A transactional store which rejects duplicate session identifiers."""
    def __init__(self):
        self.lock = threading.RLock()
        self.challenges = {
            1: {"id": 1, "unit": "seconds", "archived": False},
            2: {"id": 2, "unit": "seconds", "archived": False},
            3: {"id": 3, "unit": "pages", "archived": False},
        }
        self.sessions = {}
        self.timer_state = None
        self.fail_state_once = False
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE closure_events(id INTEGER PRIMARY KEY, work_date TEXT, closed_at TEXT)")

    def get_challenge(self, challenge_id):
        return self.challenges.get(challenge_id)

    def get_setting(self, key, default=None):
        return default

    def closed_days(self):
        return set()

    def day_goal(self, challenge_id, day):
        challenge = self.get_challenge(challenge_id)
        return {"unit": challenge["unit"]} if challenge else None

    @contextmanager
    def transaction(self):
        before = copy.deepcopy((self.sessions, self.timer_state))
        try:
            yield
        except BaseException:
            self.sessions, self.timer_state = before
            raise

    def record_session(self, challenge_id, start, end, seconds, note="", session_id=None, **allocation_context):
        if session_id not in self.sessions:
            self.sessions[session_id] = {
                "challenge_id": challenge_id, "start": start, "end": end,
                "seconds": seconds, "note": note,
            }
        return session_id

    def save_timer_state(self, value):
        if self.fail_state_once:
            self.fail_state_once = False
            raise OSError("Simulated full disk")
        self.timer_state = copy.deepcopy(value)

    def load_timer_state(self):
        return copy.deepcopy(self.timer_state)

    def seconds(self, challenge_id=None):
        return sum(s["seconds"] for s in self.sessions.values()
                   if challenge_id is None or s["challenge_id"] == challenge_id)


@pytest.fixture
def timer_setup():
    repo, clocks = MemoryRepository(), Clocks()
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    return timer, repo, clocks


def advance_sample(timer, clocks, seconds, step=1):
    remaining = seconds
    while remaining > 0:
        amount = min(step, remaining)
        clocks.advance(amount)
        timer.tick()
        remaining -= amount


def test_fractional_monotonic_time_pause_resume_and_extra_work(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1, "Derin çalışma")
    advance_sample(timer, clocks, 10.25, step=0.25)
    timer.pause()
    assert timer.state == "paused"
    assert timer.elapsed == pytest.approx(10.25)
    assert repo.seconds() == pytest.approx(10.25)
    clocks.advance(3600)
    timer.resume()
    advance_sample(timer, clocks, 5.5, step=0.5)
    timer.stop()
    assert repo.seconds(1) == pytest.approx(15.75)
    assert all(s["note"] == "Derin çalışma" for s in repo.sessions.values())
    assert timer.state == "idle" and timer.challenge_id is None
    assert repo.timer_state is None


def test_immediate_timer_transitions_do_not_create_empty_sessions(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    timer.tick()
    timer.pause()
    timer.resume()
    timer.start(2)
    timer.shutdown()
    timer.stop()
    assert repo.sessions == {}
    assert repo.timer_state is None
    timer.start(1)
    clocks.advance(0.125)
    timer.stop()
    assert repo.seconds() == pytest.approx(0.125)
    assert len(repo.sessions) == 1


def test_duplicate_start_does_not_reset_or_duplicate_work(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 6)
    timer.start(1)
    assert timer.elapsed == 6
    clocks.advance(2)
    timer.pause()
    timer.pause()
    timer.start(1)
    advance_sample(timer, clocks, 1)
    timer.stop()
    timer.stop()
    assert repo.seconds() == 9


def test_switch_flushes_original_challenge_and_starts_only_one(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1, "Trading")
    advance_sample(timer, clocks, 7)
    clocks.advance(0.25)
    timer.start(2, "Kodlama")
    assert repo.seconds(1) == 7.25
    assert timer.challenge_id == 2 and timer.state == "running"
    assert timer.elapsed == 0
    advance_sample(timer, clocks, 2.75, step=0.25)
    timer.stop()
    assert repo.seconds(2) == 2.75
    assert repo.seconds() == 10


def test_failed_checkpoint_rolls_back_work_and_cursor_then_retries_once(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 4)
    repo.fail_state_once = True
    clocks.advance(1)
    with pytest.raises(OSError):
        timer.tick()
    assert repo.seconds() == 0
    assert repo.timer_state["elapsed"] == 0
    assert timer.elapsed == 5
    timer.tick()
    assert repo.seconds() == 5
    assert repo.timer_state["elapsed"] == 5
    timer.stop()
    assert repo.seconds() == 5


def test_abrupt_restart_recovers_only_committed_samples_and_stays_paused(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 7)
    assert repo.seconds() == 5
    clocks.advance(3 * 24 * 3600)
    recovered = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    assert recovered.state == "idle"
    info = recovered.recover()
    assert info["was_running"]
    assert recovered.state == "paused"
    assert recovered.elapsed == 5
    recovered.tick()
    assert repo.seconds() == 5
    recovered.resume()
    advance_sample(recovered, clocks, 3)
    recovered.stop()
    assert repo.seconds() == 8


@pytest.mark.parametrize("mono_gap,wall_gap,reason", [
    (600, 600, "sampling_gap"),
    (1, 3601, "clock_change"),
    (1, -3599, "clock_change"),
    (-1, 1, "clock_change"),
    (600, 1, "clock_change"),
])
def test_sleep_or_clock_jump_saves_known_work_and_discards_ambiguous_time(
    timer_setup, mono_gap, wall_gap, reason
):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 7)
    last_known = clocks.wall
    clocks.advance(mono_gap, wall_seconds=wall_gap)
    event = timer.tick()
    assert event["event"] == "paused" and event["reason"] == reason
    assert timer.state == "paused" and timer.elapsed == 7
    assert repo.seconds() == 7
    assert max(s["end"] for s in repo.sessions.values()) == last_known
    timer.stop()
    assert repo.seconds() == 7


def test_native_suspend_discards_unsampled_interval(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 3)
    clocks.advance(200)
    event = timer.suspend()
    assert event["reason"] == "system_suspend"
    assert repo.seconds() == 3
    assert timer.state == "paused"


def test_failed_suspend_save_cannot_resample_discarded_time_on_retry(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 3)
    clocks.advance(5)
    repo.fail_state_once = True
    with pytest.raises(OSError):
        timer.suspend()
    # A short resume gap must stay excluded, just like a long suspend gap.
    clocks.advance(2)
    event = timer.tick()
    assert event["reason"] == "system_suspend"
    assert timer.state == "paused" and timer.elapsed == 3
    assert repo.seconds() == 3
    assert repo.timer_state["last_reason"] == "system_suspend"
    timer.resume()
    advance_sample(timer, clocks, 1.25, step=0.25)
    timer.stop()
    assert repo.seconds() == pytest.approx(4.25)


def test_failed_clock_interruption_stays_excluded_after_clock_is_corrected(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 3)
    last_known_wall = clocks.wall
    clocks.advance(1, wall_seconds=61)
    repo.fail_state_once = True
    with pytest.raises(OSError):
        timer.tick()
    # Restoring the wall clock cannot turn the rejected sample into new work.
    clocks.advance(1, wall_seconds=0)
    clocks.wall = last_known_wall + timedelta(seconds=2)
    event = timer.tick()
    assert event["reason"] == "clock_change"
    assert event["discarded_seconds"] == 1
    assert timer.state == "paused" and timer.elapsed == repo.seconds() == 3
    timer.stop()


def test_failed_checkpoint_freezes_measurement_until_recording_retry(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 4)
    repo.fail_state_once = True
    clocks.advance(1)
    with pytest.raises(OSError):
        timer.tick()
    # Time spent resolving a storage fault is not an active focus session.
    clocks.advance(2)
    timer.pause()
    assert timer.state == "paused" and timer.elapsed == repo.seconds() == 5
    assert repo.timer_state["last_reason"] == "recording_error"
    timer.resume()
    advance_sample(timer, clocks, 2)
    timer.stop()
    assert repo.seconds() == 7


def test_failed_eligibility_read_cannot_validate_the_gap_on_retry(timer_setup, monkeypatch):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 3)
    original_goal = repo.day_goal

    def fail(_challenge_id, _day):
        raise OSError("Veri okuma hatası")

    monkeypatch.setattr(repo, "day_goal", fail)
    clocks.advance(1)
    with pytest.raises(OSError):
        timer.tick()
    clocks.advance(2)
    monkeypatch.setattr(repo, "day_goal", original_goal)
    timer.pause()
    assert timer.state == "paused" and timer.elapsed == repo.seconds() == 3
    assert repo.timer_state["last_reason"] == "recording_error"
    timer.stop()


def test_repeated_failed_pause_reuses_exact_checkpoint_and_keeps_cutoff_dates(tmp_path, monkeypatch):
    from challenge30.database import Repository

    repo = Repository(tmp_path / "challenge30.sqlite3")
    clocks = Clocks(datetime(2026, 10, 8, 3, 59, 54))
    yesterday = clocks.wall.date() - timedelta(days=1)
    challenge = repo.add_challenge("Odak", "seconds", 60, yesterday)
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    original_save, original_record = repo.save_timer_state, repo.record_session
    attempted = []

    def record(*args, **kwargs):
        attempted.append((kwargs["session_id"], args[1], args[2], args[3]))
        return original_record(*args, **kwargs)

    def fail(_state):
        raise OSError("Disk dolu")

    monkeypatch.setattr(repo, "record_session", record)
    monkeypatch.setattr(repo, "save_timer_state", fail)
    advance_sample(timer, clocks, 4)
    clocks.advance(1)
    with pytest.raises(OSError):
        timer.tick()
    for _ in range(2):
        clocks.advance(1)
        with pytest.raises(OSError):
            timer.pause()
        assert timer.elapsed == 5 and repo.list_sessions() == []
        assert repo.load_timer_state()["elapsed"] == 0
    monkeypatch.setattr(repo, "save_timer_state", original_save)
    timer.pause()
    assert len(attempted) == 4 and all(value == attempted[0] for value in attempted)
    assert repo.progress(challenge, yesterday) == 5
    assert repo.progress(challenge, clocks.wall.date()) == 0
    recovered = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    assert recovered.recover()["elapsed"] == 5
    assert recovered.state == "paused"
    recovered.resume()
    advance_sample(recovered, clocks, 1.25, step=0.25)
    recovered.stop()
    assert repo.progress(challenge, yesterday) == 5
    assert repo.progress(challenge, clocks.wall.date()) == pytest.approx(1.25)
    assert sum(row["seconds"] for row in repo.list_sessions()) == pytest.approx(6.25)
    repo.close()


def test_deliberate_shutdown_flushes_fractional_work_and_preserves_paused_state(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 2.5, step=0.5)
    clocks.advance(0.25)
    timer.shutdown()
    assert repo.seconds() == 2.75
    recovered = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    info = recovered.recover()
    assert not info["was_running"]
    assert recovered.state == "paused" and recovered.elapsed == 2.75


def test_invalid_challenge_does_not_interrupt_running_timer(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 2)
    for challenge_id in [3, 999]:
        with pytest.raises(ValueError):
            timer.start(challenge_id)
    assert timer.challenge_id == 1 and timer.state == "running"
    timer.stop()
    assert repo.seconds() == 2


def test_invalid_saved_metadata_is_reported_without_losing_sessions(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 5)
    repo.timer_state["elapsed"] = float("nan")
    recovered = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    assert recovered.recover()["reason"] == "invalid_state"
    assert recovered.state == "idle"
    assert repo.seconds() == 5


@pytest.mark.parametrize("field,value", [
    ("challenge_id", 1.5), ("challenge_id", True),
    ("next_segment", 1.5), ("next_segment", True),
    ("session_key", None), ("session_key", 123),
    ("version", True), ("elapsed", True),
])
def test_corrupt_recovery_cursor_is_rejected_without_coercing_identity(timer_setup, field, value):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 5)
    repo.timer_state[field] = value
    recovered = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    assert recovered.recover()["reason"] == "invalid_state"
    assert recovered.state == "idle" and recovered.challenge_id is None
    assert repo.seconds(1) == 5 and repo.seconds(2) == 0
    assert len(repo.sessions) == 1


def test_checkpoint_segment_endpoint_crosses_midnight_without_rounding(timer_setup):
    timer, repo, clocks = timer_setup
    clocks.wall = datetime(2026, 10, 8, 23, 59, 57)
    timer.start(1)
    advance_sample(timer, clocks, 6.25, step=0.25)
    timer.stop()
    sessions = list(repo.sessions.values())
    assert sessions[0]["start"] == datetime(2026, 10, 8, 23, 59, 57)
    assert sessions[-1]["end"] == datetime(2026, 10, 9, 0, 0, 3, 250000)
    assert repo.seconds() == 6.25


def test_sqlite_crash_recovery_and_cutoff_allocations(tmp_path):
    from challenge30.database import Repository

    path = tmp_path / "challenge30.sqlite3"
    repo = Repository(path)
    clocks = Clocks(datetime(2026, 10, 8, 3, 59, 57))
    challenge = repo.add_challenge("Odak", "seconds", 4, datetime(2026, 10, 7).date())
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    advance_sample(timer, clocks, 7)
    assert repo.progress(challenge, "2026-10-07") == 3
    assert repo.progress(challenge, "2026-10-08") == 2
    repo.close()  # Simulate termination with two trusted, uncommitted seconds.

    clocks.advance(24 * 3600)
    reopened = Repository(path)
    recovered = TimerEngine(reopened, lambda: clocks.wall, lambda: clocks.mono)
    assert recovered.recover()["elapsed"] == 5
    assert recovered.state == "paused"
    recovered.resume()
    advance_sample(recovered, clocks, 3)
    recovered.stop()
    assert sum(s["seconds"] for s in reopened.list_sessions()) == 8
    assert reopened.progress(challenge, "2026-10-09") == 3
    assert reopened.load_timer_state() is None
    reopened.close()


def test_sqlite_atomic_timer_checkpoint_failure(tmp_path, monkeypatch):
    from challenge30.database import Repository

    repo = Repository(tmp_path / "challenge30.sqlite3")
    clocks = Clocks()
    challenge = repo.add_challenge("Odak", "seconds", 4, clocks.wall.date())
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    original = repo.save_timer_state

    def fail(_value):
        raise OSError("Disk dolu")

    monkeypatch.setattr(repo, "save_timer_state", fail)
    clocks.advance(5)
    with pytest.raises(OSError):
        timer.tick()
    assert repo.list_sessions() == []
    assert repo.load_timer_state()["elapsed"] == 0
    monkeypatch.setattr(repo, "save_timer_state", original)
    timer.tick()
    assert sum(s["seconds"] for s in repo.list_sessions()) == 5
    assert repo.progress(challenge, clocks.wall.date()) == 5
    timer.stop()
    repo.close()


def test_closing_workday_pauses_timer_and_routes_resumed_work_to_next_day(tmp_path):
    from challenge30.database import Repository
    from challenge30.domain import WorkdayService

    repo = Repository(tmp_path / "challenge30.sqlite3")
    clocks = Clocks(datetime(2026, 10, 8, 1, 59, 57))
    challenge = repo.add_challenge("Odak", "seconds", 3, datetime(2026, 10, 7).date())
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    advance_sample(timer, clocks, 3)
    timer.pause()
    closed = WorkdayService(repo).close_day(clocks.wall)
    assert closed.isoformat() == "2026-10-07"
    assert timer.state == "paused"
    timer.resume()
    advance_sample(timer, clocks, 2.5, step=0.5)
    timer.stop()
    assert repo.progress(challenge, "2026-10-07") == 3
    assert repo.progress(challenge, "2026-10-08") == 2.5
    assert closed in repo.closed_days()
    repo.close()


def test_future_unit_change_keeps_current_day_timer_valid_and_guards_changed_day(tmp_path):
    from challenge30.database import Repository

    repo = Repository(tmp_path / "challenge30.sqlite3")
    clocks = Clocks()
    challenge = repo.add_challenge("Odak", "seconds", 60, clocks.wall.date())
    tomorrow = clocks.wall.date() + timedelta(days=1)
    repo.edit_challenge(challenge, unit="pages", target=5, effective_date=tomorrow)
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    advance_sample(timer, clocks, 5)
    timer.pause()
    assert repo.progress(challenge, clocks.wall.date()) == 5
    clocks.advance(24 * 3600)
    recovered = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    assert recovered.recover()["elapsed"] == 5
    assert recovered.state == "paused"
    with pytest.raises(ValueError, match="süre hedefli"):
        recovered.resume()
    assert recovered.elapsed == 5
    recovered.stop()
    repo.close()


@pytest.mark.parametrize("next_unit", ["pages", "items", "check"])
def test_running_timer_preserves_fractional_work_and_pauses_at_changed_unit_cutoff(tmp_path, next_unit):
    from challenge30.database import Repository

    repo = Repository(tmp_path / "challenge30.sqlite3")
    clocks = Clocks(datetime(2026, 10, 8, 3, 59, 58, 875000))
    yesterday = clocks.wall.date() - timedelta(days=1)
    challenge = repo.add_challenge("Odak", "seconds", 60, yesterday)
    repo.edit_challenge(challenge, unit=next_unit, target=1, effective_date=clocks.wall.date())
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    clocks.advance(0.375)
    timer.tick()
    clocks.advance(1.5)
    event = timer.tick()

    assert event["reason"] == "unit_change"
    assert event["discarded_seconds"] == pytest.approx(0.75)
    assert timer.state == "paused" and timer.elapsed == pytest.approx(1.125)
    assert repo.progress(challenge, yesterday) == pytest.approx(1.125)
    assert repo.progress(challenge, clocks.wall.date()) == 0
    assert repo.daily_seconds(challenge, clocks.wall.date()) == 0
    sessions = repo.list_sessions()
    assert len(sessions) == 1 and sessions[0]["end"] == "2026-10-08T04:00:00"
    assert sessions[0]["seconds"] == pytest.approx(1.125)
    assert repo.load_timer_state()["last_reason"] == "unit_change"
    with pytest.raises(ValueError, match="süre hedefli"):
        timer.resume()
    clocks.advance(20)
    assert timer.tick() is None
    timer.stop()
    assert sum(s["seconds"] for s in repo.list_sessions()) == pytest.approx(1.125)
    repo.close()


def test_exact_cutoff_pauses_before_any_work_on_non_time_day_and_recovers_safely(tmp_path):
    from challenge30.database import Repository

    repo = Repository(tmp_path / "challenge30.sqlite3")
    clocks = Clocks(datetime(2026, 10, 8, 3, 59, 59, 750000))
    challenge = repo.add_challenge("Odak", "seconds", 60, clocks.wall.date() - timedelta(days=1))
    repo.edit_challenge(challenge, unit="pages", target=5, effective_date=clocks.wall.date())
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    clocks.advance(0.25)
    event = timer.tick()
    assert event["reason"] == "unit_change" and event["discarded_seconds"] == 0
    assert timer.elapsed == pytest.approx(0.25)
    recovered = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    assert recovered.recover()["elapsed"] == pytest.approx(0.25)
    assert recovered.state == "paused"
    with pytest.raises(ValueError, match="süre hedefli"):
        recovered.resume()
    recovered.stop()
    assert sum(s["seconds"] for s in repo.list_sessions()) == pytest.approx(0.25)
    repo.close()


def test_running_timer_continues_across_cutoff_when_next_goal_remains_seconds(tmp_path):
    from challenge30.database import Repository

    repo = Repository(tmp_path / "challenge30.sqlite3")
    clocks = Clocks(datetime(2026, 10, 8, 3, 59, 58, 875000))
    yesterday = clocks.wall.date() - timedelta(days=1)
    challenge = repo.add_challenge("Odak", "seconds", 60, yesterday)
    repo.edit_challenge(challenge, target=120, effective_date=clocks.wall.date())
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    advance_sample(timer, clocks, 3.75, step=0.25)
    assert timer.state == "running" and timer.elapsed == pytest.approx(3.75)
    timer.stop()
    assert repo.progress(challenge, yesterday) == pytest.approx(1.125)
    assert repo.progress(challenge, clocks.wall.date()) == pytest.approx(2.625)
    assert sum(s["seconds"] for s in repo.list_sessions()) == pytest.approx(3.75)
    repo.close()


def test_explicit_closure_advancing_into_non_time_goal_preserves_pre_closure_work(tmp_path):
    from challenge30.database import Repository
    from challenge30.domain import WorkdayService

    repo = Repository(tmp_path / "challenge30.sqlite3")
    clocks = Clocks(datetime(2026, 10, 8, 1, 59, 57, 750000))
    yesterday = clocks.wall.date() - timedelta(days=1)
    challenge = repo.add_challenge("Odak", "seconds", 60, yesterday)
    repo.edit_challenge(challenge, unit="pages", target=5, effective_date=clocks.wall.date())
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    clocks.advance(0.25)
    timer.tick()
    clocks.advance(0.75)
    assert WorkdayService(repo).close_day(clocks.wall) == yesterday
    clocks.advance(0.5)
    event = timer.tick()
    assert event["reason"] == "unit_change"
    assert event["discarded_seconds"] == pytest.approx(0.5)
    assert timer.state == "paused" and timer.elapsed == pytest.approx(1.0)
    assert repo.progress(challenge, yesterday) == pytest.approx(1.0)
    assert repo.daily_seconds(challenge, clocks.wall.date()) == 0
    with pytest.raises(ValueError, match="süre hedefli"):
        timer.resume()
    timer.stop()
    repo.close()


def test_unit_boundary_checkpoint_failure_is_atomic_and_retry_keeps_fractional_work(tmp_path, monkeypatch):
    from challenge30.database import Repository

    repo = Repository(tmp_path / "challenge30.sqlite3")
    clocks = Clocks(datetime(2026, 10, 8, 3, 59, 59, 123456))
    yesterday = clocks.wall.date() - timedelta(days=1)
    challenge = repo.add_challenge("Odak", "seconds", 60, yesterday)
    repo.edit_challenge(challenge, unit="pages", target=5, effective_date=clocks.wall.date())
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    original = repo.save_timer_state

    def fail(_value):
        raise OSError("Disk dolu")

    monkeypatch.setattr(repo, "save_timer_state", fail)
    clocks.advance(0.987654)
    with pytest.raises(OSError):
        timer.tick()
    assert repo.list_sessions() == [] and repo.load_timer_state()["elapsed"] == 0
    assert timer.elapsed == pytest.approx(0.876544)
    monkeypatch.setattr(repo, "save_timer_state", original)
    event = timer.tick()
    assert event["reason"] == "unit_change" and timer.state == "paused"
    assert event["discarded_seconds"] == pytest.approx(0.11111)
    assert repo.progress(challenge, yesterday) == pytest.approx(0.876544)
    assert repo.daily_seconds(challenge, clocks.wall.date()) == 0
    assert len(repo.list_sessions()) == 1
    timer.stop()
    assert len(repo.list_sessions()) == 1
    repo.close()


def test_timer_started_after_clock_rollback_never_allocates_new_work_to_closed_day(tmp_path):
    from challenge30.database import Repository
    from challenge30.domain import WorkdayService

    repo = Repository(tmp_path / "challenge30.sqlite3")
    clocks = Clocks(datetime(2026, 10, 8, 12))
    closed_day = clocks.wall.date()
    challenge = repo.add_challenge("Odak", "seconds", 60, closed_day)
    assert WorkdayService(repo).close_day(clocks.wall) == closed_day
    clocks.wall -= timedelta(hours=1)
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    timer.start(challenge)
    advance_sample(timer, clocks, 6.25, step=0.25)
    timer.stop()
    assert repo.daily_seconds(challenge, closed_day) == 0
    assert repo.daily_seconds(challenge, closed_day + timedelta(days=1)) == pytest.approx(6.25)
    assert sum(s["seconds"] for s in repo.list_sessions()) == pytest.approx(6.25)
    assert closed_day in repo.closed_days()
    repo.close()


def test_new_workday_restarts_the_session_counter_without_losing_work(timer_setup):
    timer, repo, clocks = timer_setup
    clocks.wall = datetime(2026, 10, 8, 3, 59, 50)          # ten seconds before the 04:00 cutoff
    timer.start(1)
    assert timer.session_day == datetime(2026, 10, 7).date()
    advance_sample(timer, clocks, 20)
    assert timer.elapsed == pytest.approx(20)
    first_key = repo.timer_state["session_key"]
    timer.restart_session()
    assert timer.state == "running" and timer.challenge_id == 1
    assert timer.elapsed == 0 and timer.session_day == datetime(2026, 10, 8).date()
    assert repo.seconds(1) == pytest.approx(20)             # everything measured so far is saved
    assert repo.timer_state["session_key"] != first_key and repo.timer_state["elapsed"] == 0
    assert repo.timer_state["session_day"] == "2026-10-08"
    advance_sample(timer, clocks, 7)
    timer.stop()
    assert repo.seconds(1) == pytest.approx(27)


def test_restarting_a_paused_or_idle_session_only_ends_it(timer_setup):
    timer, repo, clocks = timer_setup
    timer.restart_session()
    assert timer.state == "idle"
    timer.start(1)
    advance_sample(timer, clocks, 6)
    timer.pause()
    timer.restart_session()
    assert timer.state == "idle" and timer.elapsed == 0 and repo.timer_state is None
    assert repo.seconds(1) == pytest.approx(6)


def test_failed_session_restart_keeps_the_previous_counter_for_a_retry(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 3)
    key = repo.timer_state["session_key"]
    saves = []
    real_save = repo.save_timer_state

    def fail_second(value):
        saves.append(value)
        if len(saves) == 2:
            raise OSError("Simulated full disk")
        real_save(value)

    repo.save_timer_state = fail_second
    with pytest.raises(OSError):
        timer.restart_session()
    repo.save_timer_state = real_save
    assert timer.elapsed == pytest.approx(3) and repo.timer_state["session_key"] == key
    assert repo.seconds(1) == pytest.approx(3)
    assert timer.tick()["reason"] == "recording_error" and timer.state == "paused"
    assert repo.seconds(1) == pytest.approx(3)


def test_recovery_restores_or_derives_the_session_workday(timer_setup):
    timer, repo, clocks = timer_setup
    timer.start(1)
    advance_sample(timer, clocks, 5)
    saved = repo.load_timer_state()
    restored = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    restored.recover()
    assert restored.session_day == clocks.wall.date()
    # Checkpoints written by earlier versions have no session day: it follows the last sample.
    saved.pop("session_day")
    repo.timer_state = saved
    legacy = TimerEngine(repo, lambda: clocks.wall + timedelta(days=2), lambda: clocks.mono)
    legacy.recover()
    assert legacy.state == "paused" and legacy.session_day == clocks.wall.date()
