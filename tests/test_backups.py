import csv
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
import sqlite3
import shutil

import pytest

from challenge30.backups import BackupService
from challenge30.database import Repository


@pytest.fixture
def repo(tmp_path):
    repository = Repository(tmp_path / "live.sqlite3")
    yield repository
    repository.close()


def challenge(repo):
    return repo.add_challenge("İngilizce", "seconds", 3600, date(2026, 1, 5), list(range(7)), "#55CABB")


def test_online_backup_contains_committed_wal_records_and_one_per_day(repo, tmp_path):
    cid = challenge(repo)
    repo.add_entry(cid, date(2026, 1, 5), 1200)
    repo.record_session(cid, datetime(2026, 1, 5, 12), datetime(2026, 1, 5, 12, 10), 600)
    service = BackupService(repo, tmp_path / "backups")
    first = service.ensure_daily(date(2026, 1, 5))
    assert first.is_file()
    assert service.ensure_daily(date(2026, 1, 5)) is None
    service.verify(first)
    copied = Repository(first)
    try:
        assert copied.progress(cid, date(2026, 1, 5)) == 1800
        assert len(copied.list_sessions()) == 1
    finally:
        copied.close()
    assert service.ensure_daily(date(2026, 1, 8)).is_file()


def test_retains_latest_thirty_automatic_copies_without_removing_manual(repo, tmp_path):
    challenge(repo)
    service = BackupService(repo, tmp_path / "backups")
    manual = service.manual_backup()
    for offset in range(35):
        service.ensure_daily(date(2026, 1, 1) + timedelta(days=offset))
    auto = sorted(service.directory.glob("otomatik-*.sqlite3"))
    assert len(auto) == 30
    assert auto[0].name == "otomatik-2026-01-06.sqlite3"
    assert auto[-1].name == "otomatik-2026-02-04.sqlite3"
    assert manual.is_file()


def test_configured_backup_directory_and_manual_destination(repo, tmp_path):
    challenge(repo)
    configured = tmp_path / "Türkçe yedek dizini"
    repo.set_setting("backup_directory", str(configured))
    service = BackupService(repo)
    assert service.ensure_daily(date(2026, 1, 5)).parent == configured
    manual = service.manual_backup(tmp_path / "özel" / "veriler.sqlite3")
    assert manual.is_file()
    service.verify(manual)
    with pytest.raises(ValueError, match="üzerine"):
        service.manual_backup(repo.path)


def test_restore_keeps_rescue_copy_and_reuses_existing_repository(repo, tmp_path):
    cid = challenge(repo)
    work_date = date(2026, 1, 5)
    repo.add_entry(cid, work_date, 1200)
    service = BackupService(repo, tmp_path / "backups")
    saved = service.manual_backup()
    repo.add_entry(cid, work_date, 900)
    repo.set_note(cid, work_date, "Geri yükleme öncesi yeni not")
    repo.save_timer_state({"state": "running", "challenge_id": cid})
    service.restore(saved)
    assert repo.progress(cid, work_date) == 1200
    assert repo.load_timer_state() is None
    rescue_paths = list(service.directory.glob("kurtarma-*.sqlite3"))
    assert len(rescue_paths) == 1
    rescue = Repository(rescue_paths[0])
    try:
        assert rescue.progress(cid, work_date) == 2100
        assert rescue.get_note(cid, work_date) == "Geri yükleme öncesi yeni not"
    finally:
        rescue.close()
    repo.add_entry(cid, work_date, 300)
    assert repo.progress(cid, work_date) == 1500


def test_invalid_restore_leaves_records_unchanged(repo, tmp_path):
    cid = challenge(repo)
    repo.add_entry(cid, date(2026, 1, 5), 1200)
    corrupt = tmp_path / "broken.sqlite3"
    corrupt.write_bytes(b"not a sqlite database")
    unrelated = tmp_path / "unrelated.sqlite3"
    with sqlite3.connect(unrelated) as connection:
        connection.execute("CREATE TABLE unrelated (id INTEGER)")
    service = BackupService(repo, tmp_path / "backups")
    for source in [corrupt, unrelated, tmp_path / "missing.sqlite3"]:
        with pytest.raises(ValueError):
            service.restore(source)
        assert repo.progress(cid, date(2026, 1, 5)) == 1200


