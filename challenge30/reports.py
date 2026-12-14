"""Persisted reporting and deterministic, rest-aware completion calculations."""
from __future__ import annotations

from datetime import date, datetime, timedelta
import math
from typing import Callable, Any


COMPLETION_REL_TOL = 1e-12
CLIMB_STEPS = 30
# Bu kadar günden kısa sürüp yeniden başlatılan ilk dönem "yanlış başlangıç" sayılır.
FALSE_START_DAYS = 3


def completion_percent(actual: float, target: float) -> float:
    """Cap a goal's progress, treating only arithmetic noise as exact equality.

    A relative tolerance avoids an absolute allowance swallowing very small
    targets. It is about nine orders smaller than a missing second in an hour.
    Recorded amounts remain unchanged; only completion classification is snapped.
    """
    if target <= 0:
        raise ValueError("Tamamlama hesabı için hedef sıfırdan büyük olmalı.")
    if actual >= target or math.isclose(actual, target, rel_tol=COMPLETION_REL_TOL, abs_tol=0.0):
        return 100.0
    return min(max(actual / target, 0.0), 1.0) * 100.0


def is_complete(completion: float | None) -> bool:
    """Classify percentages already normalized by ``completion_percent``.

    Apply arithmetic tolerance only to a goal's actual/target comparison. A
    second tolerance here could accept an incomplete goal or an average diluted
    by other completed goals.
    """
    return completion is not None and completion >= 100.0


def _average_completion(completions: list[float]) -> float | None:
    """Keep averages below 100 when any contributing goal is incomplete."""
    if not completions:
        return None
    if all(is_complete(value) for value in completions):
        return 100.0
    # Even an accurate sum can round to exactly 100 when a small shortfall is
    # averaged with many completed goals. Preserve its incomplete classification.
    return min(math.fsum(completions) / len(completions), math.nextafter(100.0, 0.0))


def _date(value: date | str) -> date:
    return date.fromisoformat(value) if isinstance(value, str) else value


def _days(start: date, end: date):
    while start <= end:
        yield start
        start += timedelta(days=1)


