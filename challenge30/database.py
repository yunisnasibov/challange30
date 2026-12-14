"""Transactional SQLite persistence. Dates are local workdays; durations are seconds."""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import threading
import tempfile
from typing import Any, Iterator
import uuid


class DatabaseRecoveryError(RuntimeError):
    """Opening failed; validation preserves the original file set for recovery."""


def as_date(value: date | str) -> date:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else date.fromisoformat(value)


def as_datetime(value: datetime | str) -> datetime:
    result = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    if result.tzinfo is not None:
        raise ValueError("Yerel saat kullanılmalı; saat dilimi içeren kayıt desteklenmiyor.")
    return result


def _weekdays(values: Any) -> list[int]:
    if values is None:
        return list(range(7))
    result = sorted(set(values))
    if any(isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 6 for v in result):
        raise ValueError("Çalışma günleri 0 ile 6 arasında olmalı.")
    return result


def _amount(value: Any, *, allow_zero: bool = False) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError("Geçerli bir miktar girin.") from None
    if not math.isfinite(result) or result < 0 or (result == 0 and not allow_zero):
        raise ValueError("Miktar pozitif ve sonlu olmalı.")
    return result


# Kimlikler metin (uuid): iki bilgisayar arasında eşitlemede çakışmaz.
EXTRA_TABLES = """
CREATE TABLE IF NOT EXISTS habits (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    color TEXT NOT NULL,
    per_week INTEGER NOT NULL CHECK (per_week BETWEEN 1 AND 7),
    start_date TEXT NOT NULL,
    archived INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS habit_days (
    habit_id TEXT NOT NULL REFERENCES habits(id) ON DELETE CASCADE,
    work_date TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(habit_id, work_date)
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    due_date TEXT NOT NULL,
    due_time TEXT,
    note TEXT NOT NULL DEFAULT '',
    done_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(due_date);
CREATE TABLE IF NOT EXISTS plan_added_days (
    challenge_id INTEGER NOT NULL,
    work_date TEXT NOT NULL,
    PRIMARY KEY(challenge_id, work_date)
);
"""
TASK_CATEGORIES = ("ders", "is", "kisisel")


