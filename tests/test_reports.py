from datetime import date, datetime, timedelta

import pytest

from challenge30.database import Repository
from challenge30.domain import WorkdayService
from challenge30.reports import StatsService, completion_percent, is_complete


@pytest.fixture
def repo(tmp_path):
    repository = Repository(tmp_path / "challenge30.sqlite3")
    yield repository
    repository.close()


def stats_on(repo, work_date):
    return StatsService(repo, now=lambda: datetime.combine(work_date, datetime.min.time()).replace(hour=12))


def challenge(repo, name="Kodlama", unit="seconds", target=3600, start=date(2026, 1, 5), weekdays=None):
    return repo.add_challenge(name, unit, target, start, list(range(7)) if weekdays is None else weekdays, "#55CABB")


def test_equal_weight_and_actual_duration_are_independent(repo):
    day = date(2026, 1, 5)
    trading = challenge(repo, "Trading", target=14400)
    coding = challenge(repo, "Kodlama", target=14400)
    pages = challenge(repo, "Kitap", "pages", 10)
    checked = challenge(repo, "Alışkanlık", "check", 1)
    repo.add_entry(trading, day, 18000)
    repo.add_entry(coding, day, 7200)
    repo.add_entry(pages, day, 5)
    repo.add_entry(checked, day, 1)
    repo.record_session(pages, datetime(2026, 1, 5, 12), datetime(2026, 1, 5, 12, 10), 600)

    result = stats_on(repo, day).day(day)
    assert result["completion"] == pytest.approx(75)
    assert result["eligible"] == 4
    assert result["completed"] == 2
    assert result["actual_seconds"] == pytest.approx(25800)
    assert result["extra_seconds"] == pytest.approx(3600)
    book = next(d for d in result["details"] if d["challenge_id"] == pages)
    assert book["actual"] == 5
    assert book["actual_seconds"] == 600


def test_same_day_unit_change_keeps_recorded_work_in_all_report_totals(repo):
    day=date(2026,1,5); cid=challenge(repo)
    repo.add_entry(cid,day,1800)
    repo.edit_challenge(cid,unit='pages',target=10,effective_date=day)
    repo.add_entry(cid,day,5)
    result=stats_on(repo,day).report(day,day)
    summary=next(x for x in result['challenges'] if x['challenge_id']==cid)
    assert result['completion']==50
    assert result['total_seconds']==summary['total_seconds']==1800
    assert summary['actual_by_unit']=={'seconds':1800,'pages':5}
    assert summary['actual'] is None
    assert sum(x['total_seconds'] for x in result['weekday'])==1800


def test_future_records_keep_date_range_totals_consistent_without_completing_goals(repo):
    day=date(2026,1,5); cid=challenge(repo)
    repo.add_entry(cid,day,900); repo.add_entry(cid,day+timedelta(days=1),1800)
    result=stats_on(repo,day).report(day,day+timedelta(days=1))
    assert result['total_seconds']==2700
    assert result['completion']==25
    assert result['daily'][1]['completion'] is None
    assert sum(d['actual_seconds'] for d in result['daily'])==result['total_seconds']
    assert sum(c['total_seconds'] for c in result['challenges'])==result['total_seconds']
    assert sum(w['total_seconds'] for w in result['weekday'])==result['total_seconds']


@pytest.mark.parametrize("future_amount", [0, 600])
def test_future_weekdays_do_not_dilute_elapsed_workday_average(repo, future_amount):
    today = date(2026, 1, 5)  # Monday.
    future_monday = today + timedelta(days=7)
    cid = challenge(repo)
    repo.add_entry(cid, today, 3600)
    if future_amount:
        repo.add_entry(cid, future_monday, future_amount)
    service = stats_on(repo, today)
    report = service.report(today, future_monday)
    monday = report["weekday"][today.weekday()]
    assert monday["days"] == 2
    assert monday["elapsed_days"] == 1
    assert monday["average_seconds"] == 3600
    assert monday["total_seconds"] == report["total_seconds"] == 3600 + future_amount
    assert sum(row["total_seconds"] for row in report["weekday"]) == report["total_seconds"]
    entirely_future = service.report(future_monday, future_monday)["weekday"][today.weekday()]
    assert entirely_future["elapsed_days"] == 0
    assert entirely_future["average_seconds"] == 0
    assert entirely_future["total_seconds"] == future_amount


