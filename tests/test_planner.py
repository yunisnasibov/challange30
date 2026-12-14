"""1.7: haftada X gün hedefleri ve görevler."""
from datetime import date, datetime, timedelta

import pytest

from challenge30.database import Repository
from challenge30.planner import due_text, group_tasks, habit_summary, habit_week_text, task_summary


@pytest.fixture
def repo(tmp_path):
    result = Repository(tmp_path / "veri.sqlite3")
    yield result
    result.close()


def test_habit_counts_week_month_year_and_weekly_streak(repo):
    # 19 Kasım 2026 perşembe; haftada 3 kez spor.
    habit = repo.add_habit("Spor", 3, date(2026, 11, 19), "#5FE0C2")
    done = [date(2026, 11, 19), date(2026, 11, 20), date(2026, 11, 22),     # 1. hafta: 3 (tuttu)
            date(2026, 11, 24), date(2026, 11, 26),                         # 2. hafta: 2 (tutmadı)
            date(2026, 11, 30), date(2026, 12, 2), date(2026, 12, 4),       # 3. hafta: 3 (tuttu)
            date(2026, 12, 7), date(2026, 12, 9), date(2026, 12, 10),       # 4. hafta: 3 (tuttu)
            date(2026, 12, 14)]                                             # bu hafta: 1
    for day in done:
        repo.set_habit_day(habit, day, True)
    today = date(2026, 12, 16)                                              # çarşamba
    s = habit_summary(repo.get_habit(habit), repo.habit_days(habit), today)
    assert s["week"]["count"] == 1 and s["week"]["left"] == 2 and not s["week"]["done"]
    assert s["week"]["days_left"] == 5                                      # çar (bugün) – paz
    assert s["month"]["count"] == 6 and s["year"]["count"] == 12 and s["total"] == 12
    # Aralık'ta başlayan biten haftalar: 30 Kasım haftası Kasım'a sayılır; 7 Aralık haftası tuttu.
    assert (s["month"]["weeks_hit"], s["month"]["weeks"]) == (1, 1)
    assert s["streak"] == 2                                                 # son iki biten hafta tuttu
    nov = next(m for m in s["months"] if m["month"] == 11)
    assert nov["count"] == 6 and (nov["weeks_hit"], nov["weeks"]) == (2, 3)
    assert habit_week_text(s) == "2 gün daha · haftanın bitmesine 5 gün"
    # Bu hafta da tutunca seri 3 olur.
    repo.set_habit_day(habit, date(2026, 12, 15), True)
    repo.set_habit_day(habit, date(2026, 12, 16), True)
    s = habit_summary(repo.get_habit(habit), repo.habit_days(habit), today)
    assert s["week"]["done"] and s["streak"] == 3 and s["today_done"]
    assert habit_week_text(s) == "Bu haftanın hedefi tamam"


def test_habit_day_can_be_undone_and_not_before_start(repo):
    habit = repo.add_habit("Spor", 3, date(2026, 11, 19))
    repo.set_habit_day(habit, date(2026, 11, 20), True)
    repo.set_habit_day(habit, date(2026, 11, 20), True)                     # iki kez basmak tek gün
    assert repo.habit_days(habit) == {date(2026, 11, 20)}
    repo.set_habit_day(habit, date(2026, 11, 20), False)
    assert repo.habit_days(habit) == set()
    with pytest.raises(ValueError):
        repo.set_habit_day(habit, date(2026, 11, 18), True)
    with pytest.raises(ValueError):
        repo.add_habit("Spor", 8, date(2026, 11, 19))


def test_habit_week_that_cannot_be_reached_says_so(repo):
    habit = repo.add_habit("Spor", 3, date(2026, 12, 7))
    s = habit_summary(repo.get_habit(habit), set(), date(2026, 12, 12))     # cumartesi, 0 / 3
    assert s["week"]["days_left"] == 2 and "yetişmiyor" in habit_week_text(s)


def test_habit_edit_archive_and_delete(repo):
    habit = repo.add_habit("Spor", 3, date(2026, 11, 19))
    repo.set_habit_day(habit, date(2026, 11, 20), True)
    repo.edit_habit(habit, "Koşu", 4, "#78A9FF")
    assert repo.get_habit(habit)["name"] == "Koşu" and repo.get_habit(habit)["per_week"] == 4
    repo.set_habit_archived(habit, True)
    assert repo.list_habits() == [] and len(repo.list_habits(True)) == 1
    repo.delete_habit(habit)
    assert repo.list_habits(True) == [] and repo.habit_days(habit) == set()