@pytest.mark.parametrize("key,encoded", [
    ("cutoff", '"99:00"'), ("startup", '"false"'),
    ("logical_day_cursor", '"2026-02-30"'), ("custom_metadata", '{'),
    ("custom_metadata", '{"amount":1e400}'),
])
def test_invalid_backup_preferences_rejected_before_restore_or_recovery(repo, tmp_path, key, encoded):
    cid = challenge(repo)
    day = date(2026, 1, 5)
    repo.add_entry(cid, day, 1200)
    service = BackupService(repo, tmp_path / "backups")
    saved = service.manual_backup(tmp_path / "invalid-settings.sqlite3")
    with closing(sqlite3.connect(saved)) as connection:
        connection.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) "
                           "DO UPDATE SET value=excluded.value", (key, encoded))
        connection.commit()
    before = saved.read_bytes()
    with pytest.raises(ValueError, match="ayarı"):
        service.verify(saved)
    with pytest.raises(ValueError, match="ayarı"):
        service.restore(saved)
    assert repo.progress(cid, day) == 1200
    assert repo.get_setting("cutoff") == "04:00"
    assert list(service.directory.glob("kurtarma-*.sqlite3")) == []
    failed = tmp_path / "failed.sqlite3"
    failed.write_bytes(b"Original damaged file")
    sidecar = Path(str(failed) + "-wal")
    sidecar.write_bytes(b"Original pending WAL")
    with pytest.raises(ValueError, match="ayarı"):
        Repository.recover_database(failed, saved)
    assert failed.read_bytes() == b"Original damaged file"
    assert sidecar.read_bytes() == b"Original pending WAL"
    assert saved.read_bytes() == before


def test_backup_validation_reads_committed_wal_without_touching_original_file_set(repo, tmp_path):
    cid = challenge(repo)
    saved = BackupService(repo).manual_backup(tmp_path / "writer.sqlite3")
    writer = sqlite3.connect(saved)
    try:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute("PRAGMA wal_autocheckpoint=0")
        writer.execute("INSERT INTO manual_entries(challenge_id,work_date,amount,unit,note,created_at) "
                       "VALUES(?,?,?,?,?,?)", (cid, "2026-01-05", 600, "seconds", "WAL", "2026-01-05T12:00:00"))
        writer.commit()
        artifact = tmp_path / "wal-backup # ğ.sqlite3"
        before = {}
        for suffix in ("", "-wal", "-shm"):
            source = Path(str(saved) + suffix)
            copied = Path(str(artifact) + suffix)
            shutil.copyfile(source, copied)
            before[suffix] = copied.read_bytes()
    finally:
        writer.close()
    with closing(Repository._validated_backup(artifact)) as snapshot:
        assert snapshot.execute("SELECT amount FROM manual_entries").fetchone()[0] == 600
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            snapshot.execute("DELETE FROM manual_entries")
    assert {suffix: Path(str(artifact) + suffix).read_bytes() for suffix in before} == before
    repo.restore_from(artifact)
    assert repo.progress(cid, "2026-01-05") == 600
    assert {suffix: Path(str(artifact) + suffix).read_bytes() for suffix in before} == before


def test_damaged_daily_copy_is_preserved_and_replaced(repo, tmp_path):
    challenge(repo)
    service = BackupService(repo, tmp_path / "backups")
    saved = service.ensure_daily(date(2026, 1, 5))
    saved.write_bytes(b"damaged")
    replacement = service.ensure_daily(date(2026, 1, 5))
    service.verify(replacement)
    assert len(list(service.directory.glob("hasarlı-*.sqlite3"))) == 1