def test_thirty_day_report_matches_independent_daily_goal_calculation(repo):
    start=date(2026,1,5)
    ids=[challenge(repo,'Uzun çalışma',target=14400,weekdays=[0,1,2,3,4]),
         challenge(repo,'Kısa çalışma',target=900,weekdays=[0,2,4,5]),
         challenge(repo,'Okuma','pages',12,weekdays=[0,1,2,3,4,5,6])]
    expected=[]; actual_seconds=0
    for index in range(30):
        day=start+timedelta(days=index); rates=[]
        for position,cid in enumerate(ids):
            goal=repo.day_goal(cid,day); value=goal['target']*((index+position)%5)/3
            if value:repo.add_entry(cid,day,value)
            if goal['unit']=='seconds':actual_seconds+=value
            if not goal['rest']:rates.append(min(value/goal['target'],1)*100)
        expected.append(sum(rates)/len(rates) if rates else None)
    result=stats_on(repo,start+timedelta(days=30)).report(start,start+timedelta(days=29))
    assert [d['completion'] for d in result['daily']]==pytest.approx(expected)
    assert all(0<=d['completion']<=100 for d in result['daily'])
    assert result['completion']==pytest.approx(sum(expected)/30)
    assert result['total_seconds']==pytest.approx(actual_seconds)
    assert sum(c['total_seconds'] for c in result['challenges'])==pytest.approx(actual_seconds)
    assert sum(w['total_seconds'] for w in result['weekday'])==pytest.approx(actual_seconds)


def test_rest_future_and_inactive_goals_are_excluded(repo):
    day = date(2026, 1, 5)
    active = challenge(repo, target=3600)
    rest = challenge(repo, "Dinlenme", weekdays=[1, 2, 3, 4, 5, 6])
    challenge(repo, "Gelecek", start=day + timedelta(days=1))
    challenge(repo, "Bitmiş", start=day - timedelta(days=31))
    repo.add_entry(active, day, 1800)
    repo.add_entry(rest, day, 600)
    service = stats_on(repo, day)
    result = service.day(day)
    assert result["completion"] == 50
    assert result["eligible"] == 1
    assert result["actual_seconds"] == 2400
    assert len(result["details"]) == 2
    assert service.day(day + timedelta(days=1))["completion"] is None
    assert service.day(day + timedelta(days=1))["eligible"] == 0


def test_streak_skips_rest_days_and_is_recalculated_after_correction(repo):
    cid = challenge(repo, weekdays=[0, 1, 2, 3, 4])
    for value in [5, 6, 8, 9, 12]:
        repo.add_entry(cid, date(2026, 1, value), 3600)
    service = stats_on(repo, date(2026, 1, 12))
    assert service.streak(cid) == {"current": 3, "longest": 3}
    assert service.streak() == {"current": 3, "longest": 3}
    repo.add_entry(cid, date(2026, 1, 7), 3600)
    assert service.streak(cid) == {"current": 6, "longest": 6}


def test_overall_streak_requires_every_eligible_challenge(repo):
    first = challenge(repo, "Birinci")
    second = challenge(repo, "İkinci")
    for value in [5, 6, 7]:
        repo.add_entry(first, date(2026, 1, value), 3600)
    for value in [5, 7]:
        repo.add_entry(second, date(2026, 1, value), 3600)
    service = stats_on(repo, date(2026, 1, 7))
    assert service.streak(first) == {"current": 3, "longest": 3}
    assert service.streak(second) == {"current": 1, "longest": 1}
    assert service.streak() == {"current": 1, "longest": 1}


