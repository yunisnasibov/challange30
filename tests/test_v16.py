"""1.6: plan changes cover the whole period, goals can be deleted."""
from datetime import date, datetime, timedelta
import json

import pytest

from challenge30.upgrades import apply_plan_rule
from challenge30.database import Repository
from challenge30.domain import WorkdayService


@pytest.fixture
def repo(tmp_path):
    result = Repository(tmp_path / "challenge.sqlite3")
    for challenge in result.list_challenges():
        result.delete_challenge(challenge["id"])
    yield result
    result.close()


def today(repo):
    return WorkdayService(repo).logical_day(datetime.now())


def rest_days(repo, cid, start, count=30):
    days = [start + timedelta(days=n) for n in range(count)]
    return [day for day in days if (repo.day_goal(cid, day) or {}).get("rest")]


def test_changing_working_days_rewrites_the_whole_running_period_even_closed_days(repo):
    start = today(repo) - timedelta(days=14)
    cid = repo.add_challenge("İngilizce", "seconds", 7200, start, [0, 1, 2, 3, 4, 5])
    closed = start + timedelta(days=2)
    repo.conn.execute("INSERT INTO closures(work_date,closed_at,summary) VALUES(?,?,?)",
                      (closed.isoformat(), datetime.now().isoformat(), "[]"))
    repo.conn.commit()
    repo.edit_challenge(cid, weekdays=[0, 1, 2, 3, 4])
    # Cumartesiler dönemin başından itibaren dinlenme günü, kapalı günler dahil.
    assert all(day.weekday() in (5, 6) for day in rest_days(repo, cid, start))
    assert {day.weekday() for day in rest_days(repo, cid, start)} == {5, 6}
    versions = repo.conn.execute("SELECT v.effective_date,v.weekdays FROM goal_versions v JOIN periods p ON p.id=v.period_id "
                                 "WHERE p.challenge_id=?", (cid,)).fetchall()
    assert [(row[0], json.loads(row[1])) for row in versions] == [(start.isoformat(), [0, 1, 2, 3, 4])]


def test_raising_the_daily_amount_applies_to_every_day_of_the_period(repo):
    start = today(repo) - timedelta(days=5)
    cid = repo.add_challenge("Kodlama", "seconds", 3600, start, list(range(7)))
    repo.edit_challenge(cid, target=7200)
    assert {repo.day_goal(cid, start + timedelta(days=n))["target"] for n in range(30)} == {7200}


def test_finished_periods_keep_their_own_plan(repo):
    old_start = today(repo) - timedelta(days=40)
    cid = repo.add_challenge("Biznes", "seconds", 3600, old_start, list(range(7)))
    new_start = old_start + timedelta(days=30)
    repo.restart_challenge(cid, new_start, list(range(7)))
    repo.edit_challenge(cid, target=5400, weekdays=[0, 1, 2, 3, 4])
    assert rest_days(repo, cid, old_start) == []
    assert repo.day_goal(cid, old_start)["target"] == 3600
    assert {d.weekday() for d in rest_days(repo, cid, new_start)} == {5, 6}


def test_a_unit_change_still_starts_on_its_own_day(repo):
    start = today(repo) - timedelta(days=3)
    cid = repo.add_challenge("Okuma", "seconds", 900, start, list(range(7)))
    repo.edit_challenge(cid, unit="pages", target=10, effective_date=today(repo))
    assert repo.day_goal(cid, start)["unit"] == "seconds"
    assert repo.day_goal(cid, today(repo))["unit"] == "pages"


def test_old_partial_changes_are_applied_to_the_whole_running_period_once(repo, tmp_path):
    start = today(repo) - timedelta(days=20)
    cid = repo.add_challenge("İngilizce", "seconds", 7200, start, [0, 1, 2, 3, 4, 5])
    # 1.5'teki gibi: değişiklik 15. günden geçerli.
    repo.edit_challenge(cid, weekdays=[0, 1, 2, 3, 4], effective_date=start + timedelta(days=14))
    assert any(d.weekday() == 5 for d in rest_days(repo, cid, start + timedelta(days=14), 16))
    assert not any(d.weekday() == 5 for d in rest_days(repo, cid, start, 14))
    assert apply_plan_rule(repo) == 1
    assert {d.weekday() for d in rest_days(repo, cid, start)} == {5, 6}
    backups = list((tmp_path).rglob("plan-kurali-oncesi-*.sqlite3"))
    assert len(backups) == 1
    # Bir kez uygulanır.
    repo.edit_challenge(cid, weekdays=[0, 1, 2, 3, 4, 5], effective_date=start + timedelta(days=20))
    assert apply_plan_rule(repo) == 0