class Repository:
    SCHEMA_VERSION = 1
    UNITS = {"seconds", "pages", "items", "check"}
    REQUIRED_TABLES = {
        "settings", "challenges", "periods", "goal_versions", "daily_goals",
        "challenge_archives", "sessions", "session_allocations", "manual_entries",
        "notes", "closures", "closure_events",
    }
    REQUIRED_COLUMNS = {
        "settings": {"key", "value"},
        "challenges": {"id", "name", "unit", "target", "color", "archived", "archive_date", "created_at"},
        "periods": {"id", "challenge_id", "start_date", "end_date", "weekdays"},
        "goal_versions": {"id", "period_id", "effective_date", "target", "unit", "weekdays"},
        "daily_goals": {"challenge_id", "work_date", "period_id", "target", "unit", "rest"},
        "challenge_archives": {"id", "challenge_id", "start_date", "end_date"},
        "sessions": {"id", "challenge_id", "start", "end", "seconds", "note", "created_at"},
        "session_allocations": {"session_id", "work_date", "amount"},
        "manual_entries": {"id", "challenge_id", "work_date", "amount", "unit", "note", "created_at"},
        "notes": {"challenge_id", "work_date", "note"},
        "closures": {"work_date", "closed_at", "reopened_at", "summary"},
        "closure_events": {"id", "work_date", "closed_at"},
    }

    def __init__(self, path: str | Path):
        self.path = Path(path) if str(path) != ":memory:" else Path(":memory:")
        self.lock = threading.RLock()
        self._transaction_depth = 0
        self._closed = False
        if str(path) != ":memory:":
            # SQLite may checkpoint/delete WAL sidecars even when opening fails.
            # Inspect an isolated copy before giving SQLite access to the original.
            if self.path.is_file():
                try:
                    with self._isolated_file_set(self.path) as snapshot:
                        with closing(sqlite3.connect(snapshot)) as connection:
                            self._check_database(connection, allow_empty=True)
                except (OSError, sqlite3.DatabaseError, ValueError) as exc:
                    raise DatabaseRecoveryError(
                        f"Veri dosyası açılamadı; özgün dosya seti korunuyor: {self.path}. "
                        "Doğrulanmış bir yedekten geri yükleyin."
                    ) from exc
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = self._connect()
        try:
            integrity = self.conn.execute("PRAGMA quick_check").fetchone()[0]
            if integrity != "ok":
                raise sqlite3.DatabaseError(integrity)
            version = self.conn.execute("PRAGMA user_version").fetchone()[0]
            if version > self.SCHEMA_VERSION:
                raise DatabaseRecoveryError("Bu veri dosyası uygulamanın daha yeni bir sürümüne ait.")
            if version == 0:
                existing = self.conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                if existing:
                    raise DatabaseRecoveryError("Tanınmayan veri dosyası korundu. Geçerli bir yedek seçin.")
                migration = Path(__file__).with_name("migrations") / "001_initial.sql"
                self.conn.executescript("BEGIN IMMEDIATE;\n" + migration.read_text(encoding="utf-8"))
                self._transaction_depth = 1
                try:
                    self._seed()
                    self.conn.execute("COMMIT")
                except BaseException:
                    if self.conn.in_transaction:
                        self.conn.execute("ROLLBACK")
                    raise
                finally:
                    self._transaction_depth = 0
            self._check_schema(self.conn)
            self._check_settings(self.conn)
            self._check_domain(self.conn)
            if self.conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise DatabaseRecoveryError("Veri dosyasında eksik ilişkili kayıtlar var. Doğrulanmış bir yedek seçin.")
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=FULL")
            # Additive performance migration also upgrades already-created v1 files.
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_recent ON sessions(start DESC,id DESC)")
            # 1.7: haftalık hedefler ve görevler. Ek tablolar; eski sürümler dosyayı yine açabilir.
            self.conn.executescript(EXTRA_TABLES)
        except (sqlite3.DatabaseError, ValueError, DatabaseRecoveryError) as exc:
            self.conn.close()
            self._closed = True
            if isinstance(exc, DatabaseRecoveryError):
                raise
            raise DatabaseRecoveryError(
                f"Veri dosyası açılamadı: {self.path}. "
                "Doğrulanmış bir yedekten geri yükleyin."
            ) from exc

    def _connect(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(str(self.path), timeout=10, isolation_level=None, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=10000")
            return conn
        except sqlite3.DatabaseError as exc:
            raise DatabaseRecoveryError(f"Veri dosyası açılamadı: {self.path}") from exc

    def reopen_connection(self) -> None:
        with self.lock:
            if not self._closed:
                self.conn.close()
            self.conn = self._connect()
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=FULL")
            self._closed = False

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Nested callers get savepoints; outer commit covers session + timer checkpoint."""
        with self.lock:
            depth = self._transaction_depth
            savepoint = f"nested_{depth}"
            self.conn.execute("BEGIN IMMEDIATE" if depth == 0 else f"SAVEPOINT {savepoint}")
            self._transaction_depth += 1
            try:
                yield self.conn
                self.conn.execute("COMMIT" if depth == 0 else f"RELEASE SAVEPOINT {savepoint}")
            except BaseException:
                if depth == 0:
                    if self.conn.in_transaction:
                        self.conn.execute("ROLLBACK")
                else:
                    self.conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                    self.conn.execute(f"RELEASE SAVEPOINT {savepoint}")
                raise
            finally:
                self._transaction_depth -= 1

    def close(self) -> None:
        with self.lock:
            if not self._closed:
                self.conn.close()
                self._closed = True

    def _seed(self) -> None:
        from .domain import WorkdayService
        with self.transaction():
            if self.get_setting("seeded", False):
                return
            self.set_setting("cutoff", "04:00")
            self.set_setting("notifications", True)
            self.set_setting("startup", False)
            self.set_setting("seeded", True)
            start = WorkdayService(self).logical_day(datetime.now())
            for name, target, color in (
                ("Trading", 14400, "#35C9C1"), ("Kodlama", 14400, "#559BFA"),
                ("İngilizce", 7200, "#B49CFA"), ("Kitap Okuma", 900, "#E9BE69"),
            ):
                self.add_challenge(name, "seconds", target, start, list(range(7)), color)

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.lock:
            row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
            return json.loads(row[0]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
        self._validate_setting(key, value)
        with self.transaction():
            self.conn.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                              (key, encoded))

    @staticmethod
    def _challenge(row: sqlite3.Row, icons: dict | None = None) -> dict:
        result = dict(row)
        result["archived"] = bool(result["archived"])
        result["icon"] = (icons or {}).get(str(result["id"]), "")
        return result

    def list_challenges(self, include_archived: bool = False) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM challenges" + ("" if include_archived else " WHERE archived=0") + " ORDER BY id").fetchall()
            icons = self.goal_icons()
            return [self._challenge(row, icons) for row in rows]

    def get_challenge(self, challenge_id: int) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM challenges WHERE id=?", (challenge_id,)).fetchone()
            return self._challenge(row, self.goal_icons()) if row else None

    def goal_icons(self) -> dict:
        """Hedeflerin seçilen ikonları (ayar olarak: tablo şeması değişmez, eski sürümler dosyayı yine açar)."""
        try:
            row = self.conn.execute("SELECT value FROM settings WHERE key='goal_icons'").fetchone()
            value = json.loads(row["value"]) if row else {}
        except (sqlite3.Error, ValueError, TypeError):
            return {}
        return {str(k): str(v) for k, v in value.items()} if isinstance(value, dict) else {}

    def set_goal_icon(self, challenge_id: int, icon: str | None) -> None:
        icons = self.goal_icons()
        if icon:
            icons[str(int(challenge_id))] = str(icon)[:40]
        else:
            icons.pop(str(int(challenge_id)), None)
        self.set_setting('goal_icons', icons)

    def _require_challenge(self, challenge_id: int) -> dict:
        row = self.get_challenge(challenge_id)
        if row is None:
            raise ValueError("Challenge bulunamadı.")
        return row

    def add_challenge(self, name: str, unit: str, target: float, start_date: date | str,
                      weekdays: list[int] | None = None, color: str = "#35C9C1") -> int:
        name = str(name).strip()
        if not name or len(name) > 100:
            raise ValueError("Challenge adı 1 ile 100 karakter arasında olmalı.")
        if unit not in self.UNITS:
            raise ValueError("Geçersiz hedef birimi.")
        target = 1.0 if unit == "check" else _amount(target)
        days = _weekdays(weekdays)
        start = as_date(start_date)
        with self.transaction():
            cursor = self.conn.execute("INSERT INTO challenges(name,unit,target,color,created_at) VALUES(?,?,?,?,?)",
                                       (name, unit, target, color, datetime.now().isoformat()))
            challenge_id = cursor.lastrowid
            self._new_period(challenge_id, start, days)
            return int(challenge_id)

    def _new_period(self, challenge_id: int, start: date, weekdays: list[int]) -> int:
        challenge = self._require_challenge(challenge_id)
        end = start + timedelta(days=29)
        self._editable_range(start, end)
        cursor = self.conn.execute("INSERT INTO periods(challenge_id,start_date,end_date,weekdays) VALUES(?,?,?,?)",
                                   (challenge_id, start.isoformat(), end.isoformat(), json.dumps(weekdays)))
        period_id = int(cursor.lastrowid)
        self.conn.execute("INSERT INTO goal_versions(period_id,effective_date,target,unit,weekdays) VALUES(?,?,?,?,?)",
                          (period_id, start.isoformat(), challenge["target"], challenge["unit"], json.dumps(weekdays)))
        self.conn.executemany("INSERT INTO daily_goals(challenge_id,work_date,period_id,target,unit,rest) VALUES(?,?,?,?,?,?)",
                             [(challenge_id, (start + timedelta(days=n)).isoformat(), period_id,
                               challenge["target"], challenge["unit"], int((start + timedelta(days=n)).weekday() not in weekdays))
                              for n in range(30)])
        return period_id

    def edit_challenge(self, challenge_id: int, **fields: Any) -> None:
        """Change a goal. Name and colour simply change.

        Without ``effective_date`` a new daily amount or a new set of working days
        applies to the whole current 30-day period (and any later one): every
        week, month and year figure is then computed as if the goal had always
        been planned that way. Finished periods keep their own plan. With an
        ``effective_date`` the change starts on that day instead; the window uses
        that for a new unit, since earlier records were measured in the old one.
        """
        from .domain import WorkdayService
        allowed = {"name", "unit", "target", "color", "weekdays", "effective_date"}
        if set(fields) - allowed:
            raise ValueError("Desteklenmeyen challenge alanı.")
        with self.transaction():
            current = self._require_challenge(challenge_id)
            updated = {**current, **fields}
            if not str(updated["name"]).strip() or len(str(updated["name"])) > 100:
                raise ValueError("Geçerli bir challenge adı girin.")
            if updated["unit"] not in self.UNITS:
                raise ValueError("Geçersiz hedef birimi.")
            target = 1.0 if updated["unit"] == "check" else _amount(updated["target"])
            self.conn.execute("UPDATE challenges SET name=?,unit=?,target=?,color=? WHERE id=?",
                              (str(updated["name"]).strip(), updated["unit"], target, updated["color"], challenge_id))
            if not {"unit", "target", "weekdays"}.intersection(fields):
                return
            whole = "effective_date" not in fields
            today = WorkdayService(self).logical_day(datetime.now())
            effective = today if whole else as_date(fields["effective_date"])
            for period in self.periods(challenge_id):
                if as_date(period["end_date"]) < effective:
                    continue
                start = as_date(period["start_date"]) if whole else max(effective, as_date(period["start_date"]))
                days = _weekdays(fields["weekdays"]) if "weekdays" in fields else period["weekdays"]
                # Target and unit retain their date-specific value when only the schedule changes.
                goals = self.conn.execute("SELECT * FROM daily_goals WHERE period_id=? AND work_date>=?",
                                          (period["id"], start.isoformat())).fetchall()
                for goal in goals:
                    goal_date = as_date(goal["work_date"])
                    goal_target = target if {"target", "unit"}.intersection(fields) else goal["target"]
                    goal_unit = updated["unit"] if "unit" in fields else goal["unit"]
                    rest = int(goal_date.weekday() not in days) if "weekdays" in fields else goal["rest"]
                    if whole and goal["rest"] and not rest and goal_date < today:
                        # Geçmiş bir dinlenme günü plan değişikliğiyle çalışma günü oldu: dağ bunu
                        # ceza olarak saymaz (Hesap'ta eksik görünür, dağda adım düşmez).
                        self.conn.execute("INSERT OR IGNORE INTO plan_added_days(challenge_id,work_date) VALUES(?,?)",
                                          (challenge_id, goal["work_date"]))
                    if not whole and (goal_target, goal_unit, rest) != (goal["target"], goal["unit"], goal["rest"]):
                        self._editable(goal_date)
                    self.conn.execute("UPDATE daily_goals SET target=?,unit=?,rest=? WHERE challenge_id=? AND work_date=?",
                                      (goal_target, goal_unit, rest, challenge_id, goal["work_date"]))
                if whole:
                    # Plan bütün döneme uygulandı: önceki ara sürümler artık geçerli değil.
                    self.conn.execute("DELETE FROM goal_versions WHERE period_id=?", (period["id"],))
                self.conn.execute("INSERT INTO goal_versions(period_id,effective_date,target,unit,weekdays) VALUES(?,?,?,?,?)",
                                  (period["id"], start.isoformat(), target, updated["unit"], json.dumps(days)))
                if "weekdays" in fields:
                    self.conn.execute("UPDATE periods SET weekdays=? WHERE id=?", (json.dumps(days), period["id"]))

    def plan_added_days(self) -> set[tuple[int, date]]:
        """(hedef, gün): plan değişikliğiyle sonradan çalışma günü olmuş geçmiş dinlenme günleri."""
        with self.lock:
            rows = self.conn.execute("SELECT challenge_id, work_date FROM plan_added_days").fetchall()
        return {(int(r[0]), as_date(r[1])) for r in rows}

    def apply_plans_to_whole_periods(self, today: date | str) -> int:
        """One-time move to the rule "a plan change covers the whole period".

        Before 1.6 a change of daily amount or working days started on the day
        it was made. For every period still running on ``today`` the latest plan
        is applied to all of its days (days kept in another unit keep their own
        amount). Finished periods are left as they were. Returns the number of
        periods rewritten.
        """
        day = as_date(today).isoformat()
        changed = 0
        with self.transaction():
            periods = self.conn.execute("SELECT * FROM periods WHERE end_date>=? AND start_date<=?", (day, day)).fetchall()
            for period in periods:
                versions = self.conn.execute("SELECT * FROM goal_versions WHERE period_id=? ORDER BY effective_date,id",
                                             (period["id"],)).fetchall()
                if len(versions) < 2:
                    continue
                latest = versions[-1]
                days = _weekdays(json.loads(latest["weekdays"]))
                for goal in self.conn.execute("SELECT * FROM daily_goals WHERE period_id=?", (period["id"],)).fetchall():
                    same_unit = goal["unit"] == latest["unit"]
                    self.conn.execute("UPDATE daily_goals SET target=?,rest=? WHERE challenge_id=? AND work_date=?",
                                      (latest["target"] if same_unit else goal["target"],
                                       int(as_date(goal["work_date"]).weekday() not in days),
                                       goal["challenge_id"], goal["work_date"]))
                self.conn.execute("DELETE FROM goal_versions WHERE period_id=?", (period["id"],))
                self.conn.execute("INSERT INTO goal_versions(period_id,effective_date,target,unit,weekdays) VALUES(?,?,?,?,?)",
                                  (period["id"], period["start_date"], latest["target"], latest["unit"], json.dumps(days)))
                self.conn.execute("UPDATE periods SET weekdays=? WHERE id=?", (json.dumps(days), period["id"]))
                changed += 1
        return changed

    def challenge_footprint(self, challenge_id: int) -> dict[str, float]:
        """What deleting a goal would remove: timer sessions, manual entries, notes and the measured total."""
        with self.lock:
            sessions = self.conn.execute("SELECT COUNT(*),COALESCE(SUM(seconds),0) FROM sessions WHERE challenge_id=?",
                                         (challenge_id,)).fetchone()
            entries = self.conn.execute("SELECT COUNT(*),COALESCE(SUM(amount),0) FROM manual_entries WHERE challenge_id=?",
                                        (challenge_id,)).fetchone()
            notes = self.conn.execute("SELECT COUNT(*) FROM notes WHERE challenge_id=?", (challenge_id,)).fetchone()[0]
        return {"sessions": int(sessions[0]), "seconds": float(sessions[1]), "entries": int(entries[0]),
                "entry_amount": float(entries[1]), "notes": int(notes)}

    def delete_challenge(self, challenge_id: int) -> None:
        """Remove a goal and everything recorded for it. Cannot be undone; the caller backs up first."""
        with self.transaction():
            self._require_challenge(challenge_id)
            self.conn.execute("DELETE FROM session_allocations WHERE session_id IN "
                              "(SELECT id FROM sessions WHERE challenge_id=?)", (challenge_id,))
            for table in ("sessions", "manual_entries", "notes", "daily_goals", "challenge_archives", "plan_added_days"):
                self.conn.execute(f"DELETE FROM {table} WHERE challenge_id=?", (challenge_id,))
            self.conn.execute("DELETE FROM goal_versions WHERE period_id IN (SELECT id FROM periods WHERE challenge_id=?)",
                              (challenge_id,))
            self.conn.execute("DELETE FROM periods WHERE challenge_id=?", (challenge_id,))
            self.conn.execute("DELETE FROM challenges WHERE id=?", (challenge_id,))
            state = self.get_setting("timer_state")
            if isinstance(state, dict) and state.get("challenge_id") == challenge_id:
                self.conn.execute("DELETE FROM settings WHERE key='timer_state'")

    # ---- Haftada X gün hedefleri (süresiz, esnek günler) -------------------------------
    @staticmethod
    def _habit_fields(name: str, per_week: int) -> tuple[str, int]:
        name = str(name).strip()
        if not name or len(name) > 100:
            raise ValueError("Hedef adı 1 ile 100 karakter arasında olmalı.")
        per_week = int(per_week)
        if not 1 <= per_week <= 7:
            raise ValueError("Haftada 1 ile 7 gün arasında seçin.")
        return name, per_week

    def add_habit(self, name: str, per_week: int, start_date: date | str, color: str = "#5FE0C2") -> str:
        name, per_week = self._habit_fields(name, per_week)
        ident, now = uuid.uuid4().hex, datetime.now().isoformat()
        with self.transaction():
            self.conn.execute("INSERT INTO habits(id,name,color,per_week,start_date,archived,created_at,updated_at) "
                              "VALUES(?,?,?,?,?,0,?,?)", (ident, name, color, per_week, as_date(start_date).isoformat(), now, now))
        return ident

    def edit_habit(self, habit_id: str, name: str, per_week: int, color: str,
                   start_date: date | str | None = None) -> None:
        name, per_week = self._habit_fields(name, per_week)
        with self.transaction():
            habit = self.get_habit(habit_id)
            if habit is None:
                raise ValueError("Hedef bulunamadı.")
            start = as_date(start_date).isoformat() if start_date else habit["start_date"]
            self.conn.execute("UPDATE habits SET name=?,per_week=?,color=?,start_date=?,updated_at=? WHERE id=?",
                              (name, per_week, color, start, datetime.now().isoformat(), habit_id))

    def get_habit(self, habit_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM habits WHERE id=?", (habit_id,)).fetchone()
        return dict(row) if row else None

    def list_habits(self, include_archived: bool = False) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM habits" + ("" if include_archived else " WHERE archived=0")
                                     + " ORDER BY created_at,id").fetchall()
        return [dict(row) for row in rows]

    def set_habit_archived(self, habit_id: str, archived: bool) -> None:
        with self.transaction():
            self.conn.execute("UPDATE habits SET archived=?,updated_at=? WHERE id=?",
                              (int(bool(archived)), datetime.now().isoformat(), habit_id))

    def delete_habit(self, habit_id: str) -> None:
        with self.transaction():
            self.conn.execute("DELETE FROM habit_days WHERE habit_id=?", (habit_id,))
            self.conn.execute("DELETE FROM habits WHERE id=?", (habit_id,))

    def habit_days(self, habit_id: str) -> set[date]:
        with self.lock:
            return {as_date(row[0]) for row in
                    self.conn.execute("SELECT work_date FROM habit_days WHERE habit_id=?", (habit_id,))}

    def set_habit_day(self, habit_id: str, day: date | str, done: bool) -> None:
        """Bir günü yapıldı / yapılmadı olarak işaretler (başlangıçtan önceki günler olmaz)."""
        day = as_date(day)
        with self.transaction():
            habit = self.get_habit(habit_id)
            if habit is None:
                raise ValueError("Hedef bulunamadı.")
            if day < as_date(habit["start_date"]):
                raise ValueError("Başlangıç gününden önceye kayıt yazılamaz.")
            if done:
                self.conn.execute("INSERT OR IGNORE INTO habit_days(habit_id,work_date,created_at) VALUES(?,?,?)",
                                  (habit_id, day.isoformat(), datetime.now().isoformat()))
            else:
                self.conn.execute("DELETE FROM habit_days WHERE habit_id=? AND work_date=?", (habit_id, day.isoformat()))

    # ---- Görevler (son tarihli, tek seferlik işler) -------------------------------------
    @staticmethod
    def _task_fields(title: str, category: str, due_date, due_time) -> tuple[str, str, str, str | None]:
        title = str(title).strip()
        if not title or len(title) > 200:
            raise ValueError("Görev adı 1 ile 200 karakter arasında olmalı.")
        if category not in TASK_CATEGORIES:
            raise ValueError("Geçersiz görev türü.")
        time_text = None
        if due_time:
            time_text = str(due_time)[:5]
            if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", time_text):
                raise ValueError("Saat SS:DD biçiminde olmalı.")
        return title, category, as_date(due_date).isoformat(), time_text

    def add_task(self, title: str, category: str, due_date: date | str, due_time: str | None = None,
                 note: str = "") -> str:
        title, category, due, time_text = self._task_fields(title, category, due_date, due_time)
        ident, now = uuid.uuid4().hex, datetime.now().isoformat()
        with self.transaction():
            self.conn.execute("INSERT INTO tasks(id,title,category,due_date,due_time,note,done_at,created_at,updated_at) "
                              "VALUES(?,?,?,?,?,?,NULL,?,?)", (ident, title, category, due, time_text, str(note), now, now))
        return ident

    def edit_task(self, task_id: str, title: str, category: str, due_date: date | str,
                  due_time: str | None = None, note: str = "") -> None:
        title, category, due, time_text = self._task_fields(title, category, due_date, due_time)
        with self.transaction():
            self.conn.execute("UPDATE tasks SET title=?,category=?,due_date=?,due_time=?,note=?,updated_at=? WHERE id=?",
                              (title, category, due, time_text, str(note), datetime.now().isoformat(), task_id))

    def set_task_done(self, task_id: str, done: bool, when: datetime | None = None) -> None:
        stamp = (when or datetime.now()).isoformat() if done else None
        with self.transaction():
            self.conn.execute("UPDATE tasks SET done_at=?,updated_at=? WHERE id=?",
                              (stamp, datetime.now().isoformat(), task_id))

    def delete_task(self, task_id: str) -> None:
        with self.transaction():
            self.conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))

    def get_task(self, task_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
        return dict(row) if row else None

    def list_tasks(self) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM tasks ORDER BY due_date, COALESCE(due_time,'99:99'), created_at").fetchall()
        return [dict(row) for row in rows]

    def archive_challenge(self, challenge_id: int, effective_date: date | str | None = None) -> None:
        from .domain import WorkdayService
        with self.transaction():
            challenge = self._require_challenge(challenge_id)
            if challenge["archived"]:
                return
            day = as_date(effective_date) if effective_date else WorkdayService(self).logical_day(datetime.now())
            closed = self.conn.execute(
                "SELECT g.work_date FROM daily_goals g JOIN closures c ON c.work_date=g.work_date "
                "WHERE g.challenge_id=? AND g.work_date>=? AND c.reopened_at IS NULL "
                "AND NOT EXISTS (SELECT 1 FROM challenge_archives a WHERE a.challenge_id=g.challenge_id "
                "AND a.start_date<=g.work_date AND (a.end_date IS NULL OR a.end_date>=g.work_date)) "
                "ORDER BY g.work_date LIMIT 1", (challenge_id, day.isoformat())).fetchone()
            if closed:
                self._editable(closed[0])
            self.conn.execute("UPDATE challenges SET archived=1,archive_date=? WHERE id=?", (day.isoformat(), challenge_id))
            self.conn.execute("INSERT INTO challenge_archives(challenge_id,start_date) VALUES(?,?)", (challenge_id, day.isoformat()))

    def unarchive_challenge(self, challenge_id: int, effective_date: date | str | None = None) -> None:
        """Arşivlenen hedefi, dönemi yeniden başlatmadan geri getirir.

        Arşivde geçen günler boşluk olarak korunur (o günler için hedef sayılmaz);
        hedef, verilen günden (varsayılan: bugünkü çalışma günü) itibaren yeniden etkindir.
        """
        from .domain import WorkdayService
        with self.transaction():
            challenge = self._require_challenge(challenge_id)
            if not challenge["archived"]:
                return
            day = as_date(effective_date) if effective_date else WorkdayService(self).logical_day(datetime.now())
            self.conn.execute("DELETE FROM challenge_archives WHERE challenge_id=? AND end_date IS NULL AND start_date>=?",
                              (challenge_id, day.isoformat()))
            self.conn.execute("UPDATE challenge_archives SET end_date=? WHERE challenge_id=? AND end_date IS NULL",
                              ((day - timedelta(days=1)).isoformat(), challenge_id))
            self.conn.execute("UPDATE challenges SET archived=0,archive_date=NULL WHERE id=?", (challenge_id,))

    def restart_challenge(self, challenge_id: int, start_date: date | str, weekdays: list[int] | None = None) -> int:
        from .domain import WorkdayService
        start = as_date(start_date)
        with self.transaction():
            self._require_challenge(challenge_id)
            # Açık olan bugünkü çalışma gününde yapılan iş yeni dönemin ilk gününe taşınır;
            # daha sonraki günlerde kayıt varsa yeni dönem onların üzerine yazılmaz.
            today = WorkdayService(self).logical_day(datetime.now())
            guard = (start + timedelta(days=1) if start == today else start).isoformat()
            periods = self.periods(challenge_id)
            days = _weekdays(weekdays if weekdays is not None else (periods[-1]["weekdays"] if periods else None))
            self._editable_range(start, start + timedelta(days=29))
            # Restart is explicit; old dates are retained. Rewriting a populated future is refused.
            overlapping = self.conn.execute("SELECT id,start_date,end_date FROM periods WHERE challenge_id=? AND end_date>=?",
                                             (challenge_id, start.isoformat())).fetchall()
            for period in overlapping:
                if self.conn.execute("SELECT 1 FROM manual_entries WHERE challenge_id=? AND work_date>=? LIMIT 1", (challenge_id, guard)).fetchone() or self.conn.execute(
                    "SELECT 1 FROM session_allocations a JOIN sessions s ON a.session_id=s.id WHERE s.challenge_id=? AND a.work_date>=? LIMIT 1", (challenge_id, guard)).fetchone():
                    raise ValueError("Kayıtlı günlerin üzerine yeni dönem başlatılamaz. Daha sonraki bir başlangıç seçin.")
                if as_date(period["start_date"]) >= start:
                    raise ValueError("Yeni dönem mevcut dönemin başlangıcından sonra olmalı.")
                self._editable_range(start, period["end_date"])
                self.conn.execute("UPDATE periods SET end_date=? WHERE id=?", ((start-timedelta(days=1)).isoformat(), period["id"]))
                self.conn.execute("DELETE FROM daily_goals WHERE period_id=? AND work_date>=?", (period["id"], start.isoformat()))
            self.conn.execute("UPDATE challenge_archives SET end_date=? WHERE challenge_id=? AND end_date IS NULL",
                              ((start-timedelta(days=1)).isoformat(), challenge_id))
            self.conn.execute("UPDATE challenges SET archived=0,archive_date=NULL WHERE id=?", (challenge_id,))
            return self._new_period(challenge_id, start, days)

    def restart_active_challenges(self, start_date: date | str) -> int:
        """Etkin bütün hedefler için aynı günden yeni bir 30 günlük dönem başlatır.

        Dönemi zaten o gün (veya sonra) başlamış hedeflere dokunulmaz. Biri bile
        başlatılamazsa hiçbir hedef değişmez.
        """
        start = as_date(start_date)
        restarted = 0
        with self.transaction():
            for challenge in self.list_challenges():
                periods = self.periods(challenge["id"])
                if periods and as_date(periods[-1]["start_date"]) >= start:
                    continue
                self.restart_challenge(challenge["id"], start)
                restarted += 1
        return restarted

    def periods(self, challenge_id: int) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM periods WHERE challenge_id=? ORDER BY start_date,id", (challenge_id,)).fetchall()
            return [{**dict(row), "weekdays": json.loads(row["weekdays"])} for row in rows]

    def day_goal(self, challenge_id: int, day: date | str, include_archived: bool = False) -> dict | None:
        day_iso = as_date(day).isoformat()
        with self.lock:
            if not include_archived and self.conn.execute("SELECT 1 FROM challenge_archives WHERE challenge_id=? AND start_date<=? AND (end_date IS NULL OR end_date>=?)",
                                 (challenge_id, day_iso, day_iso)).fetchone():
                return None
            row = self.conn.execute("SELECT * FROM daily_goals WHERE challenge_id=? AND work_date=?", (challenge_id, day_iso)).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["date"] = result.pop("work_date")
            result["rest"] = bool(result["rest"])
            return result

    def progress(self, challenge_id: int, day: date | str) -> float:
        day_iso = as_date(day).isoformat()
        goal = self.day_goal(challenge_id, day)
        with self.lock:
            if goal:
                unit = goal["unit"]
            else:
                snapshot = self.conn.execute("SELECT unit FROM daily_goals WHERE challenge_id=? AND work_date=?", (challenge_id, day_iso)).fetchone()
                challenge = self._require_challenge(challenge_id)
                unit = snapshot[0] if snapshot else challenge["unit"]
            manual = self.conn.execute("SELECT COALESCE(SUM(amount),0) FROM manual_entries WHERE challenge_id=? AND work_date=? AND unit=?",
                                       (challenge_id, day_iso, unit)).fetchone()[0]
            automatic = 0
            if unit == "seconds":
                automatic = self.conn.execute("SELECT COALESCE(SUM(a.amount),0) FROM session_allocations a JOIN sessions s ON s.id=a.session_id WHERE s.challenge_id=? AND a.work_date=?",
                                              (challenge_id, day_iso)).fetchone()[0]
            return float(manual + automatic)

    def daily_seconds(self, challenge_id: int, day: date | str) -> float:
        day_iso = as_date(day).isoformat()
        with self.lock:
            automatic = self.conn.execute("SELECT COALESCE(SUM(a.amount),0) FROM session_allocations a JOIN sessions s ON s.id=a.session_id WHERE s.challenge_id=? AND a.work_date=?",
                                          (challenge_id, day_iso)).fetchone()[0]
            manual = self.conn.execute("SELECT COALESCE(SUM(amount),0) FROM manual_entries WHERE challenge_id=? AND work_date=? AND unit='seconds'",
                                       (challenge_id, day_iso)).fetchone()[0]
            return float(automatic + manual)

    def _editable(self, day: date | str) -> None:
        if as_date(day) in self.closed_days():
            raise ValueError("Bu gün kapalı. Düzeltme yapmadan önce günü yeniden açın.")

    def _editable_range(self, start: date | str, end: date | str) -> None:
        """Protect every affected day before a period creates or replaces goals."""
        with self.lock:
            closed = self.conn.execute(
                "SELECT work_date FROM closures WHERE work_date>=? AND work_date<=? "
                "AND reopened_at IS NULL ORDER BY work_date LIMIT 1",
                (as_date(start).isoformat(), as_date(end).isoformat())).fetchone()
            if closed:
                self._editable(closed[0])

    def add_entry(self, challenge_id: int, day: date | str, amount: float, note: str = "") -> int:
        value = _amount(amount)
        day_iso = as_date(day).isoformat()
        with self.transaction():
            self._require_challenge(challenge_id)
            self._editable(day)
            goal = self.day_goal(challenge_id, day, include_archived=True)
            if goal is None:
                raise ValueError("Seçilen günde aktif bir challenge dönemi yok.")
            if goal["unit"] == "check" and value != 1:
                raise ValueError("Tamamlandı kaydı için miktar 1 olmalı.")
            cursor = self.conn.execute("INSERT INTO manual_entries(challenge_id,work_date,amount,unit,note,created_at) VALUES(?,?,?,?,?,?)",
                                       (challenge_id, day_iso, value, goal["unit"], str(note), datetime.now().isoformat()))
            return int(cursor.lastrowid)

    def delete_entry(self, entry_id: int) -> None:
        with self.transaction():
            row = self.conn.execute("SELECT work_date FROM manual_entries WHERE id=?", (entry_id,)).fetchone()
            if row:
                self._editable(row[0])
                self.conn.execute("DELETE FROM manual_entries WHERE id=?", (entry_id,))

    def entries(self, challenge_id: int, day: date | str) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM manual_entries WHERE challenge_id=? AND work_date=? ORDER BY id", (challenge_id, as_date(day).isoformat())).fetchall()
            return [{**dict(row), "date": row["work_date"]} for row in rows]

    def set_note(self, challenge_id: int, day: date | str, note: str) -> None:
        with self.transaction():
            self._require_challenge(challenge_id)
            self._editable(day)
            self.conn.execute("INSERT INTO notes(challenge_id,work_date,note) VALUES(?,?,?) ON CONFLICT(challenge_id,work_date) DO UPDATE SET note=excluded.note",
                              (challenge_id, as_date(day).isoformat(), str(note)))

    def get_note(self, challenge_id: int, day: date | str) -> str:
        with self.lock:
            row = self.conn.execute("SELECT note FROM notes WHERE challenge_id=? AND work_date=?", (challenge_id, as_date(day).isoformat())).fetchone()
            return row[0] if row else ""

    def record_session(self, challenge_id: int, start: datetime | str, end: datetime | str, seconds: float,
                       note: str = "", session_id: str | None = None, *,
                       minimum_day: date | str | None = None, allow_closed_days: bool = False) -> str | None:
        """Record measured work, preserving retries and ignoring new empty sessions.

        Existing zero-duration records remain readable and retryable. Positive
        fractional seconds are stored exactly rather than rounded to a second.
        New recordings cannot modify closed days unless the caller explicitly
        identifies trusted work measured before closure. A live timer also passes
        its captured minimum logical day to protect against wall-clock rollback.
        """
        from .domain import WorkdayService
        start, end = as_datetime(start), as_datetime(end)
        amount = _amount(seconds, allow_zero=True)
        if end < start:
            raise ValueError("Oturum bitişi başlangıçtan önce olamaz.")
        identity = str(session_id or uuid.uuid4())
        with self.transaction():
            self._require_challenge(challenge_id)
            existing = self.conn.execute("SELECT * FROM sessions WHERE id=?", (identity,)).fetchone()
            if existing:
                if (existing["challenge_id"] != challenge_id or existing["start"] != start.isoformat() or
                        existing["end"] != end.isoformat() or not math.isclose(existing["seconds"], amount, abs_tol=1e-8)):
                    raise ValueError("Oturum kimliği farklı bir kayıtta zaten kullanılıyor.")
                return identity
            if amount == 0:
                return None
            parts = WorkdayService(self).split_interval(start, end, amount, minimum_day=minimum_day)
            if not allow_closed_days:
                for day, _ in parts:
                    self._editable(day)
            self.conn.execute("INSERT INTO sessions(id,challenge_id,start,end,seconds,note,created_at) VALUES(?,?,?,?,?,?,?)",
                              (identity, challenge_id, start.isoformat(), end.isoformat(), amount, str(note), datetime.now().isoformat()))
            self.conn.executemany("INSERT INTO session_allocations(session_id,work_date,amount) VALUES(?,?,?)",
                                  [(identity, day.isoformat(), value) for day, value in parts])
            return identity

    def session_first_day(self, session_key: str) -> date | None:
        """Workday on which a timer session (all its saved checkpoints) began."""
        with self.lock:
            row = self.conn.execute(
                "SELECT MIN(work_date) FROM session_allocations WHERE substr(session_id,1,?)=?",
                (len(session_key) + 1, session_key + ":")).fetchone()
        return as_date(row[0]) if row and row[0] else None

    def session_days(self, session_ids: list[str]) -> list[date]:
        """Workdays that received time from the given sessions."""
        days: set[date] = set()
        with self.lock:
            for index in range(0, len(session_ids), 400):
                chunk = list(session_ids[index:index + 400])
                for row in self.conn.execute(
                        "SELECT DISTINCT work_date FROM session_allocations WHERE session_id IN (%s)"
                        % ",".join("?" * len(chunk)), chunk):
                    days.add(as_date(row[0]))
        return sorted(days)

    def delete_session(self, session_id: str) -> None:
        """Explicit historical correction; all allocated days must first be reopened."""
        with self.transaction():
            for row in self.conn.execute("SELECT work_date FROM session_allocations WHERE session_id=?", (session_id,)):
                self._editable(row[0])
            self.conn.execute("DELETE FROM sessions WHERE id=?", (session_id,))

    def update_session(self, session_id: str, seconds: float, note: str | None = None) -> None:
        """Correct a session without applying today's cutoff to its historical dates."""
        amount = _amount(seconds, allow_zero=True)
        with self.transaction():
            session = self.conn.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            if session is None:
                raise ValueError("Oturum bulunamadı.")
            allocations = self.conn.execute("SELECT work_date,amount FROM session_allocations WHERE session_id=? ORDER BY work_date", (session_id,)).fetchall()
            for allocation in allocations:
                self._editable(allocation["work_date"])
            if amount == session["seconds"]:
                # A note correction must keep every historical allocation exact,
                # including zero-duration rows retained from earlier versions.
                self.conn.execute("UPDATE sessions SET note=? WHERE id=?",
                                  (session["note"] if note is None else str(note), session_id))
                return
            if session["seconds"] == 0 and amount > 0 and len(allocations) != 1:
                raise ValueError("Sıfır süreli oturumun tek bir kayıtlı günü yok. Günlere ayrı manuel kayıt ekleyin.")
            assigned = 0.0
            for index, allocation in enumerate(allocations):
                value = amount-assigned if index == len(allocations)-1 else amount * allocation["amount"] / session["seconds"] if session["seconds"] else 0.0
                self.conn.execute("UPDATE session_allocations SET amount=? WHERE session_id=? AND work_date=?", (value, session_id, allocation["work_date"]))
                assigned += value
            self.conn.execute("UPDATE sessions SET seconds=?,note=? WHERE id=?", (amount, session["note"] if note is None else str(note), session_id))

    @staticmethod
    def _session_limit(value: int | None) -> int | None:
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
            raise ValueError("Kayıt sınırı sıfır veya pozitif bir tam sayı olmalı.")
        return value

    def list_sessions(self, start: date | str | None = None, end: date | str | None = None,
                      limit: int | None = None) -> list[dict]:
        """Fetch selected sessions and every allocation together, without N+1 reads."""
        limit = self._session_limit(limit)
        if limit == 0:
            return []
        clauses, args = [], []
        if start is not None:
            clauses.append("a.work_date>=?")
            args.append(as_date(start).isoformat())
        if end is not None:
            clauses.append("a.work_date<=?")
            args.append(as_date(end).isoformat())
        selected = "SELECT s.* FROM sessions s"
        if clauses:
            selected += " WHERE s.id IN (SELECT a.session_id FROM session_allocations a WHERE " + " AND ".join(clauses) + ")"
        selected += " ORDER BY s.start DESC,s.id"
        if limit is not None:
            selected += " LIMIT ?"
            args.append(limit)
        query = ("WITH selected_sessions AS (" + selected + ") "
                 "SELECT s.*,a.work_date AS allocation_date,a.amount AS allocation_amount "
                 "FROM selected_sessions s LEFT JOIN session_allocations a ON a.session_id=s.id "
                 "ORDER BY s.start DESC,s.id,a.work_date")
        with self.lock:
            result = []
            previous_id = None
            for row in self.conn.execute(query, args):
                if row["id"] != previous_id:
                    item = dict(row)
                    item.pop("allocation_date")
                    item.pop("allocation_amount")
                    item["allocations"] = []
                    result.append(item)
                    previous_id = row["id"]
                if row["allocation_date"] is not None:
                    result[-1]["allocations"].append({"date": row["allocation_date"], "amount": row["allocation_amount"]})
            return result

    def recent_sessions(self, limit: int = 3) -> list[dict]:
        """Return complete focus groups, streaming only until enough groups finish.

        Safe timer checkpoints remain individual records. This read-only view merges
        consecutive same-challenge/same-note pieces with a gap of at most 2 seconds,
        exactly as the history presentation does. Allocation rows are unnecessary.
        """
        limit = self._session_limit(limit)
        if limit is None:
            raise ValueError("Son çalışmalar için kayıt sınırı belirtilmeli.")
        if limit == 0:
            return []
        with self.lock:
            cursor = self.conn.execute("SELECT * FROM sessions ORDER BY start DESC,id DESC")
            result: list[dict] = []
            finished = False
            try:
                while not finished:
                    chunk = cursor.fetchmany(256)
                    if not chunk:
                        break
                    for stored in chunk:
                        row = dict(stored)
                        current = result[-1] if result else None
                        gap = (as_datetime(current["start"])-as_datetime(row["end"])).total_seconds() if current else -1
                        if (current and current["challenge_id"] == row["challenge_id"] and
                                current["note"] == row["note"] and 0 <= gap <= 2):
                            current["id"] = row["id"]
                            current["start"] = row["start"]
                            current["created_at"] = row["created_at"]
                            current["seconds"] += row["seconds"]
                            current["ids"].append(row["id"])
                        else:
                            if len(result) == limit:
                                finished = True
                                break
                            row["ids"] = [row["id"]]
                            result.append(row)
            finally:
                cursor.close()
            for item in result:
                item["ids"].reverse()
            return result

    def compact_sessions(self, *, max_gap_seconds: float = 2.0, dry_run: bool = False) -> int:
        """Merge consecutive timer checkpoints of one focus run into one row.

        The timer stores a separate immutable row every five seconds so a retry
        can never count work twice. Once saved, those rows only describe one
        uninterrupted run; keeping thousands of them per day slows startup
        validation and inflates every backup. This maintenance step joins rows
        that share a timer session key, challenge and note and follow each other
        within ``max_gap_seconds`` -- the same rule the history view already uses
        for display. Per-day allocations are summed, so every report, streak and
        closed day keeps exactly the same totals. Pauses longer than the gap,
        zero-duration legacy rows and sessions not written by the timer are
        left untouched. The newest checkpoint of a live timer is also skipped so
        its idempotent retry identifier stays meaningful.

        Returns the number of rows removed (or removable when ``dry_run``).
        """
        removed = 0
        with self.transaction():
            protected = None
            state = self.load_timer_state()
            if isinstance(state, dict) and isinstance(state.get("session_key"), str) \
                    and type(state.get("next_segment")) is int:
                protected = f"{state['session_key']}:{state['next_segment'] - 1}"
            rows = self.conn.execute(
                "SELECT id,challenge_id,start,end,seconds,note FROM sessions "
                "WHERE seconds>0 ORDER BY challenge_id,start,end,id").fetchall()
            runs: list[list[sqlite3.Row]] = []
            current: list[sqlite3.Row] = []
            current_key = None
            for row in rows:
                key = row["id"].rpartition(":")[0]
                joinable = bool(key) and row["id"] != protected
                if joinable and current and key == current_key:
                    previous = current[-1]
                    try:
                        gap = (as_datetime(row["start"]) - as_datetime(previous["end"])).total_seconds()
                    except (TypeError, ValueError):
                        gap = -1.0
                    if (previous["challenge_id"] == row["challenge_id"] and previous["note"] == row["note"]
                            and 0 <= gap <= max_gap_seconds and row["end"] >= previous["end"]):
                        current.append(row)
                        continue
                if len(current) > 1:
                    runs.append(current)
                current, current_key = ([row], key) if joinable else ([], None)
            if len(current) > 1:
                runs.append(current)
            for run in runs:
                first, others = run[0], [row["id"] for row in run[1:]]
                identifiers = [first["id"], *others]
                by_day: dict[str, list[float]] = {}
                for index in range(0, len(identifiers), 400):
                    chunk = identifiers[index:index + 400]
                    for allocation in self.conn.execute(
                            "SELECT work_date,amount FROM session_allocations WHERE session_id IN (%s)"
                            % ",".join("?" * len(chunk)), chunk):
                        by_day.setdefault(allocation["work_date"], []).append(float(allocation["amount"]))
                seconds = math.fsum(float(row["seconds"]) for row in run)
                merged = {day: math.fsum(values) for day, values in by_day.items()}
                # Never trade exact history for tidiness: skip anything unusual.
                if not merged or not math.isclose(seconds, math.fsum(merged.values()), rel_tol=1e-9, abs_tol=0):
                    continue
                removed += len(others)
                if dry_run:
                    continue
                self.conn.execute("DELETE FROM session_allocations WHERE session_id=?", (first["id"],))
                for index in range(0, len(others), 400):
                    chunk = others[index:index + 400]
                    marks = ",".join("?" * len(chunk))
                    self.conn.execute(f"DELETE FROM session_allocations WHERE session_id IN ({marks})", chunk)
                    self.conn.execute(f"DELETE FROM sessions WHERE id IN ({marks})", chunk)
                self.conn.executemany("INSERT INTO session_allocations(session_id,work_date,amount) VALUES(?,?,?)",
                                      [(first["id"], day, value) for day, value in sorted(merged.items())])
                self.conn.execute("UPDATE sessions SET end=?,seconds=? WHERE id=?",
                                  (run[-1]["end"], seconds, first["id"]))
        return removed

    def erase_all(self) -> None:
        """Bütün hedefleri, çalışma kayıtlarını, notları ve gün kapanışlarını siler.

        Tercihler (gün bitiş saati, bildirimler, yedek klasörü) korunur. Çağıran taraf
        önce zamanlayıcıyı durdurur ve bir yedek alır; bu işlem geri alınamaz.
        """
        with self.transaction():
            for table in ("session_allocations", "sessions", "manual_entries", "notes", "closure_events",
                          "closures", "daily_goals", "goal_versions", "challenge_archives", "periods",
                          "challenges", "habit_days", "habits", "tasks", "plan_added_days"):
                self.conn.execute(f"DELETE FROM {table}")
            self.conn.execute("DELETE FROM settings WHERE key IN ('timer_state','logical_day_cursor')")
        self.reclaim_space()

    def reclaim_space(self) -> None:
        """Return pages freed by a large compaction to the file system."""
        with self.lock:
            if self._transaction_depth == 0 and str(self.path) != ":memory:":
                self.conn.execute("VACUUM")

    def save_timer_state(self, state: dict | None) -> None:
        with self.transaction():
            if state is None:
                self.conn.execute("DELETE FROM settings WHERE key='timer_state'")
            else:
                self.set_setting("timer_state", state)

    def load_timer_state(self) -> dict | None:
        return self.get_setting("timer_state")

    def reopen_day(self, day: date | str) -> None:
        with self.transaction():
            self.conn.execute("UPDATE closures SET reopened_at=? WHERE work_date=?", (datetime.now().isoformat(), as_date(day).isoformat()))

    def closed_days(self) -> set[date]:
        with self.lock:
            return {as_date(row[0]) for row in self.conn.execute("SELECT work_date FROM closures WHERE reopened_at IS NULL")}

    def restore_from(self, path: str | Path, *, clear_timer_state: bool = False) -> None:
        """Use SQLite's backup API in-place: existing repository clients keep a valid handle."""
        source_path = Path(path).resolve()
        if self.path != Path(":memory:") and source_path == self.path.resolve():
            raise ValueError("Açık veri dosyası kendi üzerine geri yüklenemez.")
        source = self._validated_backup(source_path)
        try:
            with self.lock:
                if self.conn.in_transaction:
                    raise RuntimeError("İşlem sürerken yedek geri yüklenemez.")
                rescue = sqlite3.connect(":memory:")
                rescue_ready = False
                try:
                    self.conn.backup(rescue)
                    rescue_ready = True
                    source.backup(self.conn)
                    if self.conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                        raise sqlite3.DatabaseError("Geri yükleme doğrulanamadı.")
                    self.conn.execute("PRAGMA foreign_keys=ON")
                    self.conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_recent ON sessions(start DESC,id DESC)")
                    if clear_timer_state:
                        # Clearing a foreign checkpoint is part of the restore.
                        # If it fails, recover the original complete database.
                        self.save_timer_state(None)
                except BaseException:
                    # A failed first copy leaves an empty/partial target. It is
                    # never a recovery source and must not replace live data.
                    if rescue_ready:
                        rescue.backup(self.conn)
                    raise
                finally:
                    rescue.close()
        finally:
            source.close()

    @classmethod
    def _check_schema(cls, connection: sqlite3.Connection) -> None:
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not cls.REQUIRED_TABLES <= tables:
            raise ValueError("Dosya tam bir Challenge 30 veri dosyası değil.")
        keys = {"settings": ("key",), "daily_goals": ("challenge_id", "work_date"),
                "session_allocations": ("session_id", "work_date"), "notes": ("challenge_id", "work_date"),
                "closures": ("work_date",)}
        for table, columns in cls.REQUIRED_COLUMNS.items():
            info = connection.execute(f"PRAGMA table_info({table})").fetchall()
            actual = {r[1] for r in info}
            if not columns <= actual:
                raise ValueError("Veri dosyasının tablo yapısı uygulamayla uyumlu değil.")
            primary = tuple(r[1] for r in sorted(info, key=lambda row: row[5]) if r[5])
            if primary != keys.get(table, ("id",)):
                raise ValueError("Veri dosyasının kayıt anahtarları uygulamayla uyumlu değil.")
        references = {"periods": {("challenge_id", "challenges", "id")},
                      "goal_versions": {("period_id", "periods", "id")},
                      "daily_goals": {("challenge_id", "challenges", "id"), ("period_id", "periods", "id")},
                      "challenge_archives": {("challenge_id", "challenges", "id")},
                      "sessions": {("challenge_id", "challenges", "id")},
                      "session_allocations": {("session_id", "sessions", "id")},
                      "manual_entries": {("challenge_id", "challenges", "id")},
                      "notes": {("challenge_id", "challenges", "id")}}
        for table, expected in references.items():
            foreign = connection.execute(f"PRAGMA foreign_key_list({table})").fetchall()
            if not expected <= {(r[3], r[2], r[4]) for r in foreign}:
                raise ValueError("Veri dosyasının kayıt ilişkileri uygulamayla uyumlu değil.")
            if table == "session_allocations" and not any(r[3] == "session_id" and r[6] == "CASCADE" for r in foreign):
                raise ValueError("Veri dosyasının oturum silme ilişkisi eksik.")

    @staticmethod
    def _validate_setting(key: str, value: Any) -> None:
        """Validate recognized preferences without discarding future/custom keys."""
        if key == "cutoff":
            if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
                raise ValueError("Gün sonu saati SS:DD biçiminde ve 00:00–23:59 arasında olmalı.")
        elif key in {"notifications", "target_notifications", "end_notifications", "startup", "seeded"}:
            if not isinstance(value, bool):
                raise ValueError(f"{key} ayarı doğru veya yanlış olmalı.")
        elif key == "backup_directory":
            if value is not None and (not isinstance(value, str) or "\x00" in value):
                raise ValueError("Yedek dizini geçerli bir metin yolu olmalı.")
        elif key == "logical_day_cursor":
            if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise ValueError("Çalışma günü tarihi YYYY-AA-GG biçiminde olmalı.")
            as_date(value)
        elif key == "timer_state" and value is not None and not isinstance(value, dict):
            raise ValueError("Zamanlayıcı durumu geçerli bir kayıt olmalı.")

    @classmethod
    def _check_settings(cls, connection: sqlite3.Connection) -> None:
        def invalid_constant(value: str) -> None:
            raise ValueError(f"Ayar kaydında sonlu olmayan sayı var: {value}.")
        def finite_float(value: str) -> float:
            result = float(value)
            if not math.isfinite(result):
                raise ValueError("Ayar kaydında sonlu olmayan sayı var.")
            return result
        for key, encoded in connection.execute("SELECT key,value FROM settings"):
            try:
                value = json.loads(encoded, parse_constant=invalid_constant, parse_float=finite_float)
                cls._validate_setting(key, value)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Veri dosyasında geçersiz {key} ayarı var: {exc}") from exc

    @classmethod
    def _check_domain(cls, connection: sqlite3.Connection) -> None:
        """Reject unreadable/inconsistent records before touching original data.

        Historical goals may differ from a period's latest program. Early
        restarts also retain later goal versions and may leave an empty archive
        interval, so validation does not reinterpret those historical values.
        """
        def rows(table: str):
            cursor = connection.execute(f"SELECT * FROM {table}")
            names = [column[0] for column in cursor.description]
            for row in cursor:
                yield dict(zip(names, row))

        def stored_date(value: Any) -> date:
            if not isinstance(value, str):
                raise ValueError("Tarih metin olmalı.")
            result = as_date(value)
            if result.isoformat() != value:
                raise ValueError("Tarih YYYY-AA-GG biçiminde olmalı.")
            return result

        def stored_time(value: Any) -> datetime:
            if not isinstance(value, str):
                raise ValueError("Oturum tarihi metin olmalı.")
            return as_datetime(value)

        def number(value: Any, *, zero: bool = False) -> float:
            if not isinstance(value, (int, float)):
                raise ValueError("Miktar sayısal olmalı.")
            return _amount(value, allow_zero=zero)

        def unit(value: Any) -> None:
            if value not in cls.UNITS:
                raise ValueError("Geçersiz hedef birimi.")

        def flag(value: Any) -> None:
            if value not in (0, 1):
                raise ValueError("Durum sıfır veya bir olmalı.")

        def finite_json(encoded: Any):
            def constant(value: str):
                raise ValueError(f"Sonlu olmayan JSON sayısı: {value}.")
            def floating(value: str):
                result = float(value)
                if not math.isfinite(result):
                    raise ValueError("JSON sayısı sonlu olmalı.")
                return result
            return json.loads(encoded, parse_constant=constant, parse_float=floating)

        def weekdays(encoded: Any) -> None:
            values = finite_json(encoded)
            if not isinstance(values, list):
                raise ValueError("Çalışma programı gün listesi olmalı.")
            _weekdays(values)

        def validate(table: str, action) -> None:
            for row in rows(table):
                try:
                    action(row)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError(f"Veri dosyasında geçersiz {table} kaydı var: {exc}") from exc

        def challenge(row):
            if not isinstance(row["name"], str) or not row["name"].strip():
                raise ValueError("Hedef adı boş olamaz.")
            unit(row["unit"]); number(row["target"]); flag(row["archived"])
            stored_time(row["created_at"])
            if row["archive_date"] is not None:
                stored_date(row["archive_date"])
        validate("challenges", challenge)

        periods = {}
        def period(row):
            start, end = stored_date(row["start_date"]), stored_date(row["end_date"])
            if not 0 <= (end-start).days <= 29:
                raise ValueError("Dönem bir ile otuz takvim günü arasında olmalı.")
            weekdays(row["weekdays"])
            periods[row["id"]] = (row["challenge_id"], start, end)
        validate("periods", period)

        def version(row):
            stored_date(row["effective_date"]); number(row["target"])
            unit(row["unit"]); weekdays(row["weekdays"])
        validate("goal_versions", version)

        goal_counts = {}
        def goal(row):
            day = stored_date(row["work_date"])
            number(row["target"]); unit(row["unit"]); flag(row["rest"])
            if row["period_id"] not in periods:
                raise ValueError("Günlük hedefin dönemi eksik.")
            cid, start, end = periods[row["period_id"]]
            if row["challenge_id"] != cid or not start <= day <= end:
                raise ValueError("Günlük hedef kendi dönemiyle uyuşmuyor.")
            goal_counts[row["period_id"]] = goal_counts.get(row["period_id"], 0) + 1
        validate("daily_goals", goal)
        if any(goal_counts.get(pid, 0) != (end-start).days+1 for pid, (_, start, end) in periods.items()):
            raise ValueError("Veri dosyasında dönemin günlük hedefleri eksik.")

        def archive(row):
            stored_date(row["start_date"])
            if row["end_date"] is not None:
                stored_date(row["end_date"])
        validate("challenge_archives", archive)

        def session(row):
            start, end = stored_time(row["start"]), stored_time(row["end"])
            if end < start:
                raise ValueError("Oturum bitişi başlangıçtan önce olamaz.")
            number(row["seconds"], zero=True); stored_time(row["created_at"])
        validate("sessions", session)
        def allocation(row):
            stored_date(row["work_date"]); number(row["amount"], zero=True)
        validate("session_allocations", allocation)
        # Legacy empty sessions remain readable, including records with no
        # allocations. Positive work must retain its complete measured total.
        for seconds, allocated, count in connection.execute(
                "SELECT s.seconds,COALESCE(SUM(a.amount),0),COUNT(a.session_id) FROM sessions s "
                "LEFT JOIN session_allocations a ON a.session_id=s.id GROUP BY s.id"):
            if (not math.isfinite(allocated) or (seconds > 0 and count == 0)
                    or (seconds == 0 and allocated != 0)
                    or not math.isclose(seconds, allocated, rel_tol=1e-9, abs_tol=0)):
                raise ValueError("Veri dosyasında oturumun günlük süreleri toplamıyla uyuşmuyor.")

        def entry(row):
            stored_date(row["work_date"]); number(row["amount"])
            unit(row["unit"]); stored_time(row["created_at"])
        validate("manual_entries", entry)
        validate("notes", lambda row: stored_date(row["work_date"]))
        def closure(row):
            stored_date(row["work_date"]); stored_time(row["closed_at"])
            if row["reopened_at"] is not None:
                stored_time(row["reopened_at"])
            if not isinstance(finite_json(row["summary"]), list):
                raise ValueError("Gün özeti liste olmalı.")
        validate("closures", closure)
        def event(row):
            stored_date(row["work_date"]); stored_time(row["closed_at"])
        validate("closure_events", event)

    @classmethod
    def _check_database(cls, connection: sqlite3.Connection, *, allow_empty: bool = False) -> None:
        if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Veri dosyası bütünlük kontrolünü geçemedi.")
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version == 0 and allow_empty:
            if not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone():
                return  # Interrupted first-run seeding can retry the empty schema.
        if version != cls.SCHEMA_VERSION:
            raise ValueError("Veri dosyası sürümü bu uygulamayla uyumlu değil.")
        cls._check_schema(connection)
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise ValueError("Veri dosyasında ilişkili kayıtlar eksik; özgün veriler korundu.")
        cls._check_settings(connection)
        cls._check_domain(connection)

    @staticmethod
    def _file_fingerprint(path: Path) -> tuple[int, str] | None:
        if not path.is_file():
            return None
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
                size += len(block)
        return size, digest.hexdigest()

    @classmethod
    @contextmanager
    def _isolated_file_set(cls, path: str | Path) -> Iterator[Path]:
        """Copy WAL and rollback journals without opening original SQLite files.

        Matching before/copy/after hashes catch a writer changing files during
        capture. This is a bounded preflight, not a lock against outside writers
        changing the source after capture. Only SQLite's scratch copy is opened.
        """
        source = Path(path).resolve()
        if not source.is_file():
            raise ValueError("Veri dosyası bulunamadı.")
        with tempfile.TemporaryDirectory(prefix="challenge30-validation-") as directory:
            snapshot = Path(directory) / source.name
            for attempt in range(3):
                originals = [source, Path(str(source) + "-wal"), Path(str(source) + "-journal")]
                before = [cls._file_fingerprint(item) for item in originals]
                for original, fingerprint in zip(originals, before):
                    copied = Path(str(snapshot) + str(original)[len(str(source)):])
                    if fingerprint is None:
                        copied.unlink(missing_ok=True)
                    else:
                        shutil.copyfile(original, copied)
                after = [cls._file_fingerprint(item) for item in originals]
                copied = [cls._file_fingerprint(Path(str(snapshot) + str(item)[len(str(source)):]))
                          for item in originals]
                if before == after == copied:
                    yield snapshot
                    return
            raise ValueError("Veri dosyası doğrulama sırasında değişti. Diğer uygulamayı kapatıp yeniden deneyin.")

    @classmethod
    def _validated_backup(cls, path: str | Path) -> sqlite3.Connection:
        backup_path = Path(path).resolve()
        if not backup_path.is_file():
            raise ValueError("Yedek veri dosyası bulunamadı.")
        connection = None
        try:
            # mode=ro on the original could still rebuild its shared WAL index.
            # Validate the complete isolated file set and return a stable snapshot
            # so restoration never rereads a source another writer can change.
            with cls._isolated_file_set(backup_path) as snapshot:
                with closing(sqlite3.connect(snapshot)) as isolated:
                    cls._check_database(isolated)
                    connection = sqlite3.connect(":memory:")
                    isolated.backup(connection)
            connection.execute("PRAGMA query_only=ON")
            return connection
        except (OSError, sqlite3.DatabaseError, ValueError) as exc:
            if connection is not None:
                connection.close()
            if isinstance(exc, ValueError):
                raise
            raise ValueError("Yedek açılamadı veya bozuk; özgün veriler korundu.") from exc

    @classmethod
    def recover_database(cls, database_path: str | Path, backup_path: str | Path,
                         recovery_directory: str | Path | None = None) -> Path:
        """Recover a failed startup only after the user explicitly selects a backup.

        Call with no live Repository for the destination. The failed database and
        SQLite sidecars/journal are preserved byte-for-byte before replacement.
        The returned folder contains those original files for later recovery.
        """
        destination = Path(database_path).resolve()
        backup = Path(backup_path).resolve()
        if destination == backup:
            raise ValueError("Özgün veri dosyası yedek olarak seçilemez.")
        if not destination.is_file():
            raise ValueError("Kurtarılacak özgün veri dosyası bulunamadı.")
        source = cls._validated_backup(backup)
        identity = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8]
        rescue = Path(recovery_directory) if recovery_directory else destination.parent / "kurtarma" / identity
        rescue = rescue.resolve()
        candidate = destination.parent / (destination.name + ".recovery-" + uuid.uuid4().hex)
        saved: list[tuple[Path, Path]] = []
        replaced = False
        try:
            temporary = sqlite3.connect(candidate)
            try:
                source.backup(temporary)
                temporary.execute("PRAGMA journal_mode=DELETE")
                if temporary.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Hazırlanan kurtarma dosyası doğrulanamadı.")
            finally:
                temporary.close()
            rescue.mkdir(parents=True, exist_ok=False)
            for suffix in ("", "-wal", "-shm", "-journal"):
                original = Path(str(destination) + suffix)
                if original.is_file():
                    preserved = rescue / original.name
                    shutil.copy2(original, preserved)
                    saved.append((original, preserved))
            # All old WAL frames must leave the destination before the clean copy
            # appears there; their original bytes remain in the rescue folder.
            for original, _ in saved:
                if original != destination:
                    original.unlink()
            os.replace(candidate, destination)
            replaced = True
            verification = cls._validated_backup(destination)
            verification.close()
            return rescue
        except BaseException:
            # Replace failure or post-write verification restores the original set.
            for original, preserved in saved:
                if original == destination:
                    if replaced:
                        shutil.copy2(preserved, candidate)
                        os.replace(candidate, destination)
                else:
                    shutil.copy2(preserved, original)
            raise
        finally:
            source.close()
            if candidate.exists():
                candidate.unlink()
