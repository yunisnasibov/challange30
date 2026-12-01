"""Checkpoint compaction and non-pausing saves keep totals exact (1.2.3)."""
from __future__ import annotations

from datetime import datetime, timedelta
import sqlite3

import pytest

from challenge30.backups import BackupService
from challenge30.database import Repository
from challenge30.domain import WorkdayService
from challenge30.reports import StatsService
from challenge30.timer import TimerEngine


class Clocks:
    def __init__(self, wall):
        self.wall = wall
        self.mono = 50.0

    def advance(self, seconds):
        self.wall += timedelta(seconds=seconds)
        self.mono += seconds


@pytest.fixture
def setup(tmp_path):
    repo = Repository(tmp_path / "data.sqlite3")
    clocks = Clocks(datetime.now().replace(hour=12, minute=0, second=0, microsecond=0))
    timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    yield repo, clocks, timer
    repo.close()


def run(timer, clocks, seconds):
    for _ in range(seconds):
        clocks.advance(1)
        timer.tick()


def snapshot(repo, clocks):
    """Everything a user can see that depends on stored sessions."""
    stats = StatsService(repo, now=lambda: clocks.wall)
    today = WorkdayService(repo).logical_day(clocks.wall)
    report = stats.report(today - timedelta(days=3), today + timedelta(days=1))
    per_day = repo.conn.execute(
        "SELECT s.challenge_id,a.work_date,ROUND(SUM(a.amount),6) FROM session_allocations a "
        "JOIN sessions s ON s.id=a.session_id GROUP BY s.challenge_id,a.work_date ORDER BY 1,2").fetchall()
    return ([tuple(row) for row in per_day], round(report["total_seconds"], 6), report["completion"],
            [(d["date"], round(d["actual_seconds"], 6), d["completion"]) for d in report["daily"]],
            stats.streaks(as_of=today))


def test_compaction_joins_checkpoints_and_keeps_every_total(setup):
    repo, clocks, timer = setup
    first, second = [c["id"] for c in repo.list_challenges()[:2]]
    timer.start(first, "sabah")
    run(timer, clocks, 62)
    timer.pause()
    clocks.advance(600)                      # a real break stays a separate row
    timer.resume()
    run(timer, clocks, 33)
    timer.start(second)                      # switching closes the first run
    run(timer, clocks, 21)
    timer.stop()
    before_rows = repo.conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    before = snapshot(repo, clocks)
    assert before_rows > 20
    assert repo.compact_sessions(dry_run=True) == before_rows - 3
    assert repo.conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == before_rows
    assert repo.compact_sessions() == before_rows - 3
    rows = repo.conn.execute("SELECT challenge_id,seconds,note FROM sessions ORDER BY start").fetchall()
    assert [(r[0], r[1], r[2]) for r in rows] == [(first, 62.0, "sabah"), (first, 33.0, "sabah"), (second, 21.0, "")]
    assert snapshot(repo, clocks) == before
    assert repo.compact_sessions() == 0
    Repository._check_database(repo.conn)    # the same validation used for startup and restore


def test_compaction_keeps_day_split_across_cutoff_and_closed_days(setup):
    repo, clocks, timer = setup
    challenge = repo.list_challenges()[0]["id"]
    clocks.wall = clocks.wall.replace(hour=3, minute=59, second=30)
    first_day = WorkdayService(repo).logical_day(clocks.wall)
    timer.start(challenge)
    run(timer, clocks, 70)                   # crosses the 04:00 boundary
    timer.stop()
    closed = WorkdayService(repo).close_day(clocks.wall)
    before = snapshot(repo, clocks)
    assert repo.compact_sessions() > 0
    assert snapshot(repo, clocks) == before
    assert repo.progress(challenge, first_day) == pytest.approx(30.0)
    assert repo.progress(challenge, first_day + timedelta(days=1)) == pytest.approx(40.0)
    merged = repo.list_sessions()
    assert len(merged) == 1 and len(merged[0]["allocations"]) == 2
    # Scaling a corrected, merged session still distributes proportionally.
    repo.reopen_day(closed)
    repo.update_session(merged[0]["id"], 140.0)
    assert repo.progress(challenge, first_day) == pytest.approx(60.0)