def test_tasks_are_grouped_by_deadline_and_summarised(repo):
    now = datetime(2026, 12, 12, 16, 0)                                     # cumartesi
    late = repo.add_task("Fizik ödevi", "ders", date(2026, 12, 10))
    passed = repo.add_task("Toplantı notu", "is", date(2026, 12, 12), "09:00")
    today = repo.add_task("Fatura", "kisisel", date(2026, 12, 12), "18:00")
    tomorrow = repo.add_task("Okuma", "ders", date(2026, 12, 13))
    later = repo.add_task("Teklif", "is", date(2026, 12, 20), "10:30", "Müşteri A")
    groups = group_tasks(repo.list_tasks(), now)
    assert [t["id"] for t in groups["overdue"]] == [late, passed]
    assert [t["id"] for t in groups["today"]] == [today]
    assert [t["id"] for t in groups["tomorrow"]] == [tomorrow]
    assert [t["id"] for t in groups["later"]] == [later] and groups["week"] == []
    assert due_text(repo.get_task(late), now) == "2 gün gecikti"
    assert due_text(repo.get_task(today), now) == "Bugün 18:00"
    assert due_text(repo.get_task(later), now) == "8 gün kaldı · 20.12 10:30"
    repo.set_task_done(late, True, datetime(2026, 12, 12, 10, 0))           # geç bitti
    repo.set_task_done(today, True, datetime(2026, 12, 12, 15, 0))          # zamanında
    summary = task_summary(repo.list_tasks(), date(2026, 12, 12))
    assert summary["month"] == {"done": 2, "on_time": 1} and summary["year_stats"]["done"] == 2
    assert summary["open"] == 3 and summary["overdue"] == 0                 # 12'si bugün, geciken sayılmaz
    assert [t["id"] for t in group_tasks(repo.list_tasks(), now)["done"]] == [today, late]
    repo.set_task_done(today, False)
    assert repo.get_task(today)["done_at"] is None
    repo.edit_task(later, "Teklif gönder", "is", date(2026, 12, 21), None, "")
    assert repo.get_task(later)["due_time"] is None and repo.get_task(later)["title"] == "Teklif gönder"
    repo.delete_task(tomorrow)
    assert repo.get_task(tomorrow) is None
    with pytest.raises(ValueError):
        repo.add_task("", "ders", date(2026, 12, 12))
    with pytest.raises(ValueError):
        repo.add_task("X", "spor", date(2026, 12, 12))
    with pytest.raises(ValueError):
        repo.add_task("X", "ders", date(2026, 12, 12), "25:00")


def test_extra_tables_survive_reopen_backup_check_and_reset(repo, tmp_path):
    habit = repo.add_habit("Spor", 3, date(2026, 11, 19))
    repo.set_habit_day(habit, date(2026, 11, 20), True)
    repo.add_task("Ödev", "ders", date(2026, 12, 20))
    path = repo.path
    repo.close()
    again = Repository(path)                                                # doğrulama ek tabloları kabul eder
    assert len(again.list_habits()) == 1 and len(again.list_tasks()) == 1
    again.erase_all()
    assert again.list_habits(True) == [] and again.list_tasks() == []
    again.close()


def test_habit_windows_for_hesap(repo):
    # 19 Kasım'dan beri haftada 3 gün; bugün 12 Aralık cumartesi.
    habit = repo.add_habit("Spor", 3, date(2026, 11, 19), "#5FE0C2")
    for day in (date(2026, 11, 19), date(2026, 11, 21), date(2026, 11, 24), date(2026, 11, 26), date(2026, 11, 28),
                date(2026, 12, 1), date(2026, 12, 3), date(2026, 12, 8), date(2026, 12, 10), date(2026, 12, 12)):
        repo.set_habit_day(habit, day, True)
    w = habit_summary(repo.get_habit(habit), repo.habit_days(habit), date(2026, 12, 12))["windows"]
    assert (w["week"]["done"], w["week"]["target"]) == (3, 3)
    # Aralık: 31 günde 3×31/7 ≈ 13 gün; 12 güne kadar ≈ 5 gün gerekiyordu, 5 yapıldı.
    assert (w["month"]["done"], w["month"]["due"], w["month"]["target"], w["month"]["remaining"]) == (5, 5, 13, 8)
    assert (w["month"]["weeks_hit"], w["month"]["weeks"]) == (1, 2)
    # Yıl başlangıçtan (19 Kasım) sayılır: 43 günde ≈ 18 gün.
    assert (w["year"]["done"], w["year"]["target"]) == (10, 18)
    assert w["period"]["done"] == 10 and w["period"]["start"] == date(2026, 11, 19)
    # Gelecekte başlayan hedef: henüz aralık yok.
    later = repo.add_habit("Yüzme", 2, date(2026, 12, 20), "#78A9FF")
    w = habit_summary(repo.get_habit(later), [], date(2026, 12, 12))["windows"]
    assert not w["month"]["active"] and w["month"]["target"] == 0


def test_habit_period_window_follows_the_goals_30_days(repo):
    habit = repo.add_habit("İdman", 3, date(2026, 12, 12), "#5FE0C2")
    for day in (date(2026, 12, 12), date(2026, 12, 13), date(2026, 12, 14)):
        repo.set_habit_day(habit, day, True)
    # Hedefler 14 Aralık'ta yeniden başlatıldı: dönem 14.12 – 12.01.
    period = (date(2026, 12, 14), date(2027, 1, 12))
    w = habit_summary(repo.get_habit(habit), repo.habit_days(habit), date(2026, 12, 14), period)["windows"]["period"]
    assert (w["start"], w["end"]) == period
    assert w["done"] == 1 and w["target"] == 13 and w["due"] == 0 and w["remaining"] == 12   # 3 × 30 / 7 ≈ 13