def test_open_current_day_does_not_break_streak_but_closing_does(repo):
    cid = challenge(repo)
    for value in [5, 6, 7]:
        repo.add_entry(cid, date(2026, 1, value), 3600)
    current = date(2026, 1, 8)
    service = stats_on(repo, current)
    assert service.streak() == {"current": 3, "longest": 3}
    assert service.report(current, current)["missed_days"] == 0
    WorkdayService(repo).close_day(datetime(2026, 1, 8, 12))
    assert service.streak() == {"current": 0, "longest": 3}
    assert service.report(current, current)["missed_days"] == 1


def test_previous_period_has_equivalent_inclusive_span(repo):
    cid = challenge(repo, start=date(2026, 1, 1))
    for value in range(1, 15):
        repo.add_entry(cid, date(2026, 1, value), value * 60)
    report = stats_on(repo, date(2026, 1, 20)).report(date(2026, 1, 8), date(2026, 1, 14))
    assert report["previous_start"] == date(2026, 1, 1)
    assert report["previous_end"] == date(2026, 1, 7)
    assert report["previous_seconds"] == 28 * 60
    assert report["total_seconds"] == 77 * 60
    assert report["change_percent"] == pytest.approx(175)
    assert report["most_worked"]["challenge_id"] == cid
    assert sum(w["total_seconds"] for w in report["weekday"]) == report["total_seconds"]
    assert report["missed_days"] == 7


@pytest.mark.parametrize("start,end", [
    (date(2026, 1, 5), date(2026, 1, 5)),
    (date(2026, 1, 5), date(2026, 1, 11)),
    (date(2026, 1, 1), date(2026, 1, 31)),
    (date(2026, 1, 1), date(2026, 12, 31)),
    (date(2026, 1, 3), date(2026, 2, 7)),
])
def test_daily_weekly_monthly_yearly_and_custom_ranges(repo, start, end):
    # Örnek hedefler gerçek bugünde başlar; aralık o güne denk gelirse sonucu bozmasın.
    for seeded in repo.list_challenges(True):
        repo.delete_challenge(seeded["id"])
    cid = challenge(repo, target=60)
    repo.add_entry(cid, date(2026, 1, 5), 60)
    report = stats_on(repo, date(2026, 12, 31)).report(start, end)
    assert len(report["daily"]) == (end - start).days + 1
    assert report["daily"][0]["date"] == start
    assert report["daily"][-1]["date"] == end
    assert report["total_seconds"] == 60
    assert report["completed_days"] == 1
    eligible_count = sum(d["eligible"] > 0 for d in report["daily"])
    assert report["completion"] == pytest.approx(100 / eligible_count)


def test_empty_report_and_invalid_range(repo):
    service = stats_on(repo, date(2026, 1, 10))
    result = service.report(date(2026, 1, 1), date(2026, 1, 10))
    assert result["completion"] is None
    assert result["streak"] == {"current": 0, "longest": 0}
    assert result["most_worked"] is None
    assert result["change_percent"] is None
    assert result["missed_days"] == result["rest_days"] == 0
    with pytest.raises(ValueError, match="Başlangıç"):
        service.report(date(2026, 1, 10), date(2026, 1, 1))


def test_reports_use_persisted_records_after_restart(tmp_path):
    path = tmp_path / "persistent.sqlite3"
    repo = Repository(path)
    cid = challenge(repo)
    repo.add_entry(cid, date(2026, 1, 5), 4200)
    repo.close()
    reopened = Repository(path)
    try:
        result = stats_on(reopened, date(2026, 1, 5)).day(date(2026, 1, 5))
        assert result["actual_seconds"] == 4200
        assert result["extra_seconds"] == 600
        assert result["completion"] == 100
    finally:
        reopened.close()


