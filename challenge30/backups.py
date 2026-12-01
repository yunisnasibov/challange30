"""SQLite online backups, verified restore and Turkish UTF-8 CSV export."""
from __future__ import annotations

import csv
import os
from contextlib import closing
from datetime import date, datetime
from pathlib import Path
import re
import sqlite3
import tempfile

from .reports import StatsService, _date, _days, is_complete
from .database import Repository


class BackupService:
    AUTO_PATTERN = re.compile(r"^otomatik-(\d{4}-\d{2}-\d{2})\.sqlite3$")

    def __init__(self, repo, directory: str | Path | None = None):
        self.repo = repo
        self._directory = Path(directory).expanduser() if directory is not None else None

    @property
    def directory(self) -> Path:
        configured = self.repo.get_setting("backup_directory", None)
        return (self._directory or (Path(configured).expanduser() if configured else
                Path(self.repo.path).parent / "yedekler"))

    @staticmethod
    def verify(path: str | Path) -> None:
        # Daily copies must satisfy precisely the same read-only version,
        # complete schema, integrity and relationship checks as restoration.
        # Merely recognizing a few table names could suppress a usable backup.
        with closing(Repository._validated_backup(path)):
            pass

    def _backup(self, destination: str | Path) -> Path:
        destination = Path(destination).expanduser().resolve()
        if destination == Path(self.repo.path).resolve():
            raise ValueError("Yedek, kullanılan veritabanının üzerine yazılamaz.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temp_name = tempfile.mkstemp(prefix=".challenge30-", suffix=".tmp", dir=destination.parent)
        os.close(descriptor)
        temp_path = Path(temp_name)
        try:
            with self.repo.lock:
                with closing(sqlite3.connect(temp_path)) as target:
                    self.repo.conn.backup(target)
                    target.execute("PRAGMA journal_mode=DELETE")
            self.verify(temp_path)
            temp_path.replace(destination)
        finally:
            temp_path.unlink(missing_ok=True)
        return destination

    def ensure_daily(self, today: date | str | None = None) -> Path | None:
        today = _date(today) if today is not None else date.today()
        directory = self.directory.resolve()
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / f"otomatik-{today.isoformat()}.sqlite3"
        if destination.exists():
            try:
                self.verify(destination)
            except ValueError:
                # Preserve an invalid copy for diagnosis while creating a valid daily copy.
                damaged = directory / f"hasarlı-{today.isoformat()}-{datetime.now():%H%M%S%f}.sqlite3"
                destination.replace(damaged)
            else:
                self._prune(directory)
                return None
        result = self._backup(destination)
        self._prune(directory)
        return result

    def _prune(self, directory: Path) -> None:
        automatic = sorted((p for p in directory.iterdir()
                            if p.is_file() and self.AUTO_PATTERN.match(p.name)),
                           key=lambda p: p.name, reverse=True)
        for old in automatic[30:]:
            old.unlink()

    def manual_backup(self, destination: str | Path | None = None) -> Path:
        if destination is None:
            destination = self.directory / f"manuel-{datetime.now():%Y-%m-%d-%H%M%S%f}.sqlite3"
        return self._backup(destination)

    def restore(self, path: str | Path) -> None:
        """Caller obtains confirmation and stops the timer before calling this method."""
        source = Path(path).expanduser().resolve()
        if source == Path(self.repo.path).resolve():
            raise ValueError("Kullanılan veritabanı kendisinden geri yüklenemez.")
        self.verify(source)
        rescue = self.directory / f"kurtarma-{datetime.now():%Y-%m-%d-%H%M%S%f}.sqlite3"
        self._backup(rescue)
        # A backup may hold a timer checkpoint from another machine or date. Never
        # reactivate that interrupted timer when the restored application restarts.
        # Include the clear in the protected restore so any write failure restores
        # the original database instead of leaving a partially applied restore.
        self.repo.restore_from(source, clear_timer_state=True)

    def export_csv(self, path: str | Path, start: date | str | None = None,
                   end: date | str | None = None) -> Path:
        stats = StatsService(self.repo)
        end = _date(end) if end is not None else stats._today()
        start = _date(start) if start is not None else stats._first_day() or end
        if start > end:
            raise ValueError("Başlangıç tarihi bitiş tarihinden sonra olamaz.")
        destination = Path(path).expanduser().resolve()
        if destination == Path(self.repo.path).resolve():
            raise ValueError("CSV dosyası kullanılan veritabanının üzerine yazılamaz.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        units = {"seconds": "Saniye", "pages": "Sayfa", "items": "Adet", "check": "Tamamlama"}
        descriptor, temp_name = tempfile.mkstemp(prefix=".csv-", suffix=".tmp", dir=destination.parent)
        os.close(descriptor)
        temp_path = Path(temp_name)
        try:
            # BOM keeps Turkish characters readable in Windows Excel; the content is UTF-8.
            with temp_path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.writer(stream, delimiter=";")
                writer.writerow(["Tarih", "Çalışma", "Birim", "Hedef", "Gerçekleşen",
                                 "Tamamlanma (%)", "Gerçek Süre (saniye)", "Ek Süre (saniye)",
                                 "Dinlenme Günü", "Not", "İlerleme (saniye)",
                                 "İlerleme (sayfa)", "İlerleme (adet)", "İlerleme (tamamlama)"])
                for work_date in _days(start, end):
                    for detail in stats.day(work_date)["details"]:
                        completion = detail["completion"]
                        # Limited CSV precision must not label a real shortfall as 100.
                        completion_text = ("" if completion is None else
                                           100.0 if is_complete(completion) else
                                           min(round(completion, 4), 99.9999))
                        writer.writerow([work_date.isoformat(), detail["name"], units.get(detail["unit"], detail["unit"]),
                                         detail["target"], detail["actual"],
                                         completion_text,
                                         detail["actual_seconds"], detail["extra_seconds"],
                                         "Evet" if detail["rest"] else "Hayır",
                                         self.repo.get_note(detail["challenge_id"], work_date),
                                         *[detail["actual_by_unit"].get(unit, 0.0)
                                           for unit in ("seconds", "pages", "items", "check")]])
            temp_path.replace(destination)
        finally:
            temp_path.unlink(missing_ok=True)
        return destination
