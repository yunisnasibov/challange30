"""1.8: iki bilgisayar arasında ortak klasör (Google Drive) senkronu."""
from datetime import date, datetime, timedelta
import json

import pytest

from challenge30.database import Repository
from challenge30.sync import FOLDER_NAME, SyncEngine
from challenge30.timer import TimerEngine


class Clock:
    def __init__(self):
        # Senkron saati gerçek saatten çok geride: kayıtların gerçek oluşturulma zamanı (created_at)
        # her zaman "son almadan sonra" kalır; test hangi saatte ve saat diliminde çalışırsa çalışsın.
        self.value = datetime(2020, 1, 1, 10, 0, 0)

    def __call__(self):
        return self.value

    def tick(self, seconds=30):
        self.value += timedelta(seconds=seconds)


@pytest.fixture
def world(tmp_path):
    clock = Clock()
    drive = tmp_path / "Drive"
    drive.mkdir()
    machines = {}
    for name in ("windows", "mac"):
        data = tmp_path / name
        data.mkdir()
        repo = Repository(data / "challenge30.sqlite3")
        engine = SyncEngine(repo, data, "1.8.0", now=clock)
        machines[name] = (repo, engine)
    yield machines, drive, clock
    for repo, _ in machines.values():
        repo.close()


def total_manual(repo, cid):
    return repo.conn.execute("SELECT COALESCE(SUM(amount),0) FROM manual_entries WHERE challenge_id=?", (cid,)).fetchone()[0]


def test_first_publish_then_second_computer_takes_everything_but_keeps_its_own_device_settings(world):
    (win, wsync), (mac, msync), = world[0].values()
    drive, clock = world[1], world[2]
    cid = win.add_challenge("İngilizce", "seconds", 7200, date(2026, 12, 14))
    win.add_entry(cid, date(2026, 12, 14), 1800)
    win.set_setting("startup", True)
    wsync.connect(drive)
    assert (drive / FOLDER_NAME / "cihazlar").is_dir()
    result = wsync.poll()
    assert result["published"] == 1 and not wsync.dirty()
    mac.set_setting("startup", False)
    msync.connect(drive / FOLDER_NAME)
    assert msync.has_remote_data()
    clock.tick()
    result = msync.poll()
    assert result["adopted"]["from"] == "Linux" or result["adopted"]["from"]
    assert [c["name"] for c in mac.list_challenges()] == [c["name"] for c in win.list_challenges()]
    assert total_manual(mac, cid) == 1800
    assert mac.get_setting("startup") is False                  # cihaza özel ayar korunur
    assert msync.gen == 1 and not msync.dirty()
    backups = list((msync.data_dir / "yedekler" / "senkron").glob("almadan-once-*.sqlite3"))
    assert len(backups) == 1


def test_changes_flow_both_ways_without_merging(world):
    (win, wsync), (mac, msync) = world[0].values()
    drive, clock = world[1], world[2]
    cid = win.add_challenge("Kodlama", "seconds", 3600, date(2026, 12, 14))
    wsync.connect(drive); wsync.poll()
    msync.connect(drive); clock.tick(); msync.poll()
    mac.add_entry(cid, date(2026, 12, 14), 600)
    clock.tick()
    assert msync.poll()["published"] == 2
    clock.tick()
    result = wsync.poll()
    assert result["adopted"] and not result["adopted"]["added"]
    assert total_manual(win, cid) == 600 and wsync.gen == 2
    # Değişiklik yoksa gönderim de yok, yalnız nabız.
    clock.tick(90)
    assert wsync.poll()["published"] is None
    state = json.loads((drive / FOLDER_NAME / "cihazlar" / f"{wsync.device_id}.json").read_text(encoding="utf-8"))
    assert state["gen"] == 2 and state["heartbeat"] == clock().isoformat(timespec="seconds")


def test_separate_work_on_both_computers_is_merged_and_counted_once(world):
    (win, wsync), (mac, msync) = world[0].values()
    drive, clock = world[1], world[2]
    cid = win.add_challenge("İngilizce", "seconds", 7200, date(2026, 12, 14))
    wsync.connect(drive); wsync.poll()
    msync.connect(drive); clock.tick(); msync.poll()
    # İkisi de birbirini görmeden çalıştı (ör. Drive çevrimdışıydı).
    win.add_entry(cid, date(2026, 12, 14), 1200)
    win.record_session(cid, datetime(2026, 12, 14, 9, 0), datetime(2026, 12, 14, 9, 30), 1800, session_id="w:0")
    clock.tick(); wsync.poll()                                         # Windows gönderdi (nesil 2)
    mac.record_session(cid, datetime(2026, 12, 14, 11, 0), datetime(2026, 12, 14, 11, 20), 1200, session_id="m:0")
    mac.add_entry(cid, date(2026, 12, 14), 300)
    clock.tick()
    result = msync.poll()                                              # Mac'te gönderilmemiş değişiklik vardı
    assert result["adopted"]["added"] == {"sessions": 1, "entries": 1, "habit_days": 0, "tasks": 0}
    assert result["published"] == 3
    clock.tick()
    assert wsync.poll()["adopted"]
    for repo in (win, mac):
        ids = {r[0] for r in repo.conn.execute("SELECT id FROM sessions")}
        assert {"w:0", "m:0"} <= ids
        assert total_manual(repo, cid) == 1500
        assert repo.conn.execute("SELECT SUM(seconds) FROM sessions").fetchone()[0] == 3000
    # Bir tur daha: hiçbir şey ikinci kez eklenmez.
    clock.tick(); assert msync.poll()["adopted"] is None
    clock.tick(); assert wsync.poll()["adopted"] is None