def test_archiving_keeps_historical_goals_and_actual_work(repo):
    cid = challenge(repo)
    repo.add_entry(cid, date(2026, 1, 5), 3600)
    repo.add_entry(cid, date(2026, 1, 6), 1200)
    repo.archive_challenge(cid, effective_date=date(2026, 1, 6))
    service = stats_on(repo, date(2026, 1, 7))
    assert service.day(date(2026, 1, 5))["completion"] == 100
    assert service.day(date(2026, 1, 6))["completion"] is None
    assert service.day(date(2026, 1, 6))["actual_seconds"] == 1200
    assert service.report(date(2026, 1, 5), date(2026, 1, 7))["total_seconds"] == 4800


def test_historical_goal_units_are_kept_separate(repo):
    cid = challenge(repo)
    repo.add_entry(cid, date(2026, 1, 5), 1800)
    repo.edit_challenge(cid, unit="pages", target=10, effective_date=date(2026, 1, 6))
    repo.add_entry(cid, date(2026, 1, 6), 10)
    repo.record_session(cid, datetime(2026, 1, 6, 12), datetime(2026, 1, 6, 12, 10), 600)
    report = stats_on(repo, date(2026, 1, 6)).report(date(2026, 1, 5), date(2026, 1, 6))
    summary = next(s for s in report["challenges"] if s["challenge_id"] == cid)
    assert summary["completion"] == 75
    assert summary["total_seconds"] == 2400
    assert summary["actual"] is None
    assert summary["actual_by_unit"] == {"seconds": 2400, "pages": 10}
    assert summary["unit"] == "mixed"


def test_each_report_uses_fresh_inputs_without_mutating_prior_results(repo):
    cid = challenge(repo)
    work_date = date(2026, 1, 5)
    service = stats_on(repo, date(2026, 1, 6))
    before = service.report(work_date, work_date)
    entry = repo.add_entry(cid, work_date, 3600)
    after = service.report(work_date, work_date)
    assert before["completion"] == 0
    assert before["total_seconds"] == 0
    assert after["completion"] == 100
    assert after["total_seconds"] == 3600
    repo.delete_entry(entry)
    assert service.report(work_date, work_date)["total_seconds"] == 0
    assert after["total_seconds"] == 3600


@pytest.mark.parametrize("unit,target,amount,count", [
    ("pages", 0.9, 0.3, 3),
    ("seconds", 0.13 * 60, 0.01 * 60, 13),
    ("seconds", 1.8, 0.6, 3),
])
def test_decimal_arithmetic_equality_completes_goal_day_and_streak(repo, unit, target, amount, count):
    work_date = date(2026, 1, 5)
    cid = challenge(repo, unit=unit, target=target)
    for _ in range(count):
        repo.add_entry(cid, work_date, amount)
    result = stats_on(repo, work_date + timedelta(days=1)).report(work_date, work_date)
    detail = result["daily"][0]["details"][0]
    assert detail["actual"] < target  # Reproduce the original representation difference.
    assert detail["completion"] == result["completion"] == 100
    assert result["daily"][0]["completed"] == 1
    assert result["completed_days"] == 1
    assert result["missed_days"] == 0
    assert result["challenges"][0]["completed_days"] == 1
    assert result["streak"] == {"current": 1, "longest": 1}
    assert result["challenges"][0]["streak"] == result["streak"]
    assert is_complete(detail["completion"])


@pytest.mark.parametrize("target,actual", [(3600, 3599), (0.9, 0.9 * (1 - 1e-9)), (1e-15, 0)])
def test_real_shortfall_remains_incomplete_at_every_scale(repo, target, actual):
    work_date = date(2026, 1, 5)
    cid = challenge(repo, unit="pages", target=target)
    if actual:
        repo.add_entry(cid, work_date, actual)
    result = stats_on(repo, work_date + timedelta(days=1)).report(work_date, work_date)
    assert result["completion"] < 100
    assert result["completed_days"] == 0
    assert result["missed_days"] == 1
    assert result["challenges"][0]["completed_days"] == 0
    assert result["streak"] == {"current": 0, "longest": 0}
    assert not is_complete(completion_percent(actual, target))


