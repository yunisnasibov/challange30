"""Haftada X gün hedefleri ve görevler için hesaplar. Qt yok; testler doğrudan çağırır.

Haftalık hedefler dağı, seriyi ve Hesap'ı etkilemez: kendi haftalık serileri ve aylık /
yıllık sayıları vardır. Görevler de ayrı durur; yalnız aylık ve yıllık özetleri vardır.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Iterable

MONTH_NAMES = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül",
               "Ekim", "Kasım", "Aralık"]
CATEGORY_NAMES = {"ders": "Ders", "is": "İş", "kisisel": "Kişisel"}
CATEGORY_COLORS = {"ders": "#C3A6FF", "is": "#78A9FF", "kisisel": "#5FE0C2"}


def _date(value: date | str) -> date:
    return value if isinstance(value, date) and not isinstance(value, datetime) else date.fromisoformat(str(value)[:10])


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def habit_summary(habit: dict, done_days: Iterable[date], today: date,
                  period: tuple[date, date] | None = None) -> dict[str, Any]:
    """Bir haftalık hedefin bugünkü durumu.

    * ``week``: bu haftanın (pazartesi-pazar) sayısı, hedef, kalan gün ve tamam mı
    * ``month`` / ``year``: bu ay ve bu yıl kaç gün yapıldı
    * ``month_weeks``: bu ay biten (ya da şimdiden tutan) haftalardan kaçında hedef tuttu
    * ``streak``: üst üste hedefi tutan hafta sayısı (bu hafta tuttuysa o da sayılır)
    * ``months``: başlangıçtan bugüne ay ay sayılar (en yeni önce)
    """
    start = _date(habit["start_date"])
    per_week = int(habit["per_week"])
    days = {d for d in done_days if start <= d <= today}
    this_week = week_start(today)
    week_days = sorted(d for d in days if this_week <= d <= today)
    week_count = len(week_days)
    days_left = 6 - today.weekday() + (0 if today in days else 1)   # bugün henüz yapılmadıysa o da sayılır

    def count(first: date, last: date) -> int:
        return sum(1 for d in days if first <= d <= last)

    def hit(monday: date) -> bool:
        return count(monday, monday + timedelta(days=6)) >= per_week

    # Haftalar: başlangıç haftasından bu haftaya kadar.
    weeks = []
    monday = week_start(start)
    while monday <= this_week:
        finished = monday < this_week
        weeks.append({"start": monday, "count": count(monday, monday + timedelta(days=6)),
                      "hit": hit(monday), "finished": finished})
        monday += timedelta(days=7)
    streak = 0
    current = weeks[-1] if weeks else None
    previous = [w for w in weeks if w["finished"]]
    for week in reversed(previous):
        if not week["hit"]:
            break
        streak += 1
    if current and current["hit"]:
        streak += 1
    month_first = today.replace(day=1)
    month_weeks = [w for w in weeks if month_first <= w["start"] <= today and (w["finished"] or w["hit"])]
    months = []
    cursor = start.replace(day=1)
    while cursor <= today:
        following = (cursor + timedelta(days=32)).replace(day=1)
        last = following - timedelta(days=1)
        in_month = [w for w in weeks if cursor <= w["start"] <= last and (w["finished"] or w["hit"])]
        months.append({"year": cursor.year, "month": cursor.month, "name": f"{MONTH_NAMES[cursor.month - 1]} {cursor.year}",
                       "count": count(cursor, last), "weeks_hit": sum(w["hit"] for w in in_month),
                       "weeks": len(in_month)})
        cursor = following
    months.reverse()

    def window(first: date, last: date) -> dict[str, Any]:
        """Hesap için bir aralık: yapılan, bugüne kadar gereken ve aralığın sonuna kadar gereken gün."""
        first = max(first, start)
        if first > last or first > today:
            return {"start": first, "end": last, "done": 0, "due": 0, "target": 0, "remaining": 0,
                    "weeks_hit": 0, "weeks": 0, "active": False}
        upto = min(today, last)

        def share(end: date) -> int:            # haftada X gün → bu kadar günde kaç gün (yarım yukarı)
            return int(per_week * ((end - first).days + 1) / 7 + 0.5)

        done = count(first, upto)
        whole_week = first == this_week and last == this_week + timedelta(days=6)
        target = per_week if whole_week else share(last)
        due = min(target, share(upto))
        inside = [w for w in weeks if first <= w["start"] + timedelta(days=6) and w["start"] <= upto
                  and (w["finished"] or w["hit"])]
        return {"start": first, "end": last, "done": done, "due": due, "target": target,
                "remaining": max(0, target - done), "weeks_hit": sum(w["hit"] for w in inside),
                "weeks": len(inside), "active": True}

    following_month = (month_first + timedelta(days=32)).replace(day=1)
    windows = {"week": window(this_week, this_week + timedelta(days=6)),
               "month": window(month_first, following_month - timedelta(days=1)),
               # Hedeflerin şimdiki 30 günlük dönemi (yoksa başladığından beri).
               "period": window(*period) if period else window(start, today),
               "year": window(date(today.year, 1, 1), date(today.year, 12, 31))}
    return {"id": habit["id"], "name": habit["name"], "color": habit["color"], "per_week": per_week,
            "start": start, "today_done": today in days,
            "week": {"start": this_week, "count": week_count, "target": per_week,
                     "done": week_count >= per_week, "left": max(0, per_week - week_count),
                     "days_left": days_left, "days": week_days},
            "month": {"name": MONTH_NAMES[today.month - 1], "count": count(month_first, today),
                      "weeks_hit": sum(w["hit"] for w in month_weeks), "weeks": len(month_weeks)},
            "year": {"year": today.year, "count": count(date(today.year, 1, 1), today)},
            "total": len(days), "streak": streak, "months": months, "weeks": weeks, "windows": windows}


def habit_week_text(summary: dict) -> str:
    """Kartlardaki kısa durum: 'Hafta tamam', '1 gün daha', 'Kalan 2 günde 3 gün gerek'."""
    week = summary["week"]
    if week["done"]:
        return "Bu haftanın hedefi tamam"
    if week["left"] > week["days_left"]:
        return f"Bu hafta yetişmiyor: {week['days_left']} günde {week['left']} gün gerekirdi"
    return f"{week['left']} gün daha · haftanın bitmesine {week['days_left']} gün"


def task_due(task: dict) -> datetime:
    """Görevin son anı: saat verilmediyse günün sonu."""
    day = _date(task["due_date"])
    if task.get("due_time"):
        hour, minute = (int(part) for part in task["due_time"].split(":"))
        return datetime(day.year, day.month, day.day, hour, minute)
    return datetime(day.year, day.month, day.day, 23, 59, 59)


def group_tasks(tasks: Iterable[dict], now: datetime, today: date | None = None) -> dict[str, list[dict]]:
    """Gecikenler · Bugün · Yarın · Bu hafta · Daha sonra · Bitenler (en yeni önce)."""
    today = today or now.date()
    groups: dict[str, list[dict]] = {key: [] for key in ("overdue", "today", "tomorrow", "week", "later", "done")}
    sunday = today + timedelta(days=6 - today.weekday())
    for task in tasks:
        if task.get("done_at"):
            groups["done"].append(task)
            continue
        due_day = _date(task["due_date"])
        if task_due(task) < now and due_day <= today:
            groups["overdue"].append(task)
        elif due_day <= today:
            groups["today"].append(task)
        elif due_day == today + timedelta(days=1):
            groups["tomorrow"].append(task)
        elif due_day <= sunday:
            groups["week"].append(task)
        else:
            groups["later"].append(task)
    groups["done"].sort(key=lambda t: t["done_at"], reverse=True)
    return groups


def due_text(task: dict, now: datetime, today: date | None = None) -> str:
    """'Bugün 18:00', 'Yarın', '3 gün kaldı', '2 gün gecikti'."""
    today = today or now.date()
    due_day = _date(task["due_date"])
    clock = f" {task['due_time']}" if task.get("due_time") else ""
    delta = (due_day - today).days
    if task.get("done_at"):
        return f"{due_day:%d.%m}{clock}"
    if delta < 0:
        return f"{-delta} gün gecikti"
    if delta == 0:
        return ("Süresi geçti ·" if task_due(task) < now else "Bugün") + clock
    if delta == 1:
        return "Yarın" + clock
    return f"{delta} gün kaldı · {due_day:%d.%m}{clock}"


def task_summary(tasks: Iterable[dict], today: date) -> dict[str, Any]:
    """Bu ay ve bu yıl biten görevler; kaçı zamanında."""
    def stats(first: date, last: date) -> dict[str, int]:
        done = [t for t in tasks_list if t.get("done_at") and first <= _date(t["done_at"]) <= last]
        on_time = sum(datetime.fromisoformat(t["done_at"]) <= task_due(t) for t in done)
        return {"done": len(done), "on_time": on_time}

    tasks_list = list(tasks)
    month_first = today.replace(day=1)
    month_last = (month_first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    open_tasks = [t for t in tasks_list if not t.get("done_at")]
    return {"month_name": MONTH_NAMES[today.month - 1], "year": today.year,
            "month": stats(month_first, month_last), "year_stats": stats(date(today.year, 1, 1), date(today.year, 12, 31)),
            "open": len(open_tasks),
            "overdue": sum(1 for t in open_tasks if _date(t["due_date"]) < today)}