def test_csv_export_uses_turkish_utf8_headings_actual_duration_and_notes(repo, tmp_path):
    cid = challenge(repo)
    work_date = date(2026, 1, 5)
    repo.add_entry(cid, work_date, 4200)
    repo.set_note(cid, work_date, "Çalışma; öğrenme\nyeni satır")
    service = BackupService(repo, tmp_path / "backups")
    path = service.export_csv(tmp_path / "rapor.csv", work_date, work_date)
    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter=";"))
    assert len(rows) == 1
    assert rows[0]["Çalışma"] == "İngilizce"
    assert float(rows[0]["Gerçek Süre (saniye)"]) == 4200
    assert float(rows[0]["Ek Süre (saniye)"]) == 600
    assert float(rows[0]["Tamamlanma (%)"]) == 100
    assert rows[0]["Not"] == "Çalışma; öğrenme\nyeni satır"


@pytest.mark.parametrize("damage", ["four_names", "missing_table", "missing_column", "future_version"])
def test_daily_verification_matches_restore_schema_and_preserves_invalid_copy(repo, tmp_path, damage):
    cid = challenge(repo)
    day = date(2026, 1, 5)
    repo.add_entry(cid, day, 1200)
    service = BackupService(repo, tmp_path / "backups")
    destination = service.directory / f"otomatik-{day}.sqlite3"
    service.directory.mkdir(parents=True)
    if damage == "four_names":
        with closing(sqlite3.connect(destination)) as connection:
            for table in ("challenges", "periods", "sessions", "settings"):
                connection.execute(f"CREATE TABLE {table} (id INTEGER)")
    else:
        service.manual_backup(destination)
        with closing(sqlite3.connect(destination)) as connection:
            if damage == "missing_table":
                connection.execute("DROP TABLE closure_events")
            elif damage == "missing_column":
                connection.execute("ALTER TABLE notes DROP COLUMN note")
            else:
                connection.execute("PRAGMA user_version=2")
    before = destination.read_bytes()
    with pytest.raises(ValueError):
        service.verify(destination)
    assert destination.read_bytes() == before  # Validation must not repair or mutate the source.
    with pytest.raises(ValueError):
        repo.restore_from(destination)
    assert repo.progress(cid, day) == 1200
    replacement = service.ensure_daily(day)
    assert replacement == destination.resolve()
    service.verify(replacement)
    damaged = list(service.directory.glob("hasarlı-*.sqlite3"))
    assert len(damaged) == 1
    assert damaged[0].read_bytes() == before
    copied = Repository(replacement)
    try:
        assert copied.progress(cid, day) == 1200
    finally:
        copied.close()


def test_valid_daily_snapshot_is_read_only_and_keeps_first_copy_of_day(repo, tmp_path):
    cid = challenge(repo)
    day = date(2026, 1, 5)
    service = BackupService(repo, tmp_path / "backups")
    repo.add_entry(cid, day, 1200)
    saved = service.ensure_daily(day)
    before = saved.read_bytes()
    service.verify(saved)
    assert saved.read_bytes() == before
    repo.add_entry(cid, day, 300)
    assert service.ensure_daily(day) is None
    assert saved.read_bytes() == before
    copied = Repository(saved)
    try:
        assert copied.progress(cid, day) == 1200
        assert repo.progress(cid, day) == 1500
    finally:
        copied.close()


def test_csv_retains_same_day_historical_units_in_appended_numeric_columns(repo, tmp_path):
    day = date(2026, 1, 5)
    cid = repo.add_challenge("Okuma", "pages", 10, day, list(range(7)), "#55CABB")
    repo.add_entry(cid, day, 10)
    repo.edit_challenge(cid, unit="items", target=10, effective_date=day)
    repo.add_entry(cid, day, 4)
    repo.record_session(cid, datetime(2026, 1, 5, 12), datetime(2026, 1, 5, 12, 0, 30), 30)
    path = BackupService(repo).export_csv(tmp_path / "mixed.csv", day, day)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";")
        rows = list(reader)
    assert reader.fieldnames[:10] == ["Tarih", "Çalışma", "Birim", "Hedef", "Gerçekleşen",
                                     "Tamamlanma (%)", "Gerçek Süre (saniye)", "Ek Süre (saniye)",
                                     "Dinlenme Günü", "Not"]
    assert len(rows) == 1
    row = rows[0]
    assert row["Birim"] == "Adet"
    assert float(row["Gerçekleşen"]) == 4
    assert float(row["Tamamlanma (%)"]) == 40
    assert float(row["İlerleme (sayfa)"]) == 10
    assert float(row["İlerleme (adet)"]) == 4
    assert float(row["İlerleme (saniye)"]) == float(row["Gerçek Süre (saniye)"]) == 30
    assert float(row["İlerleme (tamamlama)"]) == 0