class _Calculation:
    """One detached database snapshot and its calculation-local caches."""

    def __init__(self, today, challenges, goal_rows, entry_rows, session_rows, closed, full=False):
        self.today = today
        # ``full``: every period was loaded from its first day, so surplus work
        # can be carried to the days it makes up for.
        self.full = full
        self._credits = None
        self.balances = {}
        self.carried = {}
        self.challenges = challenges
        self.goals = {(g["challenge_id"], _date(g["work_date"])): dict(g) for g in goal_rows}
        self.manual = {(r["challenge_id"], _date(r["work_date"]), r["unit"]): float(r["amount"])
                       for r in entry_rows}
        self.manual_units = {}
        for (cid, work_date, unit), amount in self.manual.items():
            self.manual_units.setdefault((cid, work_date), {})[unit] = amount
        self.sessions = {(r["challenge_id"], _date(r["work_date"])): float(r["amount"])
                         for r in session_rows}
        self.closed = closed
        self.cache = {}

    def own(self, cid, value: date, unit: str) -> float:
        """Work recorded on the day itself, in the goal's unit."""
        automatic = self.sessions.get((cid, value), 0.0)
        return self.manual.get((cid, value, unit), 0.0) + (automatic if unit == "seconds" else 0.0)

    def credits(self) -> dict[tuple[int, date], float]:
        """Telafi: fazla çalışma, aynı hedefin eksik kalan günlerine sayılır.

        Bir günün çalışması önce kendi hedefini doldurur. Artan kısım dönemin en
        eski eksik gününden başlayarak boşlukları kapatır; boşluk kalmadıysa
        birikim olarak durur ve sonraki eksik günü, o gün bitince kapatır. Bugün
        (henüz bitmemiş gün) birikimden pay almaz: hâlâ çalışılabilir.

        Yeni 30 günlük dönem temiz başlar: eski dönemin kapanmamış açığı yeni
        döneme taşınmaz, ama birikim taşınır (emek boşa gitmez). Dinlenme
        günündeki çalışmanın tamamı fazladır. "İşaretle" hedeflerinde fazla
        olmaz. Kayıtlı süreler değişmez; yalnız günlerin sayımı değişir.
        """
        if self._credits is not None:
            return self._credits
        credits: dict[tuple[int, date], float] = {}
        self.balances = {}
        self.carried = {}
        if self.full:
            groups: dict[tuple, dict] = {}
            for (cid, work_date), goal in self.goals.items():
                if goal["active"] and work_date <= self.today and goal["unit"] != "check":
                    groups.setdefault((cid, goal["unit"]), {}).setdefault(goal["period_id"], []).append((work_date, goal))
            for (cid, unit), periods in groups.items():
                bank = 0.0
                for period_id, rows in sorted(periods.items(), key=lambda item: min(row[0] for row in item[1])):
                    self.carried[(cid, period_id, unit)] = bank
                    gaps: list[list] = []                   # [day, missing amount], oldest first
                    for work_date, goal in sorted(rows, key=lambda row: row[0]):
                        target = 0.0 if goal["rest"] else float(goal["target"])
                        actual = self.own(cid, work_date, unit)
                        met = target <= 0 or is_complete(completion_percent(actual, target))
                        exact = target > 0 and math.isclose(actual, target, rel_tol=COMPLETION_REL_TOL, abs_tol=0.0)
                        surplus = 0.0 if exact else max(0.0, actual - target)
                        if surplus > 0:
                            for gap in gaps:
                                if surplus <= 0:
                                    break
                                used = min(gap[1], surplus)
                                gap[1] -= used
                                surplus -= used
                                credits[(cid, gap[0])] = credits.get((cid, gap[0]), 0.0) + used
                            gaps = [gap for gap in gaps if gap[1] > 1e-9]
                            bank += surplus
                        elif not met and (work_date < self.today or work_date in self.closed):
                            missing = target - actual
                            used = min(bank, missing)
                            if used > 0:
                                bank -= used
                                missing -= used
                                credits[(cid, work_date)] = credits.get((cid, work_date), 0.0) + used
                            if missing > 1e-9:
                                gaps.append([work_date, missing])
                    self.balances[(cid, period_id, unit)] = bank - math.fsum(gap[1] for gap in gaps)
        self._credits = credits
        return credits

    def day(self, value: date) -> dict[str, Any]:
        if value in self.cache:
            return self.cache[value]
        credits = self.credits()
        credited_complete = credit_any = False
        credited_all = True
        future = value > self.today
        details = []
        total_seconds = extra_seconds = 0.0
        eligible_completions = []
        completed = 0
        for challenge in self.challenges:
            cid = challenge["id"]
            snapshot = self.goals.get((cid, value))
            goal = snapshot if snapshot and snapshot["active"] else None
            # Even an archived date keeps its original unit for stored manual work.
            unit = snapshot["unit"] if snapshot else challenge["unit"]
            automatic = self.sessions.get((cid, value), 0.0)
            actual = self.manual.get((cid, value, unit), 0.0) + (automatic if unit == "seconds" else 0.0)
            actual_seconds = automatic + self.manual.get((cid, value, "seconds"), 0.0)
            actual_by_unit = dict(self.manual_units.get((cid, value), {}))
            if automatic > 0:actual_by_unit["seconds"] = actual_by_unit.get("seconds", 0.0) + automatic
            actual_by_unit.setdefault(unit, 0.0)
            total_seconds += actual_seconds
            if goal is None:
                if actual_seconds or actual or any(actual_by_unit.values()):
                    details.append({"challenge_id": cid, "name": challenge["name"],
                                    "unit": unit, "target": 0.0,
                                    "actual": actual, "actual_seconds": actual_seconds, "actual_by_unit": actual_by_unit,
                                    "completion": None, "rest": False, "extra": 0.0,
                                    "credit": 0.0, "credited": None, "filled": False,
                                    "extra_seconds": 0.0, "eligible": False,
                                    "inactive": True, "future": future})
                continue
            target = float(goal["target"])
            rest = bool(goal["rest"])
            eligible = not future and not rest and target > 0
            ratio = completion_percent(actual, target) if eligible else None
            extra = (0.0 if math.isclose(actual, target, rel_tol=COMPLETION_REL_TOL, abs_tol=0.0)
                     else max(0.0, actual - target))
            extra_duration = extra if unit == "seconds" else 0.0
            extra_seconds += extra_duration
            credit = credits.get((cid, value), 0.0) if eligible else 0.0
            credited = completion_percent(actual + credit, target) if eligible else None
            if eligible:
                eligible_completions.append(ratio)
                if is_complete(ratio):
                    completed += 1
                credit_any = credit_any or credit > 0
                credited_all = credited_all and is_complete(credited)
            details.append({"challenge_id": cid, "name": challenge["name"],
                            "unit": unit, "target": target, "actual": actual,
                            "actual_seconds": actual_seconds, "actual_by_unit": actual_by_unit, "completion": ratio,
                            "rest": rest, "extra": extra, "extra_seconds": extra_duration,
                            # Telafi: sonraki (ya da önceki) fazla çalışmadan bu güne sayılan miktar.
                            "credit": credit, "credited": credited,
                            "filled": eligible and not is_complete(ratio) and is_complete(credited),
                            "eligible": eligible, "inactive": False, "future": future})
        complete = bool(eligible_completions) and completed == len(eligible_completions)
        credited_complete = bool(eligible_completions) and credited_all
        result = {"completion": _average_completion(eligible_completions),
                  "actual_seconds": total_seconds, "extra_seconds": extra_seconds,
                  "eligible": len(eligible_completions), "completed": completed,
                  "complete": complete,
                  # ``complete`` o gün yapılan işi anlatır (seri bunu sayar);
                  # ``credited_complete`` telafiyle dolan günü de tam sayar (dağ bunu sayar).
                  "credited_complete": credited_complete,
                  "backfilled": credited_complete and not complete, "credit_any": credit_any,
                  "details": details, "future": future}
        self.cache[value] = result
        return result

    def streaks(self, end: date):
        """Compute all individual and overall streaks together, once per report."""
        end = min(end, self.today)
        results = {c["id"]: {"current": 0, "longest": 0} for c in self.challenges}
        results[None] = {"current": 0, "longest": 0}
        # Missing calendar dates have no eligible goal and cannot break a streak.
        dates = sorted({work_date for (_, work_date), g in self.goals.items()
                        if work_date <= end and g["active"] and not g["rest"] and g["target"] > 0})
        for work_date in dates:
            day = self.day(work_date)
            completions = [(None, day["complete"] if day["eligible"] else None)] + [
                (d["challenge_id"], is_complete(d["completion"]))
                for d in day["details"] if d["eligible"]]
            for cid, complete in completions:
                if complete is None:
                    continue
                if work_date == self.today and work_date not in self.closed and not complete:
                    continue
                result = results[cid]
                if complete:
                    result["current"] += 1
                    result["longest"] = max(result["longest"], result["current"])
                else:
                    result["current"] = 0
        return results


