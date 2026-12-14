"""Google Drive (ya da herhangi bir ortak klasör) üzerinden iki bilgisayar arasında senkron.

Tasarım
-------
Her bilgisayar ortak klasöre yalnız **kendi** dosyalarını yazar, böylece Drive'da
iki cihazın aynı dosyayı aynı anda değiştirmesi (çakışan kopya) hiç olmaz::

    <Drive>/Challenge30 Senkron/cihazlar/<cihaz>.sqlite3   verilerin tam kopyası
    <Drive>/Challenge30 Senkron/cihazlar/<cihaz>.json      nesil, nabız, zamanlayıcı

Her gönderimde bir **nesil** numarası verilir (bilinen en büyük + 1) ve verinin hangi
nesil üzerine kurulduğu (``base``) yazılır. Bir bilgisayar daha yeni bir nesil görünce:

* kendinde gönderilmemiş değişiklik yoksa ve karşı taraf onun son gönderimini görmüşse
  o kopyayı olduğu gibi alır (öncesinin yedeği alınır);
* yoksa iki taraf ayrı ayrı değişmiştir: yeni kopya alınır, bu bilgisayarda o arada
  kaydedilen çalışma süreleri, elle girilen ilerlemeler, haftalık hedef günleri ve yeni
  görevler üzerine eklenir (aynı kayıt iki kez sayılmaz), sonuç hemen gönderilir.

Cihaza özel ayarlar (açılışta başlatma, yedek klasörü...) karşıdan gelen kopyayla
değişmez. Zamanlayıcı tek bir bilgisayarda çalışır: kaydında hangi cihaza ait olduğu
yazar; diğer cihaz "Buraya al" isteğini durum dosyasına yazar, sahibi zamanlayıcıyı
durdurup gönderir.

Bu modül Qt kullanmaz; arayüz :meth:`SyncEngine.poll` ve diğerlerini bir zamanlayıcıdan çağırır.
"""
from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import sqlite3
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from .database import EXTRA_TABLES

LOGGER = logging.getLogger(__name__)

FOLDER_NAME = "Challenge30 Senkron"
DEVICES = "cihazlar"
STATE_FILE = "senkron.json"
# Bu bilgisayara özel ayarlar: karşıdan gelen kopya bunları değiştirmez.
LOCAL_KEYS = ("startup", "backup_directory", "tray_hint_shown")
ONLINE_SECONDS = 180           # nabzı bundan yeni olan cihaz "açık" sayılır
HEARTBEAT_SECONDS = 60
RUNNING_PUBLISH_SECONDS = 60   # zamanlayıcı çalışırken en fazla dakikada bir gönderim
KEEP_BACKUPS = 10


def platform_label() -> str:
    if sys.platform == "darwin":
        return "Mac"
    return "Windows" if os.name == "nt" else "Linux"


def drive_candidates() -> list[Path]:
    """Bu bilgisayarda Google Drive'ın "Drive'ım" klasörü olabilecek yerler (var olanlar)."""
    names = ("My Drive", "Drive'ım", "Drive’ım", "Mi unidad", "Meine Ablage")
    found: list[Path] = []
    if os.name == "nt":
        roots = [Path(f"{letter}:/") for letter in "GHIJKLMNOPQRSTUVWXYZDEF"]
        roots.append(Path.home())
        for root in roots:
            for name in names:
                path = root / name
                try:
                    if path.is_dir():
                        found.append(path)
                except OSError:
                    continue
    elif sys.platform == "darwin":
        storage = Path.home() / "Library" / "CloudStorage"
        try:
            accounts = sorted(storage.glob("GoogleDrive-*"))
        except OSError:
            accounts = []
        for account in accounts:
            for name in names:
                if (account / name).is_dir():
                    found.append(account / name)
        for name in names:
            legacy = Path.home() / "Google Drive" / name
            if legacy.is_dir():
                found.append(legacy)
    return found