@pytest.mark.parametrize("day_offset,closed,missed,current", [
    (0, False, 0, 1),
    (0, True, 1, 0),
    (1, False, 1, 0),
])
def test_tiny_incomplete_goal_cannot_complete_overall_day_or_streak(
        repo, day_offset, closed, missed, current):
    first_day = date(2026, 1, 5)
    work_date = first_day + timedelta(days=1)
    first = challenge(repo, "Küçük fark", unit="pages", target=1)
    second = challenge(repo, "Tamamlanan", unit="pages", target=1)
    for cid in (first, second):
        repo.add_entry(cid, first_day, 1)
    repo.add_entry(first, work_date, 1 - 1.5e-12)
    repo.add_entry(second, work_date, 1)
    if closed:
        WorkdayService(repo).close_day(datetime(2026, 1, 6, 12))

    service = stats_on(repo, work_date + timedelta(days=day_offset))
    result = service.report(work_date, work_date)
    day = result["daily"][0]
    details = {detail["challenge_id"]: detail for detail in day["details"]}
    summaries = {summary["challenge_id"]: summary for summary in result["challenges"]}
    # The old second tolerance accepted the mean although the first goal failed.
    assert 0 < 100 - day["completion"] < 1e-10
    assert not is_complete(details[first]["completion"])
    assert is_complete(details[second]["completion"])
    assert day["eligible"] == 2
    assert day["completed"] == 1
    assert day["complete"] is False
    assert not is_complete(day["completion"])
    assert not is_complete(result["completion"])
    weekday = result["weekday"][work_date.weekday()]
    assert not is_complete(weekday["completion"])
    assert result["completed_days"] == 0
    assert result["missed_days"] == missed
    assert summaries[first]["completed_days"] == 0
    assert summaries[first]["missed_days"] == missed
    assert summaries[second]["completed_days"] == 1
    assert summaries[second]["missed_days"] == 0
    assert result["streak"] == summaries[first]["streak"] == {"current": current, "longest": 1}
    assert summaries[second]["streak"] == {"current": 2, "longest": 2}
    assert service.streaks()[None] == result["streak"]


def test_completion_percentage_does_not_apply_amount_tolerance_twice():
    assert completion_percent(0.3 + 0.3 + 0.3, 0.9) == 100
    assert is_complete(100)
    assert not is_complete(100 - 5e-11)
    assert not is_complete(None)


def test_all_streaks_reuse_one_history_calculation_and_remain_fresh(repo, monkeypatch):
    first = challenge(repo, "Birinci")
    second = challenge(repo, "İkinci", weekdays=[0, 1, 2, 3, 4])
    for day in (5, 6, 7):
        repo.add_entry(first, date(2026, 1, day), 3600)
    repo.add_entry(second, date(2026, 1, 5), 3600)
    repo.add_entry(second, date(2026, 1, 7), 3600)
    service = stats_on(repo, date(2026, 1, 7))
    original = service._calculation
    calls = []

    def counted(*args, **kwargs):
        calls.append((args, kwargs))
        return original(*args, **kwargs)

    monkeypatch.setattr(service, "_calculation", counted)
    before = service.streaks()
    assert len(calls) == 1
    assert before[first] == {"current": 3, "longest": 3}
    assert before[second] == before[None] == {"current": 1, "longest": 1}
    assert all(value == {"current": 0, "longest": 0}
               for cid, value in before.items() if cid not in (first, second, None))
    repo.add_entry(second, date(2026, 1, 6), 3600)
    after = service.streaks(date(2026, 1, 7))
    assert len(calls) == 2
    assert after[second] == after[None] == {"current": 3, "longest": 3}
    assert before[second]["current"] == 1


