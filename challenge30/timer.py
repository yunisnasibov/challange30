"""Monotonic focus timer with conservative, transactional recovery.

The wall clock decides which workday receives work; the monotonic clock decides
how much work happened. A timer sample is trusted only while these clocks agree
and samples arrive regularly. Immutable checkpoint segments make retries
idempotent and bound work lost to an abrupt process termination to five seconds.
"""

from __future__ import annotations

from datetime import date, datetime
import math
import threading
import time
from typing import Any, Callable
import uuid


class TimerEngine:
    """Maintain one running challenge without inferring work during downtime.

    Call :meth:`tick` at least once per second. The normal checkpoint interval is
    five seconds. A delay longer than ``max_sample_gap_seconds`` cannot safely be
    distinguished from sleep, so its whole unsampled interval is discarded and
    the timer pauses. Native power notifications should call :meth:`suspend`.
    """

    def __init__(
        self,
        repo: Any,
        wall_clock: Callable[[], datetime] | None = None,
        monotonic_clock: Callable[[], float] | None = None,
        *,
        checkpoint_seconds: float = 5.0,
        max_sample_gap_seconds: float = 15.0,
        drift_tolerance_seconds: float = 2.0,
    ) -> None:
        if (not math.isfinite(checkpoint_seconds) or not math.isfinite(max_sample_gap_seconds)
                or checkpoint_seconds <= 0 or max_sample_gap_seconds <= 0):
            raise ValueError("Zamanlayıcı kayıt ve örnekleme aralıkları pozitif olmalı.")
        if not math.isfinite(drift_tolerance_seconds) or drift_tolerance_seconds < 0:
            raise ValueError("Saat sapması toleransı negatif olamaz.")
        self.repo = repo
        self._wall_clock = wall_clock or datetime.now
        self._monotonic_clock = monotonic_clock or time.perf_counter
        self.checkpoint_seconds = float(checkpoint_seconds)
        self.max_sample_gap_seconds = float(max_sample_gap_seconds)
        self.drift_tolerance_seconds = float(drift_tolerance_seconds)
        self._lock = threading.RLock()
        self._recovery_checked = False
        self._reset()

    def _reset(self) -> None:
        self._state = "idle"
        self._challenge_id: int | None = None
        self._note = ""
        self._elapsed = 0.0
        self._committed_elapsed = 0.0
        self._session_key = ""
        self._segment_index = 0
        self._buffer_seconds = 0.0
        self._buffer_start: datetime | None = None
        self._buffer_end: datetime | None = None
        self._last_wall: datetime | None = None
        self._last_mono: float | None = None
        self._saved_at: datetime | None = None
        self._last_reason: str | None = None
        self._pending_interrupt: tuple[str, float] | None = None
        self._minimum_day: date | None = None
        self._session_day: date | None = None

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    @property
    def challenge_id(self) -> int | None:
        with self._lock:
            return self._challenge_id

    @property
    def elapsed(self) -> float:
        """Trusted elapsed seconds in this selection, including checkpoints."""
        with self._lock:
            return self._elapsed

    @property
    def session_day(self) -> date | None:
        """Workday on which the current session (and its ``elapsed``) began."""
        with self._lock:
            return self._session_day

    @property
    def note(self) -> str:
        with self._lock:
            return self._note

    @property
    def unsaved_seconds(self) -> float:
        """Trusted seconds sampled since the last checkpoint (display only)."""
        with self._lock:
            return max(0.0, self._buffer_seconds)

    @property
    def last_reason(self) -> str | None:
        """Why the timer last paused itself, or ``None`` after a manual action."""
        with self._lock:
            return self._last_reason

    def _clocks(self) -> tuple[datetime, float]:
        wall = self._wall_clock()
        mono = float(self._monotonic_clock())
        if not isinstance(wall, datetime) or not math.isfinite(mono):
            raise ValueError("Zamanlayıcı geçerli saat bilgisi alamadı.")
        if wall.tzinfo is not None:
            raise ValueError("Zamanlayıcı yerel, saat dilimsiz tarih kullanmalı.")
        return wall, mono

    def _time_goal(self, challenge_id: int, day: date) -> bool:
        challenge = self.repo.get_challenge(challenge_id)
        goal = self.repo.day_goal(challenge_id, day)
        return (goal["unit"] if goal else challenge.get("unit") if challenge else None) == "seconds"

    def _validate_challenge(self, challenge_id: int) -> None:
        from .domain import WorkdayService

        challenge = self.repo.get_challenge(challenge_id)
        if challenge is None:
            raise ValueError("Seçilen görev bulunamadı.")
        if challenge.get("archived"):
            raise ValueError("Arşivlenmiş görev için zamanlayıcı başlatılamaz.")
        wall, _ = self._clocks()
        if not self._time_goal(challenge_id, WorkdayService(self.repo).logical_day(wall)):
            raise ValueError("Zamanlayıcı yalnızca süre hedefli görevlerde kullanılabilir.")

    def _snapshot(self, state: str, next_index: int) -> dict[str, Any]:
        saved_at = self._buffer_end or self._last_wall or self._saved_at
        return {
            "version": 1,
            "state": state,
            "challenge_id": self._challenge_id,
            "note": self._note,
            "elapsed": self._elapsed,
            "session_key": self._session_key,
            "next_segment": next_index,
            "saved_at": saved_at.isoformat() if saved_at else None,
            "last_reason": self._last_reason,
            "session_day": self._session_day.isoformat() if self._session_day else None,
            # Senkronda zamanlayıcı tek bilgisayara aittir.
            "device": getattr(self.repo, "device_id", None),
        }

    def _commit(self, state: str, *, clear: bool = False) -> None:
        """Save immutable work and the matching cursor in the same transaction.

        In-memory cursor advancement happens only after transaction success. An
        exception leaves the same segment identifier available for a safe retry.
        """
        has_work = self._buffer_seconds > 0.0
        next_index = self._segment_index + int(has_work)
        snapshot = None if clear else self._snapshot(state, next_index)
        try:
            with self.repo.transaction():
                if has_work:
                    assert self._challenge_id is not None
                    assert self._buffer_start is not None and self._buffer_end is not None
                    self.repo.record_session(
                        self._challenge_id,
                        self._buffer_start,
                        self._buffer_end,
                        self._buffer_seconds,
                        note=self._note,
                        session_id=f"{self._session_key}:{self._segment_index}",
                        minimum_day=self._minimum_day,
                        allow_closed_days=True,
                    )
                self.repo.save_timer_state(snapshot)
        except Exception:
            # Freeze at the last trusted sample. A retry must save this buffer
            # before taking another sample, including after a failed suspend or
            # clock-change pause whose ambiguous interval was already rejected.
            if self._state == "running" and self._pending_interrupt is None:
                self._pending_interrupt = ("recording_error", 0.0)
                self._last_reason = "recording_error"
            raise
        self._committed_elapsed = self._elapsed
        self._segment_index = next_index
        self._saved_at = self._buffer_end or self._last_wall or self._saved_at
        self._buffer_seconds = 0.0
        self._buffer_start = self._last_wall
        self._buffer_end = None
        self._pending_interrupt = None
        if self._last_wall is not None:
            from .domain import WorkdayService
            self._minimum_day = WorkdayService(self.repo).logical_day(self._last_wall)
        self._state = state
        if state != "running":
            self._last_wall = None
            self._last_mono = None
            self._buffer_start = None
        if clear:
            self._reset()

    def _interrupt(self, reason: str, discarded_seconds: float = 0.0) -> dict[str, Any]:
        if self._pending_interrupt is None:
            self._pending_interrupt = (reason, discarded_seconds)
        reason, discarded_seconds = self._pending_interrupt
        self._last_reason = reason
        self._commit("paused")
        return {
            "event": "paused",
            "reason": reason,
            "discarded_seconds": max(0.0, discarded_seconds),
            "elapsed": self._elapsed,
            "challenge_id": self._challenge_id,
        }

    def _sample(self, *, checkpoint: bool) -> dict[str, Any] | None:
        try:
            return self._sample_running(checkpoint=checkpoint)
        except Exception:
            # Failed eligibility reads or invalid clock samples also stop
            # measurement; a later successful read cannot validate this gap.
            if self._state == "running" and self._pending_interrupt is None:
                self._pending_interrupt = ("recording_error", 0.0)
                self._last_reason = "recording_error"
            raise

    def _sample_running(self, *, checkpoint: bool) -> dict[str, Any] | None:
        if self._state != "running":
            return None
        if self._pending_interrupt is not None:
            return self._interrupt(*self._pending_interrupt)
        assert self._last_wall is not None and self._last_mono is not None
        wall, mono = self._clocks()
        seconds = mono - self._last_mono
        wall_seconds = (wall - self._last_wall).total_seconds()
        if seconds < 0 or wall_seconds < 0:
            return self._interrupt("clock_change", seconds)
        if abs(wall_seconds - seconds) > self.drift_tolerance_seconds:
            return self._interrupt("clock_change", seconds)
        if seconds > self.max_sample_gap_seconds:
            return self._interrupt("sampling_gap", seconds)
        from .domain import WorkdayService

        assert self._challenge_id is not None
        workdays = WorkdayService(self.repo)
        boundary = None
        for left, _, day in workdays.interval_segments(
                self._last_wall, wall, minimum_day=self._minimum_day):
            if not self._time_goal(self._challenge_id, day):
                boundary = left
                break
        # A sample ending exactly at the cutoff contains only the preceding
        # workday, but eligibility for the next sample changes at that instant.
        if boundary is None and not self._time_goal(self._challenge_id, workdays.logical_day(wall)):
            boundary = wall
        if boundary is not None:
            trusted = (seconds * (boundary - self._last_wall).total_seconds() / wall_seconds
                       if wall_seconds > 0 else 0.0)
            trusted = min(seconds, max(0.0, trusted))
            if trusted > 0:
                if self._buffer_start is None:
                    self._buffer_start = self._last_wall
                self._buffer_seconds += trusted
                self._elapsed += trusted
                self._buffer_end = boundary
            # Keep the retry cursor at the accepted boundary if saving fails.
            self._last_wall = boundary
            self._last_mono += trusted
            return self._interrupt("unit_change", seconds - trusted)
        if seconds > 0:
            if self._buffer_start is None:
                self._buffer_start = self._last_wall
            self._buffer_seconds += seconds
            self._elapsed += seconds
            self._buffer_end = wall
        self._last_wall, self._last_mono = wall, mono
        if checkpoint and self._buffer_seconds >= self.checkpoint_seconds:
            self._commit("running")
            return {"event": "checkpoint", "elapsed": self._elapsed}
        return None

    def start(self, challenge_id: int, note: str = "") -> None:
        """Start, resume the same selection, or safely switch challenges."""
        with self._lock:
            self._validate_challenge(challenge_id)
            if not self._recovery_checked:
                self.recover()
            if self._challenge_id == challenge_id and self._state == "running":
                return
            if self._challenge_id == challenge_id and self._state == "paused":
                self.resume()
                return
            if self._state != "idle":
                self.stop()
            wall, mono = self._clocks()
            self._challenge_id = int(challenge_id)
            self._note = str(note or "")
            self._session_key = uuid.uuid4().hex
            self._last_wall, self._last_mono = wall, mono
            self._buffer_start = wall
            from .domain import WorkdayService
            self._minimum_day = WorkdayService(self.repo).logical_day(wall)
            self._session_day = self._minimum_day
            self._saved_at = wall
            try:
                self._commit("running")
            except Exception:
                self._reset()
                raise

    def restart_session(self) -> None:
        """Begin a fresh session for the same challenge when a new workday starts.

        Everything measured so far is saved first, so no work is lost; only the
        session counter returns to zero. A paused session simply ends. Without
        this the clock would keep showing yesterday's elapsed time next to the
        new day's untouched progress.
        """
        with self._lock:
            if self._state == "idle":
                return
            if self._state == "paused":
                self.stop()
                return
            self._sample(checkpoint=False)
            if self._state != "running":
                return
            self._commit("running")
            from .domain import WorkdayService
            previous = (self._elapsed, self._committed_elapsed, self._session_key,
                        self._segment_index, self._session_day)
            self._elapsed = self._committed_elapsed = 0.0
            self._session_key = uuid.uuid4().hex
            self._segment_index = 0
            if self._last_wall is not None:
                self._session_day = WorkdayService(self.repo).logical_day(self._last_wall)
            try:
                self._commit("running")
            except Exception:
                # Nothing was written: keep counting in the previous session.
                (self._elapsed, self._committed_elapsed, self._session_key,
                 self._segment_index, self._session_day) = previous
                raise

    def tick(self) -> dict[str, Any] | None:
        with self._lock:
            return self._sample(checkpoint=True)

    def pause(self) -> None:
        with self._lock:
            if self._state != "running":
                return
            self._sample(checkpoint=False)
            if self._state == "running":
                self._commit("paused")

    def flush(self) -> None:
        """Save everything measured so far and keep running.

        Exports, backups and preference changes need committed data, not a
        stopped timer. A failure behaves like a failed checkpoint: the trusted
        buffer is frozen and the next call retries the same segment.
        """
        with self._lock:
            if self._state != "running":
                return
            self._sample(checkpoint=False)
            if self._state == "running":
                self._commit("running")

    def resume(self) -> None:
        with self._lock:
            if self._state != "paused" or self._challenge_id is None:
                return
            self._validate_challenge(self._challenge_id)
            wall, mono = self._clocks()
            self._last_wall, self._last_mono = wall, mono
            self._buffer_start = wall
            from .domain import WorkdayService
            self._minimum_day = WorkdayService(self.repo).logical_day(wall)
            self._last_reason = None
            try:
                self._commit("running")
            except Exception:
                self._last_wall = None
                self._last_mono = None
                self._buffer_start = None
                raise

    def stop(self) -> None:
        with self._lock:
            if self._state == "idle":
                return
            if self._state == "running":
                self._sample(checkpoint=False)
            self._commit("idle", clear=True)

    def suspend(self) -> dict[str, Any] | None:
        """Pause on native power events without counting an unsampled gap."""
        with self._lock:
            if self._state != "running":
                return None
            return self._interrupt("system_suspend")

    def owns(self, saved: Any) -> bool:
        """Kayıtlı zamanlayıcı bu bilgisayara mı ait (cihaz yazılmamışsa evet)."""
        mine = getattr(self.repo, "device_id", None)
        owner = saved.get("device") if isinstance(saved, dict) else None
        return not (mine and owner and owner != mine)

    def after_sync(self) -> None:
        """Veri karşı bilgisayardan alındı: bize ait olmayan duraklatılmış oturum bırakılır."""
        with self._lock:
            if self._state == "running":
                return
            saved = self.repo.load_timer_state()
            if self._state == "paused" and (not saved or not self.owns(saved)
                                             or saved.get("session_key") != self._session_key):
                self._reset()

    def shutdown(self) -> None:
        """Flush actual elapsed work before a deliberate application exit."""
        self.pause()

    def recover(self) -> dict[str, Any] | None:
        """Restore saved samples as paused; never extrapolate a running timer."""
        with self._lock:
            if self._recovery_checked:
                return None
            saved = self.repo.load_timer_state()
            if not saved:
                self._recovery_checked = True
                return None
            if not self.owns(saved):
                # Başka bir bilgisayarın zamanlayıcısı (senkronla geldi): ona dokunulmaz.
                self._recovery_checked = True
                return None
            try:
                if (not isinstance(saved, dict) or type(saved.get("version")) is not int
                        or saved["version"] != 1):
                    raise ValueError("Zamanlayıcı kayıt biçimi desteklenmiyor.")
                previous_state = saved["state"]
                if previous_state not in {"running", "paused"}:
                    raise ValueError("Zamanlayıcı durum kaydı geçersiz.")
                challenge_id = saved["challenge_id"]
                if type(challenge_id) is not int or challenge_id <= 0:
                    raise ValueError("Kurtarılan zamanlayıcının görev kimliği geçersiz.")
                challenge = self.repo.get_challenge(challenge_id)
                if challenge is None:
                    raise ValueError("Kurtarılan zamanlayıcının görevi bulunamadı.")
                if isinstance(saved["elapsed"], bool) or not isinstance(saved["elapsed"], (int, float)):
                    raise ValueError("Kurtarılan çalışma süresi geçersiz.")
                elapsed = float(saved["elapsed"])
                if not math.isfinite(elapsed) or elapsed < 0:
                    raise ValueError("Kurtarılan çalışma süresi geçersiz.")
                session_key = saved["session_key"]
                next_segment = saved["next_segment"]
                if (not isinstance(session_key, str) or not session_key
                        or type(next_segment) is not int or next_segment < 0):
                    raise ValueError("Zamanlayıcı kayıt kimliği geçersiz.")
                saved_at = datetime.fromisoformat(saved["saved_at"]) if saved.get("saved_at") else None
                if saved_at and saved_at.tzinfo is not None:
                    raise ValueError("Zamanlayıcı tarih kaydı geçersiz.")
                session_day = None
                if isinstance(saved.get("session_day"), str):
                    session_day = date.fromisoformat(saved["session_day"])
                else:
                    # Older checkpoints did not store it: use the day of the session's
                    # first saved work, or failing that the day of its last sample.
                    lookup = getattr(self.repo, "session_first_day", None)
                    session_day = lookup(session_key) if lookup else None
                    if session_day is None and saved_at is not None:
                        from .domain import WorkdayService
                        session_day = WorkdayService(self.repo).interval_segments(saved_at, saved_at)[0][2]
            except (KeyError, TypeError, ValueError, OverflowError) as error:
                self._recovery_checked = True
                return {"reason": "invalid_state", "error": str(error)}
            self._challenge_id = challenge_id
            self._elapsed = self._committed_elapsed = elapsed
            self._note = str(saved.get("note", ""))
            self._session_key = session_key
            self._segment_index = next_segment
            self._saved_at = saved_at
            self._session_day = session_day
            self._last_reason = "interrupted" if previous_state == "running" else saved.get("last_reason")
            self._commit("paused")
            self._recovery_checked = True
            return {
                "challenge_id": challenge_id,
                "elapsed": elapsed,
                "previous_state": previous_state,
                "was_running": previous_state == "running",
                "saved_at": saved_at.isoformat() if saved_at else None,
                "reason": "interrupted" if previous_state == "running" else "paused",
            }