def test_csv_percentage_does_not_round_real_shortfall_to_full_completion(repo, tmp_path):
    day = date(2026, 1, 5)
    cid = repo.add_challenge("Kesin hedef", "pages", 0.9, day, list(range(7)), "#55CABB")
    repo.add_entry(cid, day, 0.9 * (1 - 1e-9))
    path = BackupService(repo).export_csv(tmp_path / "shortfall.csv", day, day)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        row = next(csv.DictReader(stream, delimiter=";"))
    assert float(row["Tamamlanma (%)"]) == 99.9999
    assert float(row["Gerçekleşen"]) < float(row["Hedef"])


def test_first_rescue_copy_failure_never_replaces_live_database(repo, tmp_path, monkeypatch):
    """Exercise SQLITE_FULL during the first real SQLite backup, not a fake write."""
    cid = challenge(repo)
    day = date(2026, 1, 5)
    repo.add_entry(cid, day, 1200)
    saved = BackupService(repo).manual_backup(tmp_path / "saved.sqlite3")
    repo.add_entry(cid, day, 300)
    repo.save_timer_state({"state": "paused", "challenge_id": cid})
    original_connect = sqlite3.connect
    memory_connections = 0
    def limited_rescue(path, *args, **kwargs):
        nonlocal memory_connections
        connection = original_connect(path, *args, **kwargs)
        if str(path) == ":memory:":
            memory_connections += 1
            # The first memory connection is the validated source snapshot.
            # The second is restore_from's initially empty rescue database.
            if memory_connections == 2:
                connection.execute("PRAGMA max_page_count=1")
        return connection
    monkeypatch.setattr(sqlite3, "connect", limited_rescue)
    with pytest.raises(sqlite3.OperationalError, match="full"):
        repo.restore_from(saved)
    assert memory_connections == 2
    assert repo.progress(cid, day) == 1500
    assert repo.load_timer_state() == {"state": "paused", "challenge_id": cid}
    assert repo.conn.execute("PRAGMA user_version").fetchone()[0] == 1
    repo.add_entry(cid, day, 50)
    assert repo.progress(cid, day) == 1550


def test_restore_write_failure_rolls_back_to_completed_rescue(repo, tmp_path):
    cid = challenge(repo)
    day = date(2026, 1, 5)
    repo.add_entry(cid, day, 1200)
    saved = BackupService(repo).manual_backup(tmp_path / "larger.sqlite3")
    copied = Repository(saved)
    try:
        copied.add_entry(cid, day, 600)
        copied.set_note(cid, day, "Büyük yedek " * 100000)
    finally:
        copied.close()
    repo.conn.execute(f"PRAGMA max_page_count={repo.conn.execute('PRAGMA page_count').fetchone()[0]}")
    with pytest.raises(sqlite3.OperationalError, match="full"):
        repo.restore_from(saved)
    assert repo.progress(cid, day) == 1200
    assert repo.get_note(cid, day) == ""
    assert repo.conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_timer_checkpoint_clear_failure_rolls_back_whole_restore(repo, tmp_path, monkeypatch):
    cid = challenge(repo)
    day = date(2026, 1, 5)
    repo.add_entry(cid, day, 1200)
    service = BackupService(repo, tmp_path / "backups")
    saved = service.manual_backup(tmp_path / "saved.sqlite3")
    repo.add_entry(cid, day, 300)
    previous_timer = {"state": "paused", "challenge_id": cid}
    repo.save_timer_state(previous_timer)
    def failed_clear(state):
        assert state is None
        raise sqlite3.OperationalError("Checkpoint clear write failed")
    monkeypatch.setattr(repo, "save_timer_state", failed_clear)
    with pytest.raises(sqlite3.OperationalError, match="Checkpoint"):
        service.restore(saved)
    assert repo.progress(cid, day) == 1500
    assert repo.load_timer_state() == previous_timer
    assert len(list(service.directory.glob("kurtarma-*.sqlite3"))) == 1