def test_days_before_the_first_record_do_not_dilute_averages(repo):
    start = date(2026, 1, 15)                      # Thursday: the app is first used on this day
    cid = challenge(repo, start=start)
    repo.add_entry(cid, start, 1800)
    repo.add_entry(cid, start + timedelta(days=1), 3600)
    today = start + timedelta(days=2)
    service = stats_on(repo, today)
    assert service.first_day() == start
    report = service.report(date(2026, 1, 1), today)
    assert report["first_day"] == start and report["tracked_days"] == 3
    assert [d["before_start"] for d in report["daily"]] == [True] * 14 + [False] * 3
    thursday = report["weekday"][start.weekday()]
    # Three Thursdays fall in the range, but only one of them was a day in use.
    assert thursday["days"] == 3 and thursday["elapsed_days"] == 1 and thursday["average_seconds"] == 1800
    assert report["total_seconds"] / report["tracked_days"] == 1800


def test_first_day_follows_the_earliest_record_and_is_empty_without_data(repo):
    service = stats_on(repo, date(2026, 1, 5))
    for existing in repo.list_challenges(include_archived=True):
        assert service.first_day() <= date.fromisoformat(repo.periods(existing["id"])[0]["start_date"])
    repo.erase_all()
    assert service.first_day() is None
    report = service.report(date(2026, 1, 1), date(2026, 1, 5))
    assert report["tracked_days"] == 5 and not any(d["before_start"] for d in report["daily"])


def test_unfinished_current_day_is_left_out_of_the_completion_average(repo):
    cid = challenge(repo)
    repo.add_entry(cid, date(2026, 1, 5), 3600)
    repo.add_entry(cid, date(2026, 1, 6), 1800)
    today = date(2026, 1, 7)
    service = stats_on(repo, today)
    report = service.report(date(2026, 1, 5), today)
    assert report["completion"] == 75 and report["completion_days"] == 2 and report["open_day_excluded"]
    assert report["challenges"][0]["completion"] == 75
    # Bugün tek başınaysa kendi yüzdesiyle görünür; tamamlanınca ortalamaya girer.
    alone = service.report(today, today)
    assert alone["completion"] == 0 and alone["completion_days"] == 1 and not alone["open_day_excluded"]
    repo.add_entry(cid, today, 3600)
    done = service.report(date(2026, 1, 5), today)
    assert done["completion_days"] == 3 and not done["open_day_excluded"]
    assert done["completion"] == pytest.approx(250 / 3)
    repo.delete_entry(repo.entries(cid, today)[0]["id"])
    WorkdayService(repo).close_day(datetime(2026, 1, 7, 12))
    closed = service.report(date(2026, 1, 5), today)
    assert closed["completion"] == 50 and closed["completion_days"] == 3


def test_accounts_compare_what_was_due_with_what_was_done(repo):
    start = date(2026, 3, 2)                                  # Monday
    cid = repo.add_challenge("İngilizce", "seconds", 7200, start, [0, 1, 2, 3, 4, 5])   # Sunday rests
    for existing in repo.list_challenges():
        if existing["id"] != cid:
            repo.archive_challenge(existing["id"], start - timedelta(days=400))
    repo.add_entry(cid, start, 7200)                          # Mon full
    repo.add_entry(cid, start + timedelta(days=1), 3600)      # Tue half
    repo.add_entry(cid, start + timedelta(days=3), 1800)      # Wed empty, Thu (today) started
    today = start + timedelta(days=3)
    result = stats_on(repo, today).accounts()
    assert result["today"] == today and [g["name"] for g in result["goals"]] == ["İngilizce"]
    goal = result["goals"][0]
    week = goal["windows"]["week"]
    assert (week["start"], week["end"]) == (start, start + timedelta(days=6))
    assert week["target"] == 6 * 7200 and week["done"] == 12600
    # Biten üç gün (3 × 2 sa) + bugün yapılan yarım saat kadarı gerekirdi.
    assert week["due"] == 3 * 7200 + 1800 and week["difference"] == -10800
    assert week["remaining"] == 6 * 7200 - 12600 and week["days_left"] == 3
    assert week["pace_needed"] == pytest.approx((6 * 7200 - 12600) / 3)
    assert week["catch_up"] == pytest.approx(3600) and week["elapsed_days"] == 3
    assert week["average"] == pytest.approx(3600)             # 10800 sn / 3 biten gün
    assert week["forecast"] == pytest.approx(10800 + 3600 * 3)
    month = goal["windows"]["month"]
    assert (month["start"], month["end"]) == (start, date(2026, 3, 31))     # hedefin ilk gününden önceye gitmez
    assert month["target"] == 26 * 7200 and month["difference"] == -10800
    period = goal["windows"]["period"]
    assert (period["start"], period["end"]) == (start, start + timedelta(days=29))
    assert goal["balance"] == -10800 and goal["carried"] == 0
    # Açık, dönemin kalan çalışma günlerine (bugün dahil 23 gün) yayılır.
    assert period["days_left"] == 23 and goal["suggestion"] == pytest.approx(10800 / 23)
    year = goal["windows"]["year"]
    # Yıl dönemle kesilmez: dönemden sonrası aynı plan (pazartesi-cumartesi, 2 sa) sürerse diye sayılır.
    later = [start + timedelta(days=n) for n in range(30, (date(2026, 12, 31) - start).days + 1)]
    assert (year["start"], year["end"]) == (start, date(2026, 12, 31))
    assert year["target"] == 26 * 7200 + 7200 * sum(1 for d in later if d.weekday() < 6)
    assert year["projected_from"] == start + timedelta(days=30) and year["plan_end"] == date(2026, 12, 31)
    assert period["projected_from"] is None
    totals = result["totals"]["week"]
    assert totals["goals"] == 1 and totals["difference"] == -10800 and totals["target"] == 6 * 7200
    assert result["last_week"] is None                        # önceki hafta hedef yoktu