def test_compaction_leaves_live_checkpoint_manual_and_legacy_rows(setup):
    repo, clocks, timer = setup
    challenge = repo.list_challenges()[0]["id"]
    manual = repo.record_session(challenge, clocks.wall - timedelta(hours=3), clocks.wall - timedelta(hours=2), 3600)
    repo.conn.execute("INSERT INTO sessions VALUES('eski:0',?,?,?,0,'',?)",
                      (challenge, clocks.wall.isoformat(), clocks.wall.isoformat(), clocks.wall.isoformat()))
    timer.start(challenge)
    run(timer, clocks, 20)                   # still running: four saved checkpoints
    state = repo.load_timer_state()
    newest = f"{state['session_key']}:{state['next_segment'] - 1}"
    assert repo.compact_sessions() == 2      # three older checkpoints become one
    ids = {row[0] for row in repo.conn.execute("SELECT id FROM sessions")}
    assert {manual, "eski:0", newest} <= ids and len(ids) == 4
    run(timer, clocks, 10)                   # the timer keeps writing new segments
    timer.stop()
    assert repo.compact_sessions() > 0
    assert repo.progress(challenge, WorkdayService(repo).logical_day(clocks.wall)) == pytest.approx(3630.0)
    assert sum(s["seconds"] for s in repo.list_sessions()) == pytest.approx(3630.0)


def test_compacted_database_survives_backup_restore_and_reopen(setup, tmp_path):
    repo, clocks, timer = setup
    challenge = repo.list_challenges()[0]["id"]
    timer.start(challenge)
    run(timer, clocks, 45)
    timer.stop()
    repo.compact_sessions()
    repo.reclaim_space()
    backup = BackupService(repo).manual_backup(tmp_path / "kopya.sqlite3")
    BackupService.verify(backup)
    with sqlite3.connect(backup) as copy:
        assert copy.execute("SELECT COUNT(*),SUM(seconds) FROM sessions").fetchone() == (1, 45.0)
    repo.close()                             # full startup validation accepts the result
    reopened = Repository(tmp_path / "data.sqlite3")
    try:
        assert [s["seconds"] for s in reopened.list_sessions()] == [45.0]
    finally:
        reopened.close()


def test_flush_saves_without_pausing_and_retries_safely(setup, monkeypatch):
    repo, clocks, timer = setup
    challenge = repo.list_challenges()[0]["id"]
    timer.start(challenge)
    clocks.advance(3)
    timer.tick()
    assert timer.unsaved_seconds == 3 and repo.list_sessions() == []
    timer.flush()
    assert timer.state == "running" and timer.unsaved_seconds == 0
    assert sum(s["seconds"] for s in repo.list_sessions()) == 3
    clocks.advance(2)
    real = repo.record_session
    monkeypatch.setattr(repo, "record_session", lambda *a, **k: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        timer.flush()
    clocks.advance(40)                       # waiting for the retry is not work
    monkeypatch.setattr(repo, "record_session", real)
    timer.pause()
    assert timer.state == "paused" and timer.last_reason == "recording_error"
    assert sum(s["seconds"] for s in repo.list_sessions()) == 5
    timer.resume()
    assert timer.last_reason is None
    timer.flush()
    timer.stop()
    timer.flush()                            # idle: nothing to do
    assert sum(s["seconds"] for s in repo.list_sessions()) == 5


def test_pause_reason_is_reported_for_sleep_and_gaps(setup):
    repo, clocks, timer = setup
    challenge = repo.list_challenges()[0]["id"]
    timer.start(challenge)
    run(timer, clocks, 6)
    assert timer.suspend()["reason"] == "system_suspend" and timer.last_reason == "system_suspend"
    timer.resume()
    clocks.advance(120)
    assert timer.tick()["reason"] == "sampling_gap" and timer.last_reason == "sampling_gap"
    timer.resume()
    run(timer, clocks, 2)
    timer.pause()
    assert timer.last_reason is None
    assert sum(s["seconds"] for s in repo.list_sessions()) == 8