@pytest.mark.parametrize("sql", [
    "UPDATE periods SET weekdays='not-json'",
    "UPDATE periods SET weekdays='null'",
    "UPDATE periods SET weekdays='[true]'",
    "UPDATE periods SET weekdays='[[1]]'",
    "UPDATE periods SET start_date='2026-01-XX'",
    "UPDATE periods SET end_date='2027-12-31'",
    "UPDATE daily_goals SET target=0",
    "UPDATE daily_goals SET target=1e999",
    "UPDATE daily_goals SET unit='unknown'",
    "UPDATE daily_goals SET rest=7",
    "UPDATE daily_goals SET work_date='2026-02-30' WHERE work_date='2026-01-05'",
    "UPDATE daily_goals SET challenge_id=1 WHERE work_date='2026-01-05'",
    "DELETE FROM daily_goals WHERE work_date='2026-01-05'",
    "UPDATE goal_versions SET effective_date='2026-02-30'",
    "UPDATE goal_versions SET target=0",
    "UPDATE sessions SET end='2025-01-01T00:00:00'",
    "UPDATE sessions SET start='2026-01-05T12:00:00+04:00'",
    "UPDATE sessions SET seconds=1e999",
    "UPDATE session_allocations SET amount=1e999",
    "UPDATE session_allocations SET amount=1",
    "UPDATE manual_entries SET amount=1e999",
    "UPDATE manual_entries SET unit='unknown'",
    "UPDATE manual_entries SET created_at='invalid'",
    "UPDATE notes SET work_date='2026-02-30'",
    "UPDATE closures SET summary='not-json'",
    "UPDATE closures SET closed_at='2026-01-05T12:00:00+04:00'",
    "UPDATE closure_events SET work_date='2026-02-30'",
    "UPDATE challenges SET target=1e999",
    "UPDATE challenges SET archived=9",
    "UPDATE challenges SET archive_date='2026-02-30'",
])
def test_invalid_domain_backup_is_rejected_before_any_live_change(repo, tmp_path, sql):
    from challenge30.domain import WorkdayService
    cid = challenge(repo)
    day = date(2026, 1, 5)
    repo.add_entry(cid, day, 1200)
    repo.record_session(cid, datetime(2026, 1, 5, 12), datetime(2026, 1, 5, 12, 10), 600)
    repo.set_note(cid, day, "Korunan not")
    WorkdayService(repo).close_day(datetime(2026, 1, 5, 13))
    service = BackupService(repo, tmp_path / "backups")
    saved = service.manual_backup(tmp_path / "invalid-domain.sqlite3")
    with closing(sqlite3.connect(saved)) as connection:
        connection.execute(sql)
        connection.commit()
    before = saved.read_bytes()
    with pytest.raises(ValueError):
        service.verify(saved)
    with pytest.raises(ValueError):
        service.restore(saved)
    assert repo.progress(cid, day) == 1800
    assert repo.get_note(cid, day) == "Korunan not"
    assert list(service.directory.glob("kurtarma-*.sqlite3")) == []
    assert saved.read_bytes() == before


@pytest.mark.parametrize("with_primary_key", [False, True])
def test_full_column_names_without_required_keys_or_relationships_are_rejected(repo, tmp_path, with_primary_key):
    saved = BackupService(repo).manual_backup(tmp_path / "invalid-keys.sqlite3")
    with closing(sqlite3.connect(saved)) as connection:
        connection.execute("ALTER TABLE notes RENAME TO old_notes")
        if with_primary_key:
            connection.execute("CREATE TABLE notes(challenge_id INTEGER NOT NULL,work_date TEXT NOT NULL,"
                               "note TEXT NOT NULL,PRIMARY KEY(challenge_id,work_date))")
            connection.execute("INSERT INTO notes SELECT * FROM old_notes")
        else:
            connection.execute("CREATE TABLE notes AS SELECT * FROM old_notes")
        connection.execute("DROP TABLE old_notes")
        connection.commit()
    with pytest.raises(ValueError, match="(anahtar|ilişki)"):
        BackupService.verify(saved)