def test_plan_rule_keeps_days_recorded_in_another_unit(repo):
    start = today(repo) - timedelta(days=6)
    cid = repo.add_challenge("Okuma", "seconds", 900, start, list(range(7)))
    repo.edit_challenge(cid, unit="pages", target=10, effective_date=start + timedelta(days=3))
    repo.edit_challenge(cid, weekdays=[0, 1, 2, 3, 4], effective_date=start + timedelta(days=4))
    assert repo.apply_plans_to_whole_periods(today(repo)) == 1
    first = repo.day_goal(cid, start)
    assert (first["unit"], first["target"]) == ("seconds", 900)
    assert repo.day_goal(cid, start + timedelta(days=5))["target"] == 10


def test_deleting_a_goal_removes_every_record_and_leaves_others(repo):
    day = today(repo)
    keep = repo.add_challenge("Kalan", "seconds", 600, day)
    gone = repo.add_challenge("Yanlış hedef", "seconds", 600, day)
    repo.add_entry(gone, day, 120, "elle")
    repo.add_entry(keep, day, 60)
    repo.set_note(gone, day, "not")
    repo.archive_challenge(gone)
    footprint = repo.challenge_footprint(gone)
    assert footprint["entries"] == 1 and footprint["notes"] == 1
    repo.save_timer_state({"version": 1, "state": "paused", "challenge_id": gone})
    repo.delete_challenge(gone)
    assert [c["id"] for c in repo.list_challenges(True)] == [keep]
    for table in ("manual_entries", "notes", "daily_goals", "challenge_archives", "periods", "sessions"):
        assert repo.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE challenge_id=?", (gone,)).fetchone()[0] == 0
    assert repo.load_timer_state() is None
    assert repo.progress(keep, day) == 60
    with pytest.raises(Exception):
        repo.delete_challenge(gone)


def test_deleting_a_goal_with_timer_sessions_removes_their_allocations(repo, tmp_path):
    from challenge30.timer import TimerEngine
    day = today(repo)
    gone = repo.add_challenge("Sayaçlı", "seconds", 600, day)
    session_count = repo.conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    repo.conn.execute("INSERT INTO sessions(id,challenge_id,start,end,seconds,note,created_at) VALUES('s1',?,?,?,?,?,?)",
                      (gone, datetime.now().isoformat(), datetime.now().isoformat(), 30, "", datetime.now().isoformat()))
    repo.conn.execute("INSERT INTO session_allocations(session_id,work_date,amount) VALUES('s1',?,30)", (day.isoformat(),))
    repo.conn.commit()
    assert repo.challenge_footprint(gone)["sessions"] == 1
    repo.delete_challenge(gone)
    assert repo.conn.execute("SELECT COUNT(*) FROM session_allocations WHERE session_id='s1'").fetchone()[0] == 0
    assert repo.conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == session_count
    # Veri dosyası silmeden sonra da doğrulanabilir (yedekten geri yükleme bunu kullanır).
    repo.close()
    Repository(tmp_path / "challenge.sqlite3").close()


def test_adding_working_days_later_does_not_drop_the_climber_for_past_days(repo):
    from challenge30.reports import StatsService
    now = today(repo)
    start = now - timedelta(days=now.weekday() + 7)              # geçen haftanın pazartesisi
    cid = repo.add_challenge("Hafta içi", "seconds", 600, start, [0, 1, 2, 3, 4])
    # Bugüne kadarki bütün hafta içi günler yapıldı (testin haftanın hangi gününde çalıştığı fark etmez).
    worked = [start + timedelta(days=n) for n in range((now - start).days) if (start + timedelta(days=n)).weekday() < 5]
    for day in worked:
        repo.add_entry(cid, day, 600)
    stats = StatsService(repo)
    before = stats.climb(as_of=now)
    assert before["position"] == len(worked) and [d["outcome"] for d in before["days"][5:7]] == ["rest", "rest"]
    repo.edit_challenge(cid, weekdays=[0, 1, 2, 3, 4, 5])        # cumartesi de çalışma günü
    after = stats.climb(as_of=now)
    saturday = after["days"][5]
    # Planda yoktu: Hesap'ta eksik görünür ama dağda geri düşürmez.
    assert saturday["outcome"] == "stay" and saturday["delta"] == 0 and saturday["planned_later"]
    assert after["days"][6]["outcome"] == "rest" and after["position"] == len(worked)
    assert after["total"] == before["total"] + sum(1 for n in range(30) if (start + timedelta(days=n)).weekday() == 5)
    # Gün çıkarınca zirve küçülür; o günlerdeki çalışma yine sayılmaz, cezası da kalkar.
    repo.edit_challenge(cid, weekdays=[0, 1, 2, 3])
    fewer = stats.climb(as_of=now)
    assert fewer["total"] == sum(1 for n in range(30) if (start + timedelta(days=n)).weekday() < 4)
    assert [d["outcome"] for d in fewer["days"][4:7]] == ["rest", "rest", "rest"]