def test_status_file_ahead_of_its_copy_waits_for_the_copy(world):
    (win, wsync), (mac, msync) = world[0].values()
    drive, clock = world[1], world[2]
    wsync.connect(drive); wsync.poll()
    msync.connect(drive)
    status = drive / FOLDER_NAME / "cihazlar" / f"{wsync.device_id}.json"
    record = json.loads(status.read_text(encoding="utf-8"))
    record["gen"] = 7                                                  # Drive durum dosyasını önce indirdi
    status.write_text(json.dumps(record), encoding="utf-8")
    clock.tick()
    result = msync.poll()
    assert result["adopted"] is None and msync.gen == 0


def test_running_timer_is_never_replaced_and_belongs_to_one_computer(world):
    (win, wsync), (mac, msync) = world[0].values()
    drive, clock = world[1], world[2]
    cid = win.add_challenge("Biznes", "seconds", 3600, date(2026, 12, 14))
    wsync.connect(drive); msync.connect(drive)
    wsync.poll(); clock.tick(); msync.poll()
    timer = TimerEngine(win, wall_clock=clock, monotonic_clock=lambda: clock().timestamp())
    timer.start(cid)
    assert win.load_timer_state()["device"] == wsync.device_id
    clock.tick(5); timer.tick()
    wsync.poll({"state": "running", "challenge": "Biznes"}, running=True, force_publish=True)
    clock.tick()
    msync.poll()
    assert msync.remote_timer()["challenge"] == "Biznes"
    # Mac'te zamanlayıcı kaydı Windows'a ait: kurtarılmaz, dokunulmaz.
    mac_timer = TimerEngine(mac, wall_clock=clock, monotonic_clock=lambda: clock().timestamp())
    assert mac_timer.recover() is None and mac_timer.state == "idle"
    assert mac.load_timer_state()["device"] == wsync.device_id
    # Mac değiştirdi ama Windows çalışırken almaz.
    mac.add_entry(cid, date(2026, 12, 14), 60)
    clock.tick(); msync.poll()
    clock.tick(); assert wsync.poll(running=True)["adopted"] is None
    # "Buraya al": Mac ister, Windows durdurur ve bildirir.
    msync.request_takeover(wsync.device_id)
    clock.tick()
    request = wsync.poll(running=True)["takeover"]
    assert request and request["device_id"] == msync.device_id
    timer.pause()
    wsync.release(request)
    clock.tick()
    assert msync.takeover_done(wsync.device_id)
    result = msync.poll()
    assert result["adopted"] and result["adopted"]["added"]["entries"] == 1
    assert total_manual(mac, cid) == 60
    assert mac.conn.execute("SELECT SUM(seconds) FROM sessions").fetchone()[0] == pytest.approx(5)
    # İstek bir kez işlenir.
    clock.tick(); assert wsync.poll()["takeover"] is None


def test_unclean_exit_publishes_on_next_start_and_clean_exit_does_not(world, tmp_path):
    (win, wsync), _ = world[0].values()
    drive, clock = world[1], world[2]
    wsync.connect(drive); wsync.poll()
    wsync.shutdown()
    again = SyncEngine(win, wsync.data_dir, "1.8.0", now=clock)
    assert not again.dirty()
    again.state["clean_exit"] = False; again._save_state()
    third = SyncEngine(win, wsync.data_dir, "1.8.0", now=clock)
    assert third.dirty() and third.device_id == wsync.device_id


def test_first_computer_publishes_even_without_new_changes(world):
    (win, wsync), (mac, msync) = world[0].values()
    drive, clock = world[1], world[2]
    wsync.connect(drive)
    assert not wsync.dirty()
    assert wsync.poll()["published"] == 1
    clock.tick()
    assert wsync.poll()["published"] is None
    # İkinci bilgisayar boşken ilk gönderen olmaz: önce karşıdakini alır.
    msync.connect(drive)
    clock.tick()
    result = msync.poll()
    assert result["adopted"] and result["published"] is None and msync.gen == 1


def test_new_computer_waits_while_the_other_copy_is_still_downloading(world):
    (win, wsync), (mac, msync) = world[0].values()
    drive, clock = world[1], world[2]
    wsync.connect(drive); wsync.poll()
    copy = drive / FOLDER_NAME / "cihazlar" / f"{wsync.device_id}.sqlite3"
    copy.rename(copy.with_suffix(".bekle"))                     # Drive henüz indirmedi
    msync.connect(drive)
    mac.set_setting("cutoff", "05:00")                           # Mac'te değişiklik de olsa
    clock.tick()
    result = msync.poll(force_publish=True)
    assert result["published"] is None and result["adopted"] is None and msync.gen == 0
    copy.with_suffix(".bekle").rename(copy)
    clock.tick()
    assert msync.poll()["adopted"] and msync.gen == 1