def test_validation_keeps_legacy_empty_sessions_and_early_restart_history(repo, tmp_path):
    cid = repo.add_challenge("Okuma", "pages", 10, date(2026, 1, 1))
    repo.edit_challenge(cid, target=20, effective_date=date(2026, 1, 20))
    repo.archive_challenge(cid, date(2026, 1, 22))
    repo.restart_challenge(cid, date(2026, 1, 15))
    instant = "2026-01-01T12:00:00"
    with repo.transaction():
        for identity in ("eski-sıfır", "eski-sıfır-tarihsiz"):
            repo.conn.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?)",
                              (identity, cid, instant, instant, 0, "Eski not", instant))
        repo.conn.execute("INSERT INTO session_allocations VALUES(?,?,?)", ("eski-sıfır", "2026-01-01", 0))
    saved = BackupService(repo).manual_backup(tmp_path / "valid-legacy.sqlite3")
    BackupService.verify(saved)
    copied = Repository(saved)
    try:
        assert len(copied.list_sessions()) == 2
        assert copied.periods(cid)[0]["end_date"] == "2026-01-14"
        assert copied.conn.execute("SELECT effective_date FROM goal_versions WHERE effective_date='2026-01-20'").fetchone()
    finally:
        copied.close()


def test_positive_fractional_work_without_allocations_is_not_treated_as_legacy_zero(repo, tmp_path):
    cid = challenge(repo)
    instant = datetime(2026, 1, 5, 12)
    repo.record_session(cid, instant, instant, 1e-10, session_id="çok-kısa")
    saved = BackupService(repo).manual_backup(tmp_path / "fractional.sqlite3")
    with closing(sqlite3.connect(saved)) as connection:
        connection.execute("DELETE FROM session_allocations")
        connection.commit()
    with pytest.raises(ValueError, match="toplam"):
        BackupService.verify(saved)


@pytest.mark.parametrize("days", [[], ["2026-01-05", "2026-01-06"]])
def test_ambiguous_legacy_zero_correction_preserves_valid_backup(repo, tmp_path, days):
    cid = challenge(repo)
    instant = "2026-01-05T12:00:00"
    with repo.transaction():
        repo.conn.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?)",
                          ("legacy-empty", cid, instant, instant, 0, "Eski not", instant))
        repo.conn.executemany("INSERT INTO session_allocations VALUES(?,?,?)",
                             [("legacy-empty", day, 0) for day in days])
    before = repo.list_sessions()
    Repository._check_database(repo.conn)
    with pytest.raises(ValueError, match="manuel"):
        repo.update_session("legacy-empty", 60, "Reddedilen not")
    assert repo.list_sessions() == before
    repo.update_session("legacy-empty", 0, "Yalnızca not")
    Repository._check_database(repo.conn)
    saved = BackupService(repo).manual_backup(tmp_path / "legacy-corrected.sqlite3")
    with closing(Repository._validated_backup(saved)) as snapshot:
        assert snapshot.execute("SELECT seconds,note FROM sessions WHERE id='legacy-empty'").fetchone() == (0, "Yalnızca not")
        assert snapshot.execute("SELECT COUNT(*) FROM session_allocations").fetchone()[0] == len(days)


def test_legacy_zero_with_one_known_workday_can_receive_positive_correction(repo, tmp_path):
    cid = challenge(repo)
    instant = "2026-01-05T12:00:00"
    with repo.transaction():
        repo.conn.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?)",
                          ("legacy-one-day", cid, instant, instant, 0, "Eski not", instant))
        repo.conn.execute("INSERT INTO session_allocations VALUES(?,?,?)", ("legacy-one-day", "2026-01-05", 0))
    repo.update_session("legacy-one-day", 60, "Düzeltilen süre")
    assert repo.progress(cid, date(2026, 1, 5)) == 60
    Repository._check_database(repo.conn)
    saved = BackupService(repo).manual_backup(tmp_path / "legacy-one-day.sqlite3")
    BackupService.verify(saved)
