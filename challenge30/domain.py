"""Deterministic local workdays with explicit, persistent day closures."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
import json
import math
from typing import TYPE_CHECKING

from .database import as_date, as_datetime

if TYPE_CHECKING:
    from .database import Repository


class WorkdayService:
    def __init__(self, repo: Repository):
        self.repo = repo

    @property
    def cutoff(self) -> time:
        value = self.repo.get_setting("cutoff", "04:00")
        hour, minute = map(int, value.split(":"))
        return time(hour, minute)

    def _natural_day(self, now: datetime) -> date:
        return now.date() - timedelta(days=1 if now.time() < self.cutoff else 0)

    def natural_day(self, now: datetime) -> date:
        """The calendar workday by cutoff alone, ignoring early day closures."""
        return self._natural_day(as_datetime(now))

    def logical_day(self, now: datetime) -> date:
        """A historical reopen cannot rewind the day advanced by Günü Bitir."""
        now = as_datetime(now)
        with self.repo.lock:
            natural = self._natural_day(now)
            cursor = self.repo.get_setting("logical_day_cursor")
            day = max(natural, as_date(cursor)) if cursor else natural
            closed = self.repo.closed_days()
            while day in closed:
                day += timedelta(days=1)
            return day

    def close_day(self, now: datetime, *, expected_day: date | str | None = None) -> date:
        """Close the confirmed day after the caller has flushed and paused its timer.

        A confirmation may span a cutoff or another day closure. Its expected
        date is checked under the same transaction as the closure itself.
        """
        now = as_datetime(now)
        with self.repo.transaction():
            day = self.logical_day(now)
            if expected_day is not None and day != as_date(expected_day):
                raise ValueError("Çalışma günü onay sırasında değişti. Güncel günü kontrol edip yeniden onaylayın.")
            summary = []
            for challenge in self.repo.list_challenges(include_archived=True):
                goal = self.repo.day_goal(challenge["id"], day)
                if goal:
                    summary.append({**goal, "actual": self.repo.progress(challenge["id"], day)})
            self.repo.conn.execute(
                "INSERT INTO closures(work_date,closed_at,reopened_at,summary) VALUES(?,?,NULL,?) "
                "ON CONFLICT(work_date) DO UPDATE SET closed_at=excluded.closed_at,reopened_at=NULL,summary=excluded.summary",
                (day.isoformat(), now.isoformat(), json.dumps(summary, ensure_ascii=False)))
            self.repo.conn.execute("INSERT INTO closure_events(work_date,closed_at) VALUES(?,?)", (day.isoformat(), now.isoformat()))
            self.repo.set_setting("logical_day_cursor", (day + timedelta(days=1)).isoformat())
            return day

    def undo_close(self, now: datetime) -> date:
        """Take back an early Günü Bitir while its calendar day is still running.

        Only the most recent closure can be undone, and only before any work
        has been written to the following day; otherwise that work would have
        to change days. The day becomes the open current workday again.
        """
        now = as_datetime(now)
        with self.repo.transaction():
            day = self.natural_day(now)
            if self.logical_day(now) != day + timedelta(days=1) or day not in self.repo.closed_days():
                raise ValueError("Geri açılacak, erken bitirilmiş bir gün yok.")
            following = (day + timedelta(days=1)).isoformat()
            if (self.repo.conn.execute("SELECT 1 FROM session_allocations WHERE work_date>=? AND amount>0 LIMIT 1",
                                       (following,)).fetchone()
                    or self.repo.conn.execute("SELECT 1 FROM manual_entries WHERE work_date>=? LIMIT 1",
                                              (following,)).fetchone()):
                raise ValueError("Yeni güne çalışma kaydedildiği için gün geri açılamaz. "
                                 "Eski günü düzeltmek için Hedefler sayfasından o günü açabilirsin.")
            self.repo.conn.execute("DELETE FROM closure_events WHERE work_date=?", (day.isoformat(),))
            self.repo.conn.execute("UPDATE closures SET reopened_at=? WHERE work_date=?",
                                   (now.isoformat(), day.isoformat()))
            self.repo.set_setting("logical_day_cursor", day.isoformat())
            return day

    def _temporal_day(self, instant: datetime, events: list[tuple[datetime, date]]) -> date:
        day = self._natural_day(instant)
        for occurred_at, closed_day in events:
            if occurred_at <= instant:
                day = max(day, closed_day + timedelta(days=1))
        return day

    def interval_segments(self, start: datetime, end: datetime, *,
                          minimum_day: date | str | None = None) -> list[tuple[datetime, datetime, date]]:
        """Return chronological workday segments bounded by cutoffs and closures.

        Live recordings supply the logical day captured at their start as a floor
        so a backwards wall clock cannot place new work on an already closed day.
        Historical recordings omit it to retain their original temporal dates.
        """
        start, end = as_datetime(start), as_datetime(end)
        if end < start:
            raise ValueError("Geçersiz oturum aralığı.")
        floor = as_date(minimum_day) if minimum_day is not None else None
        with self.repo.lock:
            events = [(as_datetime(row["closed_at"]), as_date(row["work_date"])) for row in self.repo.conn.execute(
                "SELECT closed_at,work_date FROM closure_events WHERE closed_at<=? ORDER BY closed_at,id", (end.isoformat(),))]
            boundaries = {start, end}
            current_date = start.date()
            while current_date <= end.date():
                boundary = datetime.combine(current_date, self.cutoff)
                if start < boundary < end:
                    boundaries.add(boundary)
                current_date += timedelta(days=1)
            boundaries.update(at for at, _ in events if start < at < end)
            ordered = sorted(boundaries)
            pairs = zip(ordered, ordered[1:]) if start != end else [(start, end)]
            return [(left, right, max(self._temporal_day(left, events), floor) if floor is not None
                     else self._temporal_day(left, events)) for left, right in pairs]

    def split_interval(self, start: datetime, end: datetime, seconds: float, *,
                       minimum_day: date | str | None = None) -> list[tuple[date, float]]:
        """Allocate exact measured seconds without rewriting historical workdays.

        A closure at 02:00 advances allocations at exactly 02:00. Its earlier
        portion stays on the closed day even when saved later. Live timers pass
        their captured logical day to protect new recordings after clock rollback.
        """
        start, end = as_datetime(start), as_datetime(end)
        seconds = float(seconds)
        if not math.isfinite(seconds) or seconds < 0 or end < start:
            raise ValueError("Geçersiz oturum aralığı veya süresi.")
        segments = self.interval_segments(start, end, minimum_day=minimum_day)
        if start == end:
            return [(segments[0][2], seconds)]
        amount_by_day: defaultdict[date, float] = defaultdict(float)
        wall_seconds = (end-start).total_seconds()
        allocated = 0.0
        for index, (left, right, day) in enumerate(segments):
            # Derive each portion from bounded cumulative endpoints. Adding
            # thousands of individually rounded portions can exceed the total
            # before the final tiny segment and create a negative allocation.
            # Divide first so finite large measurements cannot overflow while
            # multiplying by a segment's wall-clock duration.
            cumulative = (seconds if index == len(segments)-1 else
                          seconds * ((right-start).total_seconds() / wall_seconds))
            cumulative = min(seconds, max(allocated, cumulative))
            amount = cumulative - allocated
            amount_by_day[day] += amount
            allocated = cumulative
        return sorted(amount_by_day.items())