class StatsService:
    """Compute reports from committed data; every eligible challenge has one vote.

    Overall streak: consecutive eligible workdays on which every eligible goal
    was met. Rest days and dates without active goals are skipped. An unfinished
    current workday is not a failure until it is closed or the next workday starts.
    """

    def __init__(self, repo, now: Callable[[], datetime] | None = None):
        self.repo = repo
        self.now = now or datetime.now

    def _today(self) -> date:
        from .domain import WorkdayService
        return WorkdayService(self.repo).logical_day(self.now())

    def _first_day(self, challenge_id: int | None = None) -> date | None:
        starts = []
        challenges = (self.repo.list_challenges(include_archived=True)
                      if challenge_id is None else [self.repo.get_challenge(challenge_id)])
        for challenge in challenges:
            if challenge:
                starts.extend(_date(p["start_date"]) for p in self.repo.periods(challenge["id"]))
        return min(starts) if starts else None

    def first_day(self) -> date | None:
        """İlk kayıt günü: en erken dönem başlangıcı ya da en erken çalışma kaydı.

        Bu günden önce uygulama kullanılmıyordu; ortalamalar ve hazır rapor
        aralıkları o boş günleri saymaz.
        """
        with self.repo.lock:
            row = self.repo.conn.execute(
                "SELECT MIN(day) FROM (SELECT MIN(start_date) AS day FROM periods "
                "UNION ALL SELECT MIN(work_date) FROM session_allocations "
                "UNION ALL SELECT MIN(work_date) FROM manual_entries)").fetchone()
        return _date(row[0]) if row and row[0] else None

    def _calculation(self, start: date, end: date, *, history: bool = False) -> _Calculation:
        # Only bulk reads hold the repository lock. Calendar traversal, chart data
        # and streak processing run on detached rows without delaying the timer.
        # A fresh snapshot is made for every public call; historical corrections
        # therefore cannot leave stale results in a long-lived StatsService.
        with self.repo.lock:
            today = self._today()
            challenges = self.repo.list_challenges(include_archived=True)
            closed = self.repo.closed_days()
            if history:
                first = self.repo.conn.execute("SELECT MIN(start_date) FROM periods").fetchone()[0]
                if first:
                    start = min(start, _date(first))
            bounds = (start.isoformat(), end.isoformat())
            goals = self.repo.conn.execute(
                "SELECT g.*, NOT EXISTS (SELECT 1 FROM challenge_archives a "
                "WHERE a.challenge_id=g.challenge_id AND a.start_date<=g.work_date "
                "AND (a.end_date IS NULL OR a.end_date>=g.work_date)) AS active "
                "FROM daily_goals g WHERE g.work_date BETWEEN ? AND ?", bounds).fetchall()
            entries = self.repo.conn.execute(
                "SELECT challenge_id,work_date,unit,SUM(amount) AS amount FROM manual_entries "
                "WHERE work_date BETWEEN ? AND ? GROUP BY challenge_id,work_date,unit", bounds).fetchall()
            sessions = self.repo.conn.execute(
                "SELECT s.challenge_id,a.work_date,SUM(a.amount) AS amount "
                "FROM session_allocations a JOIN sessions s ON s.id=a.session_id "
                "WHERE a.work_date BETWEEN ? AND ? GROUP BY s.challenge_id,a.work_date", bounds).fetchall()
        return _Calculation(today, challenges, goals, entries, sessions, closed, full=history)

    def day(self, value: date | str) -> dict[str, Any]:
        value = _date(value)
        return self._calculation(value, value).day(value)

    def streak(self, challenge_id: int | None = None,
               as_of: date | str | None = None) -> dict[str, int]:
        return self.streaks(as_of).get(challenge_id, {"current": 0, "longest": 0})

    def streaks(self, as_of: date | str | None = None) -> dict[int | None, dict[str, int]]:
        """Return all challenge streaks and overall (None) from one snapshot.

        Dashboard callers reuse this mapping across cards instead of loading and
        calculating the same history once for every challenge.
        """
        end = _date(as_of) if as_of is not None else self._today()
        calculation = self._calculation(end, end, history=True)
        return calculation.streaks(end)

    def climb(self, as_of: date | str | None = None) -> dict[str, Any]:
        """The mountain: how far consistent working days have carried the user.

        The climb starts on the earliest start date among the current periods
        of active challenges and covers its first thirty calendar days. Only the
        working days of the plan are steps, so the summit is the number of
        working days in those thirty days (22 for a Monday-Friday plan):

        * every eligible goal met on the day       -> one step up ("up")
        * met later by surplus work (telafi)       -> one step up ("filled")
        * some of the goals met                    -> that share of a step ("partial"):
                                                      with four goals each finished goal is a quarter step
        * a planned rest day                       -> no step, stays in place ("rest")
        * some work, no goal finished              -> stays in place ("stay")
        * no work at all                           -> one step back ("down")

        A past rest day that only became a working day because the plan was
        changed later is not a fall: with no work it stays in place ("stay").

        Positions can be fractional (4.25 steps); they are rounded to 1/1000 to
        keep float noise out of comparisons. Surplus work fills the oldest
        unfinished days of the same goal (see ``_Calculation.credits``), so a day
        that cost a step can later become a step. Days without any goal are
        skipped. The still-open current workday counts the goals already met
        ("partial" or "up") and is otherwise reported as "open".
        """
        today = _date(as_of) if as_of is not None else self._today()
        with self.repo.lock:
            row = self.repo.conn.execute(
                "SELECT MIN(p.start_date) FROM periods p JOIN challenges c ON c.id=p.challenge_id "
                "WHERE c.archived=0 AND p.id=(SELECT q.id FROM periods q WHERE q.challenge_id=c.id "
                "ORDER BY q.start_date DESC,q.id DESC LIMIT 1)").fetchone()
        start = _date(row[0]) if row and row[0] else None
        empty = {"position": 0, "total": CLIMB_STEPS, "pace": 0, "start": start, "end": None,
                 "days": [], "last_outcome": None, "fell_yesterday": False, "fell_by": 0.0,
                 "days_left": CLIMB_STEPS, "reachable": CLIMB_STEPS, "out_of_reach": False,
                 "forecast": None, "filled_days": 0, "makeup_days": 0,
                 "finished": False, "summit": False, "today": today}
        if start is None or start > today:
            return empty
        end = start + timedelta(days=CLIMB_STEPS - 1)
        last = min(today, end)
        calculation = self._calculation(start, last, history=True)
        added = self.repo.plan_added_days()
        position = pace = 0
        days = []
        for day in _days(start, last):
            result = calculation.day(day)
            is_open = day == calculation.today and day not in calculation.closed
            before = position
            spared = False
            if not result["eligible"]:
                outcome = "rest"
            elif result["credited_complete"]:
                pace += 1
                position += 1
                outcome = "up" if result["complete"] else "filled"
            elif (met := sum(1 for d in result["details"] if d["eligible"] and is_complete(d["credited"]))):
                pace += 1
                position += met / result["eligible"]
                outcome = "partial"
            elif is_open:
                outcome = "open"
            else:
                pace += 1
                worked = result["credit_any"] or any(
                    d["actual_seconds"] > 0 or d["actual"] > 0 for d in result["details"])
                planned_later = all((d["challenge_id"], day) in added for d in result["details"] if d["eligible"])
                if worked or planned_later:
                    outcome = "stay"
                    spared = not worked
                else:
                    outcome = "down"
                    position -= 1
            position = round(max(0, min(position, pace)), 3)
            days.append({"date": day, "outcome": outcome, "delta": round(position - before, 3),
                         "position": position, "met": sum(1 for d in result["details"] if d["eligible"] and is_complete(d["credited"])),
                         "goals": result["eligible"], "planned_later": spared})
        # Zirve: 30 günün içindeki çalışma günleri. Geçmiş ve bugün hesaptan, gelecek plandan gelir.
        working = sum(1 for d in days if d["goals"])
        upcoming = self._working_days(today + timedelta(days=1), end) if today < end else 0
        total = max(1, working + upcoming)
        pace = min(total, pace)
        position = min(position, total)

        def day_open(entry):
            # Bugün henüz bitmedi: bir kısmı tamamlanmış olsa da kalan hedefler hâlâ yapılabilir.
            return entry["outcome"] == "open" or (entry["outcome"] == "partial" and entry["date"] == calculation.today
                                                  and entry["date"] not in calculation.closed)
        settled = [d for d in days if d["outcome"] not in ("rest", "open") and not (d["date"] == today and day_open(d))]
        last_outcome = settled[-1]["outcome"] if settled else None
        # Başlangıçtayken boş geçen gün bir düşüş değildir: inilecek adım yoktur.
        fell_yesterday = bool(settled) and settled[-1]["delta"] < 0 and \
            settled[-1]["date"] == today - timedelta(days=1)
        open_today = bool(days) and days[-1]["date"] == today and day_open(days[-1])
        # Kalan çalışma günleri (bugün henüz açıksa o da).
        days_left = upcoming + (1 if open_today else 0)
        # Bugün kısmen tamamlandıysa o pay hâlâ büyüyebilir: kalan günler içinde bir kez sayılır.
        today_gain = days[-1]["delta"] if open_today and days[-1]["outcome"] == "partial" else 0.0
        today_paced = 1 if open_today and days[-1]["outcome"] == "partial" else 0
        # Eksik günler sonradan doldurulabildiği için geçen her çalışma günü hâlâ bir adım olabilir.
        reachable = max(position, min(total, pace - today_paced + days_left))
        finished = today > end
        # Tahmin: şimdiye kadarki tempoyla dönem sonunda varılacak adım.
        forecast = None
        if pace >= 3 and not finished:
            forecast = max(int(position), min(total, int(round(position + position / pace * days_left))))
        return {"position": position, "total": total, "pace": pace, "start": start, "end": end,
                "days": days, "last_outcome": last_outcome, "fell_yesterday": fell_yesterday,
                # Son çalışma gününde ne kadar inildi (başlangıçta tabana çarpınca 1 adımdan az olabilir).
                "fell_by": -settled[-1]["delta"] if fell_yesterday else 0.0,
                "days_left": days_left, "reachable": reachable,
                "out_of_reach": not finished and reachable < total,
                "forecast": forecast, "filled_days": sum(d["outcome"] == "filled" for d in days),
                # Zirve için telafi edilmesi gereken eksik gün sayısı (kalan günler tek başına yetmiyorsa).
                "makeup_days": 0 if finished else max(0, math.ceil(total - (position - today_gain) - days_left - 1e-9)),
                "finished": finished, "summit": position >= total, "today": today}

    def _working_days(self, first: date, last: date) -> int:
        """Plana göre ``first``..``last`` arasında en az bir etkin hedefin çalıştığı gün sayısı."""
        if first > last:
            return 0
        with self.repo.lock:
            row = self.repo.conn.execute(
                "SELECT COUNT(DISTINCT g.work_date) FROM daily_goals g JOIN challenges c ON c.id=g.challenge_id "
                "WHERE c.archived=0 AND g.rest=0 AND g.target>0 AND g.work_date BETWEEN ? AND ?",
                (first.isoformat(), last.isoformat())).fetchone()
        return int(row[0] or 0)

    def credit_map(self) -> dict[tuple[int, date], float]:
        """Telafi: (hedef, gün) -> o güne başka günlerin fazlasından sayılan miktar."""
        today = self._today()
        return dict(self._calculation(today, today, history=True).credits())

    def accounts(self, as_of: date | str | None = None) -> dict[str, Any]:
        """Hedef hesabı: hafta, ay, 30 günlük dönem ve yıl için gereken ve yapılan.

        Gereken süre kartlardaki günlük hedeften gelir (dinlenme günleri sayılmaz).
        Her pencere için:

        * ``target``     pencerenin tamamında gereken
        * ``due``        bugüne kadar gereken (biten günler + bugün yapılan kadarı)
        * ``done``       yapılan
        * ``difference`` ``done - due``: eksi ise geride, artı ise önde
        * ``pace_needed`` kalan çalışma günlerinde günde gereken
        * ``forecast``   şimdiki ortalamayla pencere sonunda varılacak miktar

        Hafta, ay ve yıl takvime göredir (pazartesi, ayın 1'i, 1 Ocak) ve hedefin
        ilk gününden önceye gitmez. Hafta ve ay ayrıca son "temiz başlangıçtan"
        (``anchor``) önceye gitmez: bir dönem bitmeden yeniden başlatıldıysa,
        bırakılan dönemin günleri bu iki hesapta borç yazılmaz. 30 günü dolan
        bir dönemden sonra başlayan yeni dönem hesabı kesmez. Yıl ve biten aylar
        (``months``) tam kayıttır; biten 30 günlük dönemler ``periods``
        listesinde kalır. Dönem penceresi (``period``) dağı ve telafiyi izler:
        farkı, önceki dönemden taşınan birikimi de içerir ve karttaki
        "geride / birikim" etiketi budur. ``suggestion`` açığı dönemin kalan
        çalışma günlerine yayar: bugünkü hedefe eklenecek telafi.
        """
        today = _date(as_of) if as_of is not None else self._today()
        week_start = today - timedelta(days=today.weekday())
        week_end = week_start + timedelta(days=6)
        month_start = today.replace(day=1)
        month_end = (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        year_start, year_end = date(today.year, 1, 1), date(today.year, 12, 31)
        with self.repo.lock:
            active = self.repo.list_challenges()
            periods = {c["id"]: self.repo.periods(c["id"]) for c in active}
        far = max([year_end, week_end] + [_date(p["end_date"]) for rows in periods.values() for p in rows])
        calculation = self._calculation(year_start, far, history=True)
        calculation.credits()
        closed = calculation.closed

        # Her hedefin en son planı: son dönemin son günü, çalışma günleri ve günlük miktarı.
        latest_plan = {}
        for cid, rows in periods.items():
            if not rows:
                continue
            final = max(rows, key=lambda p: (_date(p["end_date"]), p["id"]))
            last = _date(final["end_date"])
            goal = calculation.goals.get((cid, last))
            if goal and goal["active"]:
                latest_plan[(cid, goal["unit"])] = {"last": last, "weekdays": set(final["weekdays"]),
                                                    "target": float(goal["target"])}

        def window(cid, unit, start, end, period_id=None):
            target = due = done = counted = 0.0
            elapsed = days_left = 0
            today_actual = today_target = 0.0
            today_pending = False
            plan_end = None
            day = start
            while day <= end:
                goal = calculation.goals.get((cid, day))
                if (goal and goal["active"] and goal["unit"] == unit
                        and (period_id is None or goal["period_id"] == period_id)):
                    plan_end = day
                    wanted = 0.0 if goal["rest"] else float(goal["target"])
                    target += wanted
                    if day <= today:
                        actual = calculation.own(cid, day, unit)
                        done += actual
                        if day < today or day in closed:
                            due += wanted
                            counted += actual
                            elapsed += wanted > 0
                        else:
                            today_actual, today_target = actual, wanted
                            if wanted > 0 and is_complete(completion_percent(actual, wanted)):
                                due += wanted
                                counted += actual
                                elapsed += 1
                            else:
                                due += min(actual, wanted)
                                today_pending = wanted > 0
                                days_left += wanted > 0
                    else:
                        days_left += wanted > 0
                day += timedelta(days=1)
            # Hafta, ay ve yıl dönemin bittiği günde kesilmez: son plan (günler ve miktar)
            # aralığın sonuna kadar aynen sürüyormuş gibi sayılır. Yalnız gelecek günler;
            # geçmişte planı olmayan günler borç yazılmaz.
            projected_from = None
            plan = latest_plan.get((cid, unit))
            if period_id is None and plan and end > max(today, plan["last"]):
                day = max(start, plan["last"] + timedelta(days=1), today + timedelta(days=1))
                projected_from = day
                while day <= end:
                    if day.weekday() in plan["weekdays"]:
                        target += plan["target"]
                        days_left += 1
                    day += timedelta(days=1)
                plan_end = end
            average = counted / elapsed if elapsed else None
            forecast = None
            if average is not None:
                ahead = days_left - (1 if today_pending else 0)
                forecast = counted + average * ahead + (max(today_actual, average) if today_pending else 0.0)
            remaining = max(0.0, target - done)
            difference = done - due
            # Planın bittiği gün: aralık (ör. ay) dönemden uzunsa sonrası için hedef yoktur.
            return {"start": start, "end": end, "plan_end": plan_end, "projected_from": projected_from,
                    "target": target, "due": due, "done": done,
                    "difference": difference, "remaining": remaining, "days_left": days_left,
                    "elapsed_days": elapsed, "average": average, "forecast": forecast,
                    "pace_needed": remaining / days_left if days_left and remaining > 0 else None,
                    "catch_up": -difference / days_left if difference < 0 and days_left else None,
                    "today_target": today_target, "today_actual": today_actual}

        goals = []
        first_by_challenge = {}
        for challenge in active:
            cid = challenge["id"]
            rows = periods[cid]
            started = [p for p in rows if _date(p["start_date"]) <= today]
            current = next((p for p in reversed(started) if _date(p["end_date"]) >= today),
                           started[-1] if started else None)
            goal = calculation.goals.get((cid, today))
            unit = goal["unit"] if goal else challenge["unit"]
            if current is None:
                # Dönemi henüz başlamadı: hesap boş pencerelerle gösterilir.
                begin = finish = today
                windows = {key: window(cid, unit, today + timedelta(days=1), today) for key in
                           ("week", "month", "period", "year")}
                carried = 0.0
            else:
                begin, finish = _date(current["start_date"]), _date(current["end_date"])
                first = anchor = _date(rows[0]["start_date"])
                for previous, following in zip(started, started[1:]):
                    # Yanlış başlangıç: ilk iki gün içinde yeniden başlatılan dönem yıllık hesaba da girmez.
                    if (_date(previous["start_date"]) == first
                            and (_date(previous["end_date"]) - _date(previous["start_date"])).days + 1 < FALSE_START_DAYS):
                        first = _date(following["start_date"])
                    # Yarıda bırakılıp yeniden başlatılan dönem: hafta ve ay yeni başlangıçtan sayar.
                    if (_date(previous["end_date"]) - _date(previous["start_date"])).days + 1 < CLIMB_STEPS:
                        anchor = _date(following["start_date"])
                first_by_challenge[cid] = first
                windows = {
                    "week": window(cid, unit, max(week_start, anchor), week_end),
                    "month": window(cid, unit, max(month_start, anchor), month_end),
                    "period": window(cid, unit, begin, finish, current["id"]),
                    "year": window(cid, unit, max(year_start, first), year_end),
                }
                carried = calculation.carried.get((cid, current["id"], unit), 0.0) if unit != "check" else 0.0
                period = windows["period"]
                if carried:
                    period["difference"] += carried
                    period["catch_up"] = (-period["difference"] / period["days_left"]
                                          if period["difference"] < 0 and period["days_left"] else None)
            period = windows["period"]
            balance = period["difference"] if unit != "check" else 0.0
            goals.append({"challenge_id": cid, "name": challenge["name"], "color": challenge["color"],
                          "unit": unit, "period_start": begin, "period_end": finish,
                          "balance": balance, "carried": carried,
                          # Bugünkü hedefe eklenecek telafi: açık, dönemin kalan günlerine yayılır.
                          "suggestion": (period["catch_up"] if balance < 0 and period["today_target"] > 0
                                         and period["catch_up"] else None),
                          "windows": windows})

        totals = {}
        for key in ("week", "month", "period", "year"):
            timed = [g["windows"][key] for g in goals if g["unit"] == "seconds"]
            forecasts = [w["forecast"] for w in timed if w["forecast"] is not None]
            totals[key] = {"target": math.fsum(w["target"] for w in timed),
                           "done": math.fsum(w["done"] for w in timed),
                           "due": math.fsum(w["due"] for w in timed),
                           "difference": math.fsum(w["difference"] for w in timed),
                           "forecast": math.fsum(forecasts) if forecasts else None,
                           "elapsed_days": max((w["elapsed_days"] for w in timed), default=0),
                           "goals": len(timed)}

        # Geçen hafta: hedef hedef yapılan / gereken, en iyi gün ve tam günler.
        previous_start, previous_end = week_start - timedelta(days=7), week_start - timedelta(days=1)
        summary = []
        for challenge in active:
            cid = challenge["id"]
            units = {calculation.goals[(cid, day)]["unit"] for day in _days(previous_start, previous_end)
                     if (cid, day) in calculation.goals and calculation.goals[(cid, day)]["active"]}
            for unit in sorted(units):
                week = window(cid, unit, previous_start, previous_end)
                if week["target"] > 0 or week["done"] > 0:
                    summary.append({"challenge_id": cid, "name": challenge["name"], "color": challenge["color"],
                                    "unit": unit, "target": week["target"], "done": week["done"]})
        last_week = None
        if summary:
            results = [(day, calculation.day(day)) for day in _days(previous_start, previous_end)]
            best = max(results, key=lambda item: item[1]["actual_seconds"])
            last_week = {"start": previous_start, "end": previous_end, "goals": summary,
                         "total_seconds": math.fsum(r["actual_seconds"] for _, r in results),
                         "best_day": best[0] if best[1]["actual_seconds"] > 0 else None,
                         "best_seconds": best[1]["actual_seconds"],
                         "full_days": sum(r["credited_complete"] for _, r in results),
                         "goal_days": sum(bool(r["eligible"]) for _, r in results)}
        # Ay arşivi: haftalık ve aylık hesap yenilense de biten aylar burada kalır.
        # Kayıtlardan her seferinde yeniden hesaplanır; geçmiş bir düzeltme arşivi de düzeltir.
        months = []
        first = self.first_day()
        cursor = first.replace(day=1) if first is not None and first <= today else None
        while cursor is not None and cursor <= today:
            closing = (cursor + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            begin, upto = max(cursor, first), min(closing, today)
            rows = []
            for challenge in calculation.challenges:
                cid = challenge["id"]
                units = {calculation.goals[(cid, day)]["unit"] for day in _days(begin, upto)
                         if (cid, day) in calculation.goals and calculation.goals[(cid, day)]["active"]}
                own = max(begin, first_by_challenge.get(cid, begin))
                for unit in sorted(units):
                    month = window(cid, unit, own, upto)
                    # Süren ayda bugünün bitmemiş hedefi borç sayılmaz ("Bu ay" durumuyla aynı hesap).
                    needed = month["due"] if closing >= today else month["target"]
                    if needed > 0 or month["done"] > 0:
                        rows.append({"challenge_id": cid, "name": challenge["name"], "color": challenge["color"],
                                     "unit": unit, "target": needed, "done": month["done"]})
            if rows and closing < today:              # süren ay "Bu ay"da izlenir; burada yalnız biten aylar
                results = [calculation.day(day) for day in
                           _days(max(begin, min(first_by_challenge.values(), default=begin)), upto)]
                timed = [row for row in rows if row["unit"] == "seconds"]
                months.append({"year": cursor.year, "month": cursor.month, "start": begin, "end": upto,
                               "current": closing >= today, "goals": rows,
                               "target_seconds": math.fsum(row["target"] for row in timed),
                               "done_seconds": math.fsum(row["done"] for row in timed),
                               "total_seconds": math.fsum(r["actual_seconds"] for r in results),
                               "full_days": sum(r["credited_complete"] for r in results),
                               "goal_days": sum(bool(r["eligible"]) for r in results)})
            cursor = closing + timedelta(days=1)
        months.reverse()
        # Biten 30 günlük dönemler: yeni dönem başlatılınca eskisi burada bir satır olarak kalır.
        finished = []
        for challenge in calculation.challenges:
            cid = challenge["id"]
            with self.repo.lock:
                rows = self.repo.periods(cid)
            for index, row in enumerate(rows):
                begin = _date(row["start_date"])
                days = sorted(day for (owner, day), goal in calculation.goals.items()
                              if owner == cid and goal["period_id"] == row["id"] and goal["active"])
                if not days or days[-1] >= today or index == len(rows) - 1 and _date(row["end_date"]) >= today:
                    continue
                unit = calculation.goals[(cid, days[-1])]["unit"]
                span = window(cid, unit, begin, days[-1], row["id"])
                details = [next((d for d in calculation.day(day)["details"] if d["challenge_id"] == cid), None)
                           for day in days]
                eligible = [d for d in details if d and d["eligible"]]
                finished.append({"challenge_id": cid, "name": challenge["name"], "color": challenge["color"],
                                 "unit": unit, "start": begin, "end": days[-1],
                                 "target": span["target"], "done": span["done"],
                                 "goal_days": len(eligible),
                                 "full_days": sum(is_complete(d["credited"]) for d in eligible),
                                 "filled_days": sum(bool(d["filled"]) for d in eligible)})
        finished.sort(key=lambda item: (item["end"], item["name"]), reverse=True)
        return {"today": today, "goals": goals, "totals": totals, "last_week": last_week,
                "months": months, "periods": finished}

    def achievements(self, as_of: date | str | None = None, *, streaks: dict | None = None,
                     climb: dict | None = None) -> list[dict[str, Any]]:
        """Rozetler: bütün geçmişten hesaplanan kilometre taşları ve bir sonrakine kalan yol.

        ``streaks`` ve ``climb`` verilirse yeniden hesaplanmaz (ekran her yenilemede bir kez hesaplar).
        """
        today = _date(as_of) if as_of is not None else self._today()
        streaks = self.streaks(today) if streaks is None else streaks
        climb = self.climb(today) if climb is None else climb
        longest = streaks[None]["longest"]
        peak = max((d["position"] for d in climb["days"]), default=0)
        full_days = filled = 0
        total = 0.0
        months: dict[tuple[int, int], dict[int, list[float]]] = {}
        first = self._first_day()
        if first is not None and first <= today:
            month_end = (today.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            calculation = self._calculation(first, month_end, history=True)
            for day in _days(first, today):
                result = calculation.day(day)
                total += result["actual_seconds"]
                full_days += bool(result["complete"])
                filled += sum(bool(d["filled"]) for d in result["details"])
            # Tam ay: bir takvim ayında her hedefin o ayki bütün günlerinin toplamı yapıldı mı?
            # Fazla çalışılan gün eksik günü kapatır; ay bitmeden de kazanılabilir.
            for (cid, work_date), goal in calculation.goals.items():
                if goal["active"] and not goal["rest"] and goal["target"] > 0 and first <= work_date <= month_end:
                    actual = calculation.own(cid, work_date, goal["unit"]) if work_date <= today else 0.0
                    months.setdefault((work_date.year, work_date.month), {}).setdefault(cid, []).append(
                        actual / float(goal["target"]))
        hours = total / 3600.0
        best_month = max((min(math.fsum(shares) / len(shares) for shares in goals.values())
                          for goals in months.values()), default=0.0)
        month_percent = min(100.0, best_month * 100.0)
        if best_month < 1.0:
            month_percent = min(month_percent, 99.0)

        def badge(key, kind, title, hint, value, goal, unit):
            shown = min(value, goal)
            text = f"{int(shown)} / {goal} {unit}" if value < goal else "kazanıldı"
            return {"key": key, "kind": kind, "title": title, "hint": hint, "earned": value >= goal,
                    "progress": text, "fraction": min(1.0, value / goal) if goal else 1.0}

        return [
            badge("first_day", "step", "İlk adım", "Bütün hedeflerini bitirdiğin ilk gün.", full_days, 1, "gün"),
            badge("streak_3", "flame", "3 gün seri", "Üst üste 3 tam gün.", longest, 3, "gün"),
            badge("streak_7", "flame", "7 gün seri", "Üst üste 7 tam gün.", longest, 7, "gün"),
            badge("hours_10", "clock", "10 saat", "Toplam 10 saat çalışma.", hours, 10, "sa"),
            badge("hours_50", "clock", "50 saat", "Toplam 50 saat çalışma.", hours, 50, "sa"),
            badge("camp_1", "tent", "1. kamp", "Dağda 5. adıma ulaş.", peak, 5, "adım"),
            badge("halfway", "peak", "Yarı yol", f"Dağda {math.ceil(climb['total'] / 2)}. adıma ulaş.", peak,
                  math.ceil(climb["total"] / 2), "adım"),
            badge("summit", "flag", "Zirve", f"Dağın {climb['total']} adımının hepsini çık.", peak, climb["total"], "adım"),
            badge("comeback", "refill", "Telafi", "Eksik kalan bir günü fazla çalışarak sonradan tamamla.",
                  filled, 1, "gün"),
            badge("full_month", "calendar", "Tam ay", "Bir takvim ayında bütün hedeflerinin aylık toplamını yap.",
                  month_percent, 100, "%"),
        ]

    def report(self, start: date | str, end: date | str) -> dict[str, Any]:
        start, end = _date(start), _date(end)
        if start > end:
            raise ValueError("Başlangıç tarihi bitiş tarihinden sonra olamaz.")
        span = (end - start).days + 1
        previous_start = start - timedelta(days=span)
        previous_end = start - timedelta(days=1)
        calculation = self._calculation(previous_start, end, history=True)
        first = self.first_day()
        daily = [{"date": day, **calculation.day(day),
                  "before_start": first is not None and day < first} for day in _days(start, end)]
        streaks = calculation.streaks(end)
        eligible_days = [d for d in daily if d["completion"] is not None]
        completed_days = sum(d["complete"] for d in eligible_days)
        # A still-open current workday remains in progress until it is finished.
        today, closed = calculation.today, calculation.closed
        open_day = today if today not in closed else None

        def settled(pairs):
            """Averages skip the unfinished current day unless it is all there is."""
            done = [value for day, value in pairs if not (day == open_day and not is_complete(value))]
            return done or [value for _, value in pairs]

        completions = settled([(d["date"], d["completion"]) for d in eligible_days])
        # Days before the first record are not "days without work": the app was not in use.
        tracked_days = sum(not d["future"] and not d["before_start"] for d in daily)
        missed_days = sum(not d["complete"] and
                          (d["date"] < today or d["date"] in closed)
                          for d in eligible_days)
        rest_days = sum(not d["future"] and d["completion"] is None and
                        any(x["rest"] for x in d["details"]) for d in daily)
        total = sum(d["actual_seconds"] for d in daily)
        extras = sum(d["extra_seconds"] for d in daily)
        summaries = {}
        for result in daily:
            for detail in result["details"]:
                cid = detail["challenge_id"]
                summary = summaries.setdefault(cid, {
                    "challenge_id": cid, "name": detail["name"], "unit": detail["unit"],
                    "total_seconds": 0.0, "actual": 0.0, "extra_seconds": 0.0,
                    "actual_by_unit": {},
                    "eligible_days": 0, "completed_days": 0, "missed_days": 0,
                    "rest_days": 0, "_completions": [],
                })
                summary["total_seconds"] += detail["actual_seconds"]
                summary["extra_seconds"] += detail["extra_seconds"]
                for unit, actual in detail["actual_by_unit"].items():
                    summary["actual_by_unit"][unit] = summary["actual_by_unit"].get(unit, 0.0) + actual
                if detail["rest"] and not result["future"]:
                    summary["rest_days"] += 1
                if detail["eligible"]:
                    summary["eligible_days"] += 1
                    summary["_completions"].append((result["date"], detail["completion"]))
                    if is_complete(detail["completion"]):
                        summary["completed_days"] += 1
                    elif result["date"] < today or result["date"] in closed:
                        summary["missed_days"] += 1
        for summary in summaries.values():
            goal_completions = settled(summary.pop("_completions"))
            if len(summary["actual_by_unit"]) == 1:
                summary["actual"] = next(iter(summary["actual_by_unit"].values()))
            else:
                # Adding pages to seconds would invent an unusable total. Preserve
                # each historical unit explicitly when the user has changed it.
                summary["actual"] = None
                summary["unit"] = "mixed"
            summary["completion"] = _average_completion(goal_completions)
            summary["streak"] = streaks[summary["challenge_id"]]
        challenges = sorted(summaries.values(), key=lambda s: (-s["total_seconds"], s["name"]))
        weekday = []
        for weekday_index in range(7):
            matches = [d for d in daily if d["date"].weekday() == weekday_index]
            elapsed = [d for d in matches if not d["future"] and not d["before_start"]]
            rates = [d["completion"] for d in matches if d["completion"] is not None]
            seconds = sum(d["actual_seconds"] for d in matches)
            weekday.append({"weekday": weekday_index, "days": len(matches),
                            "elapsed_days": len(elapsed),
                            "eligible_days": len(rates), "total_seconds": seconds,
                            # Future dates still retain persisted range totals,
                            # but cannot dilute historical weekday productivity.
                            "average_seconds": (sum(d["actual_seconds"] for d in elapsed) / len(elapsed)
                                                if elapsed else 0.0),
                            "completion": _average_completion(rates)})
        previous_total = sum(calculation.day(day)["actual_seconds"]
                             for day in _days(previous_start, previous_end))
        return {"start": start, "end": end, "total_seconds": total,
                "extra_seconds": extras,
                "completion": _average_completion(completions),
                "completion_days": len(completions),
                "open_day_excluded": len(completions) != len(eligible_days),
                "first_day": first, "tracked_days": tracked_days,
                "completed_days": completed_days, "missed_days": missed_days,
                "rest_days": rest_days, "daily": daily, "challenges": challenges,
                "weekday": weekday,
                "most_worked": challenges[0] if challenges and challenges[0]["total_seconds"] > 0 else None,
                "previous_start": previous_start, "previous_end": previous_end,
                "previous_seconds": previous_total,
                "change_percent": ((total - previous_total) / previous_total * 100.0
                                   if previous_total > 0 else None),
                "streak": streaks[None]}