def _read_json(path: Path) -> dict | None:
    try:
        with open(path, encoding="utf-8") as handle:
            value = json.load(handle)
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def _write_json(path: Path, value: dict) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=1)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _parse(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


class SyncEngine:
    """Bir veri dosyasını ortak klasördeki diğer bilgisayarlarla eşit tutar."""

    def __init__(self, repo: Any, data_dir: Path, version: str,
                 now: Callable[[], datetime] | None = None) -> None:
        self.repo = repo
        self.data_dir = Path(data_dir)
        self.version = version
        self.now = now or datetime.now
        self.state_path = self.data_dir / STATE_FILE
        state = _read_json(self.state_path) or {}
        if not state.get("device_id"):
            state["device_id"] = uuid.uuid4().hex[:12]
        state.setdefault("name", f"{platform_label()} · {platform.node() or 'bilgisayar'}")
        state.setdefault("platform", platform_label())
        state.setdefault("gen", 0)
        state.setdefault("own_gen", 0)
        state.setdefault("handled_takeover", "")
        self.state = state
        # Kapanış temiz değilse son değişiklikler gönderilmemiş olabilir.
        self._dirty_on_start = not state.get("clean_exit", True)
        self.state["clean_exit"] = False
        self._save_state()
        repo.device_id = self.device_id
        self._baseline = self._changes()
        self._last_publish: datetime | None = None
        self._last_heartbeat: datetime | None = None
        self._request: dict | None = None
        self.last_error = ""
        self.last_event = ""

    # ---- yerel durum ------------------------------------------------------------------
    @property
    def device_id(self) -> str:
        return self.state["device_id"]

    @property
    def folder(self) -> Path | None:
        value = self.state.get("folder")
        return Path(value) if value else None

    @property
    def enabled(self) -> bool:
        return bool(self.state.get("enabled") and self.folder)

    @property
    def gen(self) -> int:
        return int(self.state.get("gen") or 0)

    def _save_state(self) -> None:
        try:
            _write_json(self.state_path, self.state)
        except OSError:
            LOGGER.exception("Senkron durumu yazılamadı")

    def _changes(self) -> int:
        try:
            return int(self.repo.conn.total_changes)
        except Exception:
            return 0

    def dirty(self) -> bool:
        """Bu bilgisayarda henüz gönderilmemiş değişiklik var mı."""
        return self._dirty_on_start or self._changes() != self._baseline

    def devices_dir(self) -> Path | None:
        return self.folder / DEVICES if self.folder else None

    # ---- karşı cihazlar ---------------------------------------------------------------
    def remote_states(self) -> list[dict]:
        folder = self.devices_dir()
        if folder is None or not folder.is_dir():
            return []
        result = []
        for path in folder.glob("*.json"):
            if path.name.startswith("."):
                continue
            state = _read_json(path)
            if not state or state.get("device_id") in (None, self.device_id):
                continue
            state["_snapshot"] = str(folder / f"{state['device_id']}.sqlite3")
            result.append(state)
        return result

    def online(self, state: dict) -> bool:
        beat = _parse(state.get("heartbeat"))
        return bool(beat and self.now() - beat <= timedelta(seconds=ONLINE_SECONDS))

    def newest_remote(self) -> dict | None:
        states = [s for s in self.remote_states() if int(s.get("gen") or 0) > 0 and Path(s["_snapshot"]).is_file()]
        return max(states, key=lambda s: (int(s.get("gen") or 0), s.get("device_id", "")), default=None)

    def remote_timer(self) -> dict | None:
        """Başka bir bilgisayarda şu an çalışan zamanlayıcı (açık cihazlarda)."""
        for state in self.remote_states():
            timer = state.get("timer") or {}
            if timer.get("state") == "running" and self.online(state):
                return {**timer, "device_id": state["device_id"], "name": state.get("platform") or state.get("name")}
        return None

    # ---- bağlanma ---------------------------------------------------------------------
    def connect(self, folder: Path) -> None:
        """Ortak klasörü seç ve senkronu aç (Drive'ım içinde 'Challenge30 Senkron' kullanılır)."""
        folder = Path(folder)
        if folder.name != FOLDER_NAME:
            folder = folder / FOLDER_NAME
        (folder / DEVICES).mkdir(parents=True, exist_ok=True)
        self.state.update({"folder": str(folder), "enabled": True})
        self._save_state()

    def disconnect(self) -> None:
        self.state["enabled"] = False
        self._save_state()

    def has_remote_data(self) -> bool:
        return self.newest_remote() is not None

    # ---- gönderme ---------------------------------------------------------------------
    def publish(self, timer: dict | None = None) -> int:
        """Verinin tam kopyasını ve durum dosyasını ortak klasöre yazar; yeni nesli döndürür."""
        folder = self.devices_dir()
        assert folder is not None
        folder.mkdir(parents=True, exist_ok=True)
        known = max([self.gen] + [int(s.get("gen") or 0) for s in self.remote_states()])
        generation = known + 1
        target = folder / f"{self.device_id}.sqlite3"
        temporary = folder / f".{self.device_id}.{uuid.uuid4().hex[:8]}.tmp"
        with self.repo.lock:
            if self.repo.conn.in_transaction:
                raise RuntimeError("İşlem sürerken gönderilemez.")
            copy = sqlite3.connect(temporary)
            try:
                self.repo.conn.backup(copy)
                copy.execute("PRAGMA journal_mode=DELETE")
                # Kopyanın içine nesli yaz: Drive durum dosyasını kopyadan önce getirirse anlaşılır.
                copy.execute("CREATE TABLE IF NOT EXISTS sync_meta(key TEXT PRIMARY KEY, value TEXT)")
                copy.execute("INSERT OR REPLACE INTO sync_meta VALUES('gen',?)", (str(generation),))
                copy.commit()
            finally:
                copy.close()
            baseline = self._changes()
        os.replace(temporary, target)
        base = self.gen
        now = self.now()
        self.state.update({"gen": generation, "own_gen": generation, "base_gen": base,
                           "published_at": now.isoformat(timespec="seconds")})
        self._baseline = baseline
        self._dirty_on_start = False
        self._last_publish = now
        self._write_device_state(timer)
        self._save_state()
        self.last_event = f"Gönderildi · {now:%H:%M}"
        return generation

    def _write_device_state(self, timer: dict | None = None) -> None:
        folder = self.devices_dir()
        if folder is None:
            return
        now = self.now()
        record = {"device_id": self.device_id, "name": self.state.get("name"), "platform": self.state.get("platform"),
                  "app_version": self.version, "gen": self.gen, "base_gen": self.state.get("base_gen", 0),
                  "published_at": self.state.get("published_at"), "heartbeat": now.isoformat(timespec="seconds"),
                  "timer": timer or {"state": "idle"}}
        if self._request:
            record["takeover"] = self._request
        if self.state.get("released_at"):
            record["released_at"] = self.state["released_at"]
        _write_json(folder / f"{self.device_id}.json", record)
        self._last_heartbeat = now

    def heartbeat(self, timer: dict | None = None) -> None:
        if self.enabled:
            try:
                self._write_device_state(timer)
            except OSError as exc:
                self.last_error = str(exc)

    # ---- alma ---------------------------------------------------------------------------
    def _backup_current(self) -> Path:
        folder = self.data_dir / "yedekler" / "senkron"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"almadan-once-{self.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}.sqlite3"
        with self.repo.lock:
            copy = sqlite3.connect(path)
            try:
                self.repo.conn.backup(copy)
            finally:
                copy.close()
        old = sorted(folder.glob("almadan-once-*.sqlite3"))
        for stale in old[:-KEEP_BACKUPS]:
            try:
                stale.unlink()
            except OSError:
                pass
        return path

    @staticmethod
    def _snapshot_gen(path: Path) -> int:
        try:
            with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
                row = connection.execute("SELECT value FROM sync_meta WHERE key='gen'").fetchone()
            return int(row[0]) if row else -1
        except (sqlite3.Error, ValueError):
            return -1

    def _local_values(self) -> dict:
        return {key: self.repo.get_setting(key) for key in LOCAL_KEYS}

    def adopt(self, remote: dict, *, merge: bool = False) -> dict:
        """Karşı cihazın kopyasını al. ``merge``: bu bilgisayarda o arada kaydedilenleri ekle."""
        incoming = self.data_dir / "senkron-gelen.sqlite3"
        shutil.copyfile(remote["_snapshot"], incoming)
        if self._snapshot_gen(incoming) != int(remote.get("gen") or 0):
            # Durum dosyası geldi ama kopyanın yenisi henüz inmedi: sonraki turda tekrar denenir.
            incoming.unlink(missing_ok=True)
            return None
        since = _parse(self.state.get("adopted_at")) or datetime(1970, 1, 1)
        mine = self._export_since(since) if merge else None
        backup = self._backup_current()
        local = self._local_values()
        try:
            self.repo.restore_from(incoming)
        finally:
            try:
                incoming.unlink()
            except OSError:
                pass
        with self.repo.transaction():
            for key, value in local.items():
                if value is None:
                    self.repo.conn.execute("DELETE FROM settings WHERE key=?", (key,))
                else:
                    self.repo.set_setting(key, value)
        self.repo.conn.execute("DROP TABLE IF EXISTS sync_meta")
        self.repo.conn.executescript(EXTRA_TABLES)
        added = self._import(mine) if mine else {}
        now = self.now()
        self.state.update({"gen": int(remote.get("gen") or 0), "adopted_at": now.isoformat(timespec="seconds"),
                           "adopted_from": remote.get("device_id")})
        self._baseline = self._changes()
        self._dirty_on_start = False
        self._save_state()
        self.last_event = f"{remote.get('platform') or 'Diğer bilgisayar'}'dan alındı · {now:%H:%M}"
        result = {"backup": str(backup), "from": remote.get("platform") or remote.get("name"), "added": added}
        if added and any(added.values()):
            self._dirty_on_start = True                      # birleştirilen sonuç hemen gönderilir
        return result

    def _export_since(self, since: datetime) -> dict:
        """Bu bilgisayarda ``since`` sonrası kaydedilen, kaybolmaması gereken satırlar."""
        stamp = since.isoformat()
        conn = self.repo.conn
        with self.repo.lock:
            sessions = [dict(r) for r in conn.execute("SELECT * FROM sessions WHERE seconds>0 AND (created_at>? OR end>?)",
                                                      (stamp, stamp))]
            allocations = {}
            for row in sessions:
                allocations[row["id"]] = [dict(r) for r in conn.execute(
                    "SELECT * FROM session_allocations WHERE session_id=?", (row["id"],))]
            entries = [dict(r) for r in conn.execute("SELECT * FROM manual_entries WHERE created_at>?", (stamp,))]
            habit_days = [dict(r) for r in conn.execute("SELECT * FROM habit_days WHERE created_at>?", (stamp,))]
            tasks = [dict(r) for r in conn.execute("SELECT * FROM tasks WHERE created_at>? OR updated_at>?", (stamp, stamp))]
        return {"sessions": sessions, "allocations": allocations, "entries": entries,
                "habit_days": habit_days, "tasks": tasks}

    def _import(self, rows: dict) -> dict:
        """Dışa alınan satırları yeni kopyaya ekler; aynı çalışma iki kez sayılmaz."""
        conn = self.repo.conn
        added = {"sessions": 0, "entries": 0, "habit_days": 0, "tasks": 0}
        with self.repo.transaction():
            challenges = {r[0] for r in conn.execute("SELECT id FROM challenges")}
            for row in rows["sessions"]:
                if row["challenge_id"] not in challenges:
                    continue
                if conn.execute("SELECT 1 FROM sessions WHERE id=?", (row["id"],)).fetchone():
                    continue
                # Aynı hedefte zamanı çakışan bir kayıt varsa bu çalışma zaten sayılmıştır.
                if conn.execute("SELECT 1 FROM sessions WHERE challenge_id=? AND start<? AND end>? LIMIT 1",
                                (row["challenge_id"], row["end"], row["start"])).fetchone():
                    continue
                conn.execute("INSERT INTO sessions(id,challenge_id,start,end,seconds,note,created_at) VALUES(?,?,?,?,?,?,?)",
                             (row["id"], row["challenge_id"], row["start"], row["end"], row["seconds"], row["note"],
                              row["created_at"]))
                conn.executemany("INSERT INTO session_allocations(session_id,work_date,amount) VALUES(?,?,?)",
                                 [(a["session_id"], a["work_date"], a["amount"]) for a in rows["allocations"].get(row["id"], [])])
                added["sessions"] += 1
            for row in rows["entries"]:
                if row["challenge_id"] not in challenges:
                    continue
                if conn.execute("SELECT 1 FROM manual_entries WHERE challenge_id=? AND work_date=? AND amount=? AND unit=? "
                                "AND note=? AND created_at=?", (row["challenge_id"], row["work_date"], row["amount"],
                                                                row["unit"], row["note"], row["created_at"])).fetchone():
                    continue
                conn.execute("INSERT INTO manual_entries(challenge_id,work_date,amount,unit,note,created_at) VALUES(?,?,?,?,?,?)",
                             (row["challenge_id"], row["work_date"], row["amount"], row["unit"], row["note"], row["created_at"]))
                added["entries"] += 1
            habits = {r[0] for r in conn.execute("SELECT id FROM habits")}
            for row in rows["habit_days"]:
                if row["habit_id"] in habits:
                    added["habit_days"] += conn.execute(
                        "INSERT OR IGNORE INTO habit_days(habit_id,work_date,created_at) VALUES(?,?,?)",
                        (row["habit_id"], row["work_date"], row["created_at"])).rowcount
            for row in rows["tasks"]:
                columns = list(row)
                added["tasks"] += conn.execute(
                    f"INSERT OR IGNORE INTO tasks({','.join(columns)}) VALUES({','.join('?' * len(columns))})",
                    [row[c] for c in columns]).rowcount
        return added

    # ---- düzenli kontrol ----------------------------------------------------------------
    def poll(self, timer: dict | None = None, *, running: bool = False, force_publish: bool = False) -> dict:
        """Yeni kopya varsa al, kendi değişikliklerini gönder, nabız yaz.

        Dönen sözlük: ``adopted`` (alındıysa ayrıntı), ``published`` (nesil), ``takeover``
        (karşı cihaz zamanlayıcıyı istiyorsa onun durumu), ``error``.
        """
        result: dict[str, Any] = {"adopted": None, "published": None, "takeover": None, "error": ""}
        if not self.enabled:
            return result
        try:
            remote = self.newest_remote()
            if remote and int(remote.get("gen") or 0) > self.gen and not running:
                # Zamanlayıcı çalışırken veri değiştirilmez: durunca alınır (gerekirse birleştirilir).
                seen_mine = int(remote.get("base_gen") or 0) >= int(self.state.get("own_gen") or 0)
                result["adopted"] = self.adopt(remote, merge=self.dirty() or not seen_mine)
            now = self.now()
            # İlk bağlanan bilgisayar (Drive'da henüz kopya yok) değişiklik olmasa da gönderir.
            first = self.gen == 0 and remote is None and not self.remote_states()
            # Drive'da başka cihaz var ama kopyası henüz inmediyse bu bilgisayar hiç gönderilmemiş verisini
            # "en yeni" diye koymaz: önce karşıdakini bekler.
            waiting = self.gen == 0 and remote is None and bool(self.remote_states())
            if (self.dirty() or first) and not waiting and (force_publish or not running or self._last_publish is None
                                 or now - self._last_publish >= timedelta(seconds=RUNNING_PUBLISH_SECONDS)):
                result["published"] = self.publish(timer)
            elif self._last_heartbeat is None or now - self._last_heartbeat >= timedelta(seconds=HEARTBEAT_SECONDS):
                self._write_device_state(timer)
            handled = self.state.get("handled_takeover") or ""
            for state in self.remote_states():
                request = state.get("takeover") or {}
                if request.get("target") == self.device_id and str(request.get("at", "")) > handled:
                    result["takeover"] = {**request, "from": state.get("platform") or state.get("name"),
                                          "device_id": state.get("device_id")}
            self.last_error = ""
        except Exception as exc:          # Drive kapalı, dosya kilitli...: uygulama çalışmaya devam eder
            LOGGER.exception("Senkron adımı başarısız")
            self.last_error = str(exc)
            result["error"] = str(exc)
        return result

    # ---- zamanlayıcıyı devralma ---------------------------------------------------------
    def request_takeover(self, owner_device: str) -> None:
        self._request = {"target": owner_device, "at": self.now().isoformat(timespec="seconds")}
        self.heartbeat({"state": "idle"})

    def clear_request(self) -> None:
        self._request = None

    def takeover_done(self, owner_device: str) -> bool:
        """İstenen cihaz zamanlayıcıyı bıraktı mı (ve yeni kopyası geldi mi)."""
        for state in self.remote_states():
            if state.get("device_id") == owner_device:
                timer = state.get("timer") or {}
                released = str(state.get("released_at") or "") >= str((self._request or {}).get("at", "~"))
                return timer.get("state") != "running" and released
        return True

    def release(self, request: dict, timer: dict | None = None) -> None:
        """Karşı cihazın isteğiyle zamanlayıcı durduruldu: hemen gönder ve bildir."""
        self.state["handled_takeover"] = str(request.get("at", ""))
        self.state["released_at"] = self.now().isoformat(timespec="seconds")
        self.publish(timer or {"state": "idle"})

    def shutdown(self, timer: dict | None = None) -> None:
        """Kapanışta son değişiklikleri gönder ve temiz kapandığını not et."""
        if self.enabled:
            try:
                if self.dirty():
                    self.publish(timer or {"state": "idle"})
                else:
                    self._write_device_state({"state": "idle"})
            except Exception:
                LOGGER.exception("Kapanışta senkron gönderilemedi")
                return
        self.state["clean_exit"] = True
        self._save_state()