def test_accounts_turn_positive_with_surplus_and_keep_past_weeks_and_months(repo):
    start = date(2026, 2, 23)                                 # Monday
    cid = repo.add_challenge("Kodlama", "seconds", 3600, start)
    pages = repo.add_challenge("Okuma", "pages", 10, start)
    for existing in repo.list_challenges():
        if existing["id"] not in (cid, pages):
            repo.archive_challenge(existing["id"], start - timedelta(days=400))
    for index in range(7):                                    # the whole first week, one hour extra on Friday
        repo.add_entry(cid, start + timedelta(days=index), 3600 + (3600 if index == 4 else 0))
    repo.add_entry(pages, start, 10)
    today = date(2026, 3, 3)                                  # Tuesday of the second week
    result = stats_on(repo, today).accounts()
    coding = next(g for g in result["goals"] if g["name"] == "Kodlama")
    assert coding["balance"] == 0                             # Monday of week two was empty: the saved hour paid for it
    assert coding["suggestion"] is None
    assert coding["windows"]["week"]["difference"] == -3600   # ...but this week alone is an hour short
    reading = next(g for g in result["goals"] if g["name"] == "Okuma")
    assert reading["unit"] == "pages" and reading["balance"] == -70
    assert result["totals"]["week"]["goals"] == 1             # toplamlar yalnız süre hedeflerini toplar
    last = result["last_week"]
    assert (last["start"], last["end"]) == (start, start + timedelta(days=6))
    assert last["total_seconds"] == 8 * 3600 and last["best_day"] == start + timedelta(days=4)
    assert last["best_seconds"] == 7200 and last["goal_days"] == 7 and last["full_days"] == 1
    assert {(g["name"], g["target"], g["done"]) for g in last["goals"]} == {
        ("Kodlama", 7 * 3600, 8 * 3600), ("Okuma", 70, 10)}
    months = result["months"]
    # Süren ay (Mart) "Bu ay"da izlenir; arşivde yalnız biten aylar durur.
    assert [(m["year"], m["month"], m["current"]) for m in months] == [(2026, 2, False)]
    february = months[0]
    assert (february["start"], february["end"]) == (start, date(2026, 2, 28))
    assert february["target_seconds"] == 6 * 3600 and february["done_seconds"] == 7 * 3600
    assert february["goal_days"] == 6 and february["full_days"] == 1
    assert coding["windows"]["month"]["start"] == date(2026, 3, 1) and coding["windows"]["month"]["done"] == 3600


