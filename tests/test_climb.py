"""The climb: full and made-up days go up, partial days a share, rest days stay, empty days go back."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from challenge30.database import Repository
from challenge30.domain import WorkdayService
from challenge30.reports import CLIMB_STEPS, StatsService


START = date(2026, 3, 2)          # a Monday


@pytest.fixture
def world(tmp_path):
    repo = Repository(tmp_path / "climb.sqlite3")
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"], START - timedelta(days=400))
    clock = {"now": datetime.combine(START, datetime.min.time()).replace(hour=12)}
    stats = StatsService(repo, now=lambda: clock["now"])

    def on(day_index, hour=12):
        clock["now"] = datetime.combine(START + timedelta(days=day_index), datetime.min.time()).replace(hour=hour)
        return START + timedelta(days=day_index)

    yield repo, stats, on
    repo.close()


def outcomes(result):
    return [d["outcome"] for d in result["days"]]


def test_full_partial_and_empty_days_move_the_climber(world):
    repo, stats, on = world
    work = repo.add_challenge("Çalışma", "seconds", 3600, START)
    read = repo.add_challenge("Okuma", "pages", 10, START)
    plan = [(3600, 10), (1800, 10), (0, 0), (3600, 10), (3600, 10)]
    for index, (seconds, pages) in enumerate(plan):
        day = START + timedelta(days=index)
        if seconds:
            repo.add_entry(work, day, seconds)
        if pages:
            repo.add_entry(read, day, pages)
    on(5)
    result = stats.climb()
    # İkinci gün iki hedeften biri (okuma) bitti: yarım adım.
    assert outcomes(result) == ["up", "partial", "down", "up", "up", "open"]
    assert [d["position"] for d in result["days"]] == [1, 1.5, 0.5, 1.5, 2.5, 2.5]
    assert result["position"] == 2.5 and result["pace"] == 5 and result["total"] == CLIMB_STEPS
    assert result["last_outcome"] == "up" and not result["fell_yesterday"]
    assert result["start"] == START and not result["finished"] and not result["summit"]


def test_position_never_drops_below_the_start(world):
    repo, stats, on = world
    repo.add_challenge("Çalışma", "seconds", 600, START)
    on(3)
    result = stats.climb()
    assert outcomes(result) == ["down", "down", "down", "open"]
    assert result["position"] == 0 and result["last_outcome"] == "down"
    # Başlangıçta inilecek adım yoktur: boş gün düşüş olarak bildirilmez.
    assert not result["fell_yesterday"] and all(d["delta"] == 0 for d in result["days"])


def test_a_real_step_back_is_reported_as_a_fall(world):
    repo, stats, on = world
    work = repo.add_challenge("Çalışma", "seconds", 600, START)
    repo.add_entry(work, START, 600)
    on(2)
    result = stats.climb()
    assert outcomes(result) == ["up", "down", "open"]
    assert result["position"] == 0 and result["fell_yesterday"] and result["days"][1]["delta"] == -1


def test_summit_reachability_follows_the_days_that_remain(world):
    repo, stats, on = world
    repo.add_challenge("Çalışma", "seconds", 600, START)
    on(0)
    fresh = stats.climb()
    assert fresh["days_left"] == 30 and fresh["reachable"] == CLIMB_STEPS and not fresh["out_of_reach"]
    on(16)                      # 16 boş gün geçti, bugün dahil 14 gün kaldı
    late = stats.climb()
    assert late["position"] == 0 and late["pace"] == 16 and late["days_left"] == 14
    # Boş günler fazla çalışmayla sonradan doldurulabilir: zirve hâlâ yetişir.
    assert late["reachable"] == CLIMB_STEPS and not late["out_of_reach"] and late["forecast"] == 0
    on(40)
    over = stats.climb()
    assert over["finished"] and not over["out_of_reach"] and over["days_left"] == 0


def test_surplus_work_fills_the_oldest_gaps_and_turns_them_into_steps(world):
    repo, stats, on = world
    work = repo.add_challenge("Çalışma", "seconds", 3600, START)
    repo.add_entry(work, START, 3600)                       # day 0 full
    repo.add_entry(work, START + timedelta(days=2), 1800)   # day 1 empty, day 2 half
    on(3)
    before = stats.climb()
    assert outcomes(before) == ["up", "down", "stay", "open"] and before["position"] == 0
    repo.add_entry(work, START + timedelta(days=3), 3600 + 3600 + 900)   # today: one hour and a quarter extra
    result = stats.climb()
    # The extra hour first fills the oldest gap (day 1, a whole hour); the quarter goes to day 2.
    assert outcomes(result) == ["up", "filled", "stay", "up"]
    assert [d["position"] for d in result["days"]] == [1, 2, 2, 3]
    assert result["filled_days"] == 1 and result["position"] == 3 and result["pace"] == 4
    repo.add_entry(work, START + timedelta(days=3), 900)    # the remaining quarter of day 2
    result = stats.climb()
    assert outcomes(result) == ["up", "filled", "filled", "up"] and result["position"] == result["pace"] == 4
    assert all(d["position"] <= index + 1 for index, d in enumerate(result["days"]))


def test_saved_surplus_covers_a_later_short_day_only_once_that_day_is_over(world):
    repo, stats, on = world
    work = repo.add_challenge("Çalışma", "seconds", 3600, START)
    repo.add_entry(work, START, 3600 + 1800)                # half an hour saved
    repo.add_entry(work, START + timedelta(days=1), 1800)   # half an hour short
    on(1)
    assert outcomes(stats.climb()) == ["up", "open"]        # today can still be finished by working
    on(2)
    result = stats.climb()
    assert outcomes(result) == ["up", "filled", "open"] and result["position"] == 2
    day = stats.report(START, START + timedelta(days=1))["daily"][1]
    assert not day["complete"] and day["credited_complete"] and day["backfilled"]
    assert day["details"][0]["credit"] == 1800 and day["details"][0]["filled"]
    # Seri yalnız o gün gerçekten tamamlanan günleri sayar.
    assert stats.streak(as_of=START + timedelta(days=1)) == {"current": 0, "longest": 1}


def test_surplus_stays_with_its_own_goal(world):
    repo, stats, on = world
    work = repo.add_challenge("Çalışma", "seconds", 3600, START)
    read = repo.add_challenge("Okuma", "pages", 10, START)
    repo.add_entry(work, START, 3600)
    repo.add_entry(work, START + timedelta(days=1), 3600 * 5)   # a lot of extra time
    repo.add_entry(read, START + timedelta(days=1), 10)
    on(2)
    result = stats.climb()
    # Day 0 misses its pages; extra hours of another goal cannot fill them (only the met goal counts: half a step).
    assert outcomes(result) == ["partial", "up", "open"] and result["position"] == 1.5
    repo.add_entry(read, START + timedelta(days=2), 20)
    repo.add_entry(work, START + timedelta(days=2), 3600)
    assert outcomes(stats.climb()) == ["filled", "up", "up"]


def test_a_new_period_keeps_the_saved_surplus_but_not_the_old_gaps(world):
    repo, stats, on = world
    work = repo.add_challenge("Çalışma", "seconds", 3600, START)
    repo.add_entry(work, START + timedelta(days=1), 3600 * 3)   # day 0 empty; fills it and saves one hour
    repo.add_entry(work, START + timedelta(days=2), 1800)       # half a day: uses half of the saving
    restart = START + timedelta(days=5)                         # days 3 and 4 stay empty and use up the rest
    on(5)
    repo.restart_challenge(work, restart)
    repo.add_entry(work, restart, 3600)
    on(7)
    result = stats.climb()
    assert result["start"] == restart
    # The new period starts clean: the gaps of days 3 and 4 are gone, only its own empty day counts.
    assert outcomes(result) == ["up", "down", "open"]
    account = stats.accounts()["goals"][0]
    assert account["carried"] == 0 and account["balance"] == -3600
    other = repo.add_challenge("Yazma", "seconds", 3600, START + timedelta(days=8))
    repo.add_entry(other, START + timedelta(days=8), 3600 + 1200)
    repo.add_entry(other, START + timedelta(days=9), 3600)
    repo.restart_challenge(other, START + timedelta(days=10))
    on(10)
    carried = next(g for g in stats.accounts()["goals"] if g["name"] == "Yazma")
    assert carried["carried"] == 1200 and carried["balance"] == 1200


def test_rest_days_stay_and_the_summit_is_the_working_days(world):
    repo, stats, on = world
    work = repo.add_challenge("Hafta içi", "seconds", 600, START, weekdays=[0, 1, 2, 3, 4])
    for index in (0, 1, 2, 3, 4, 7):
        repo.add_entry(work, START + timedelta(days=index), 600)
    on(7)
    result = stats.climb()
    assert outcomes(result) == ["up"] * 5 + ["rest", "rest", "up"]
    # Dinlenme günü adım değildir: yerinde kalınır. Zirve 30 gündeki çalışma günü kadardır
    # (2-31 Mart, pazartesi-cuma: 22 gün).
    assert result["position"] == 6 and result["pace"] == 6 and result["total"] == 22
    assert [d["delta"] for d in result["days"]] == [1] * 5 + [0, 0] + [1]
    on(8)
    result = stats.climb()
    assert outcomes(result)[-1] == "open" and result["position"] == 6
    assert result["days_left"] == 16                            # bugün + kalan 15 iş günü
    assert result["reachable"] == 22 and result["forecast"] == 22 and result["makeup_days"] == 0


def test_resting_weekend_after_a_bad_week_does_not_lift_the_climber(world):
    repo, stats, on = world
    work = repo.add_challenge("Hafta içi", "seconds", 600, START, weekdays=[0, 1, 2, 3, 4])
    for index in (0, 1, 2):
        repo.add_entry(work, START + timedelta(days=index), 600)
    on(7)                                                       # perşembe-cuma boş, hafta sonu dinlenme
    result = stats.climb()
    assert outcomes(result) == ["up", "up", "up", "down", "down", "rest", "rest", "open"]
    assert result["position"] == 1


def test_closed_unfinished_day_counts_immediately(world):
    repo, stats, on = world
    work = repo.add_challenge("Çalışma", "seconds", 600, START)
    repo.add_entry(work, START, 300)
    on(0, hour=22)
    assert outcomes(stats.climb()) == ["open"]
    WorkdayService(repo).close_day(datetime.combine(START, datetime.min.time()).replace(hour=22))
    result = stats.climb(as_of=START)
    assert outcomes(result) == ["stay"] and result["position"] == 0 and result["pace"] == 1


def test_perfect_period_reaches_the_summit_and_stops_after_thirty_days(world):
    repo, stats, on = world
    work = repo.add_challenge("Çalışma", "seconds", 600, START)
    for index in range(30):
        repo.add_entry(work, START + timedelta(days=index), 600)
    on(29)
    result = stats.climb()
    assert result["position"] == 30 and result["summit"] and not result["finished"]
    on(45)
    result = stats.climb()
    assert len(result["days"]) == 30 and result["position"] == 30 and result["finished"]
    assert result["end"] == START + timedelta(days=29)


def test_no_active_goal_or_future_start_is_an_empty_climb(world):
    repo, stats, on = world
    on(0)
    assert stats.climb()["days"] == [] and stats.climb()["start"] is None
    repo.add_challenge("Gelecek", "seconds", 600, START + timedelta(days=5))
    result = stats.climb()
    assert result["position"] == 0 and result["days"] == [] and result["start"] == START + timedelta(days=5)


def test_restart_moves_the_climb_to_the_new_period(world):
    repo, stats, on = world
    work = repo.add_challenge("Çalışma", "seconds", 600, START)
    repo.add_entry(work, START, 600)
    repo.restart_challenge(work, START + timedelta(days=10))
    repo.add_entry(work, START + timedelta(days=10), 600)
    on(11)
    result = stats.climb()
    assert result["start"] == START + timedelta(days=10)
    assert outcomes(result) == ["up", "open"] and result["position"] == 1


def test_achievements_follow_full_days_streaks_hours_and_the_climb(world):
    repo, stats, on = world
    on(0)
    assert [b["earned"] for b in stats.achievements()] == [False] * 10       # hedef yokken hepsi kilitli
    work = repo.add_challenge("Çalışma", "seconds", 7200, START)
    for index in range(5):
        repo.add_entry(work, START + timedelta(days=index), 7200)
    on(5)
    badges = {b["key"]: b for b in stats.achievements()}
    assert [b["key"] for b in stats.achievements()] == [
        "first_day", "streak_3", "streak_7", "hours_10", "hours_50", "camp_1", "halfway", "summit",
        "comeback", "full_month"]
    assert badges["first_day"]["earned"] and badges["streak_3"]["earned"] and badges["hours_10"]["earned"]
    assert badges["camp_1"]["earned"] and badges["camp_1"]["progress"] == "kazanıldı"
    assert not badges["streak_7"]["earned"] and badges["streak_7"]["progress"] == "5 / 7 gün"
    assert not badges["hours_50"]["earned"] and badges["hours_50"]["progress"] == "10 / 50 sa"
    assert badges["halfway"]["progress"] == "5 / 15 adım" and badges["halfway"]["fraction"] == pytest.approx(5 / 15)
    assert not badges["summit"]["earned"]
    assert not badges["comeback"]["earned"] and badges["comeback"]["progress"] == "0 / 1 gün"
    # Mart'ın 31 gününden 5'i yapıldı: ay henüz tamam değil.
    assert not badges["full_month"]["earned"] and badges["full_month"]["progress"] == "16 / 100 %"
    repo.add_entry(work, START + timedelta(days=6), 7200 * 2)       # 6. gün iki katı: 5. günün boşluğunu doldurur
    on(7)
    assert {b["key"]: b for b in stats.achievements()}["comeback"]["earned"]


def test_each_finished_goal_is_its_share_of_a_step(world):
    repo, stats, on = world
    ids = [repo.add_challenge(f"Hedef {n}", "seconds", 600, START) for n in range(4)]
    repo.add_entry(ids[0], START, 600)                          # 1/4
    for cid in ids[:3]:
        repo.add_entry(cid, START + timedelta(days=1), 600)     # 3/4
    repo.add_entry(ids[0], START + timedelta(days=2), 300)      # çalıştı ama hiçbiri bitmedi
    on(3)
    result = stats.climb()
    assert outcomes(result) == ["partial", "partial", "stay", "open"]
    assert [d["position"] for d in result["days"]] == [0.25, 1.0, 1.0, 1.0]
    assert [d["met"] for d in result["days"][:3]] == [1, 3, 0]
    # Bugün bir hedef bitince çeyrek adım hemen görünür; gün yine açık sayılır.
    repo.add_entry(ids[1], START + timedelta(days=3), 600)
    today = stats.climb()
    assert today["days"][-1]["outcome"] == "partial" and today["position"] == 1.25
    assert today["last_outcome"] == "stay"
    # Kalan günler hesabı bugünü bir kez sayar.
    assert today["days_left"] == CLIMB_STEPS - 3
    assert today["makeup_days"] == max(0, -(-(CLIMB_STEPS - 1.0 - today["days_left"]) // 1))


def test_a_fall_that_hits_the_bottom_reports_how_far_it_really_went(world):
    repo, stats, on = world
    ids = [repo.add_challenge(f"Hedef {n}", "seconds", 600, START) for n in range(4)]
    repo.add_entry(ids[0], START, 600)                          # ¼ adım
    on(2)                                                       # dün (START+1) hiç çalışılmadı
    result = stats.climb()
    assert result["fell_yesterday"] and result["fell_by"] == 0.25 and result["position"] == 0