def test_accounts_without_goals_or_before_the_start_are_empty(repo):
    for existing in repo.list_challenges():
        repo.archive_challenge(existing["id"], date(2020, 1, 1))
    service = stats_on(repo, date(2026, 3, 3))
    empty = service.accounts()
    assert empty["goals"] == [] and empty["last_week"] is None
    assert all(total["goals"] == 0 and total["target"] == 0 for total in empty["totals"].values())
    repo.add_challenge("Gelecek", "seconds", 3600, date(2026, 3, 10))
    waiting = service.accounts()["goals"][0]
    assert waiting["balance"] == 0 and waiting["suggestion"] is None
    assert all(window["target"] == 0 and window["done"] == 0 for window in waiting["windows"].values())


def test_week_and_month_restart_with_an_abandoned_period_but_the_year_keeps_everything(repo):
    start = date(2026, 3, 2)                                  # Monday
    cid = repo.add_challenge("Kodlama", "seconds", 3600, start)
    for existing in repo.list_challenges():
        if existing["id"] != cid:
            repo.archive_challenge(existing["id"], start - timedelta(days=400))
    for index in (0, 1, 2):
        repo.add_entry(cid, start + timedelta(days=index), 3600)
    repo.add_entry(cid, start + timedelta(days=3), 1800)
    restart = start + timedelta(days=9)                       # Wednesday of the second week: cut short
    service = stats_on(repo, restart)
    repo.restart_challenge(cid, restart)
    repo.add_entry(cid, restart, 3600)
    result = service.accounts()
    goal = result["goals"][0]
    assert goal["period_start"] == restart and goal["balance"] == 0
    # Yarıda bırakılan dönemin günleri bu haftanın ve ayın hesabında borç yazılmaz...
    week = goal["windows"]["week"]
    assert week["start"] == restart and week["done"] == 3600 and week["due"] == 3600 and week["difference"] == 0
    month = goal["windows"]["month"]
    assert month["start"] == restart and month["done"] == 3600 and month["difference"] == 0
    assert month["target"] == 21 * 3600                       # 11–31 Mart
    # ...ama yıl hesabı tam kayıttır: bırakılan dönemin açığı orada görünür.
    year = goal["windows"]["year"]
    assert year["start"] == start and year["done"] == 3 * 3600 + 1800 + 3600
    assert year["due"] == 10 * 3600 and year["difference"] == -(5 * 3600 + 1800)
    old = result["periods"]
    assert [(p["name"], p["start"], p["end"]) for p in old] == [("Kodlama", start, restart - timedelta(days=1))]
    assert old[0]["goal_days"] == 9 and old[0]["full_days"] == 3 and old[0]["filled_days"] == 0
    assert old[0]["target"] == 9 * 3600 and old[0]["done"] == 3 * 3600 + 1800


def test_a_period_that_ran_its_thirty_days_does_not_cut_the_calendar_accounts(repo):
    start = date(2026, 3, 2)
    cid = repo.add_challenge("Kodlama", "seconds", 3600, start)
    for existing in repo.list_challenges():
        if existing["id"] != cid:
            repo.archive_challenge(existing["id"], start - timedelta(days=400))
    repo.add_entry(cid, date(2026, 3, 30), 3600)              # Monday; Tuesday the 31st stays empty
    service = stats_on(repo, date(2026, 4, 2))                # Thursday
    repo.restart_challenge(cid, date(2026, 4, 1))             # the first period ended on 31 March
    repo.add_entry(cid, date(2026, 4, 1), 3600)
    goal = service.accounts()["goals"][0]
    week = goal["windows"]["week"]
    assert week["start"] == date(2026, 3, 30) and week["done"] == 2 * 3600
    assert week["due"] == 3 * 3600 and week["difference"] == -3600     # 31 Mart'ın açığı haftada durur
    assert goal["windows"]["month"]["start"] == date(2026, 4, 1)
    assert goal["balance"] == 0                               # yeni 30 gün ise temiz başlar
