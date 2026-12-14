"""Qt checks for the 1.3 interface: goal cards, the climb banner, week strip and mini timer."""
from __future__ import annotations

from datetime import date, timedelta
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import QLabel, QPushButton, QSystemTrayIcon

from challenge30.ui import main_window
from challenge30.ui.dialogs import ChallengeDialog, DayDialog, pydate
from challenge30.ui.widgets import (Badge, Bar, ColumnBars, Confetti, GlowCard, HeroBanner, MiniTimer, Ring,
                                    SmoothScrollArea, StepChip, Toast, Toggle, trail_between, trail_point)
from test_ui import complete_reports, desktop, qt_app, sample  # noqa: F401  (shared fixtures)


def test_dashboard_builds_goal_cards_banner_and_week_strip(desktop):
    window, repo, clocks, notices = desktop
    # Menü: İstatistikler kalktı (bilgisi Hesap'ta), Geçmiş Ayarlar'ın içinden açılır.
    assert [b.text() for b in window.nav_group.buttons()] == ["Genel Bakış", "Hedefler", "Görevler", "Hesap", "Ayarlar"]
    assert window.nav_group.button(2) is None and window.nav_group.button(3) is None
    assert window.nav_group.button(5).text() == "Hesap" and window.stack.count() == 7
    assert window.nav_group.button(6).text() == "Görevler"
    assert len(window._goal_cards) == 4 and window.goal_grid.count() == 4
    assert window.hero_title.text() == "Başlangıçtasın."
    assert window.hero_sub.text() == "Bugün bitirdiğin her hedef seni yukarı taşır; hepsini bitirirsen tam bir adım atarsın."
    assert window.hero.position == 0 and window.hero.fell_from is None and window.hero_action.isHidden()
    assert window.week_layout.count() == 1          # the first day, still open
    first = repo.list_challenges()[0]
    card = window._goal_cards[first["id"]]
    assert card["button"].text() == "Başlat" and "4 sa" in card["amount"].text()
    assert notices == []


def test_goal_card_button_starts_switches_pauses_and_resumes(desktop):
    window, repo, clocks, notices = desktop
    first, second = repo.list_challenges()[:2]
    window._goal_cards[second["id"]]["button"].click()
    assert window.timer.state == "running" and window.timer.challenge_id == second["id"]
    assert window.timer_combo.currentData() == second["id"]
    assert window._goal_cards[second["id"]]["button"].text() == "Duraklat"
    sample(window, clocks, 3)
    assert window._goal_cards[second["id"]]["ring"].text.endswith("00:03")
    assert window._goal_cards[second["id"]]["ring"].caption == "ÇALIŞIYOR"
    window._goal_cards[first["id"]]["button"].click()            # switching saves the first run
    assert window.timer.state == "running" and window.timer.challenge_id == first["id"]
    assert window._goal_cards[second["id"]]["button"].text() == "Başlat"
    assert "3 sn" in window._goal_cards[second["id"]]["amount"].text()
    sample(window, clocks, 2)
    window._goal_cards[first["id"]]["button"].click()
    assert window.timer.state == "paused"
    assert window._goal_cards[first["id"]]["button"].text() == "Devam Et"
    window._goal_cards[first["id"]]["button"].click()
    assert window.timer.state == "running"
    window.stop_timer()
    assert window.timer.state == "idle"
    assert sum(s["seconds"] for s in repo.list_sessions()) == 5
    assert notices == []


def test_non_time_goal_card_opens_the_day_and_shows_completion(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    day = clocks.wall.date()
    pages = repo.add_challenge("Okuma", "pages", 10, day)
    window.refresh()
    assert len(window._goal_cards) == 5 and window.goal_grid.count() == 5
    assert window._goal_cards[pages]["button"].text() == "İlerleme ekle"
    opened = []
    monkeypatch.setattr(window, "open_day", lambda challenge, when: opened.append((challenge["name"], when)))
    window._goal_cards[pages]["button"].click()
    assert opened == [("Okuma", day)] and window.timer.state == "idle"
    repo.add_entry(pages, day, 10)
    window.refresh()
    assert window._goal_cards[pages]["button"].text() == "Tamamlandı"
    assert window._goal_cards[pages]["ring"].done
    assert notices == []


def test_banner_follows_full_empty_and_partial_days(desktop):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"], today - timedelta(days=400))
    work = repo.add_challenge("Çalışma", "seconds", 600, today - timedelta(days=3))
    repo.add_entry(work, today - timedelta(days=3), 600)
    repo.add_entry(work, today - timedelta(days=2), 600)
    window.refresh()
    assert window.hero_title.text() == "Dün 1 adım geri indin."
    assert window.hero.position == 1 and window.hero.fell_from == 2
    assert window.week_layout.count() == 4
    repo.add_entry(work, today - timedelta(days=1), 300)
    window.refresh()
    assert window.hero_title.text() == "Zirveye 28 adım kaldı."
    assert window.hero.position == 2 and window.hero.fell_from is None
    assert window.hero_sub.text().startswith("Bugün biten her hedef seni biraz yukarı taşır")
    repo.add_entry(work, today, 600)
    window.refresh()
    assert window.hero.position == 3
    assert window.hero_sub.text().startswith("Bugünün adımını attın")
    assert window.streak_label.text() == "1 günlük seri"
    assert notices == []


def test_trail_geometry_starts_on_the_ridge_and_ends_at_the_summit():
    from challenge30.ui.widgets import ROUTE
    assert trail_point(0) == ROUTE[0] == (1150, 322)
    assert tuple(round(value) for value in trail_point(1)) == ROUTE[-1] == (2046, 49)
    assert len(trail_between(0, 1)) == len(ROUTE)
    halves = trail_between(0, .5) + trail_between(.5, 1)
    assert halves[0] == ROUTE[0] and tuple(round(v) for v in halves[-1]) == ROUTE[-1]
    assert all(a[0] <= b[0] for a, b in zip(trail_between(0, 1), trail_between(0, 1)[1:]))


@pytest.mark.parametrize("width", [700, 960, 1120, 1500, 1920, 2560, 3840])
@pytest.mark.parametrize("position,fell", [(0, None), (4, 5), (17, None), (30, None)])
def test_banner_paints_trail_and_marker_where_the_climber_is(qt_app, width, position, fell):
    from challenge30.ui.widgets import SCENE_HEIGHT, SCENE_WIDTH, SKYLINE_BOTTOM
    banner = HeroBanner(trail=True)
    size = (width, banner.height_for(width))
    banner.setFixedHeight(size[1])
    banner.resize(*size)
    assert not banner.scene.isNull()
    banner.set_climb(position, 30, fell)
    canvas = QPixmap(*size)
    canvas.fill(QColor("#000000"))
    painter = QPainter(canvas)
    banner.render(painter, QPoint(0, 0))          # the same paintEvent the screen uses
    painter.end()
    scale, offset_x, offset_y = banner.mapping()
    x, y = trail_point(position / 30)
    pixel = canvas.toImage().pixelColor(int(offset_x + x * scale), int(offset_y + y * scale))
    assert (pixel.red(), pixel.green(), pixel.blue()) == (255, 255, 255)      # centre of the marker
    assert offset_x <= 0 and offset_x + SCENE_WIDTH * scale >= size[0]       # the photograph covers the width
    if width >= 912:                                                          # pencerenin en dar hali ve üstü
        assert offset_y <= 0 and offset_y + SCENE_HEIGHT * scale >= size[1]   # ...and the height
    start, summit = trail_point(0), trail_point(1)
    assert 40 <= offset_x + start[0] * scale and offset_x + summit[0] * scale <= size[0] - 40
    assert offset_y + summit[1] * scale >= 36                                # room for the flag
    assert offset_y + SKYLINE_BOTTOM * scale <= size[1] - 20                 # the lowest ridge point stays visible


def test_custom_widgets_paint_without_errors(desktop, qt_app, monkeypatch):
    window, repo, clocks, notices = desktop
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda *details: errors.append(details))
    window.show()
    first = repo.list_challenges()[0]
    window._goal_cards[first["id"]]["button"].click()
    sample(window, clocks, 2)
    for width, height in ((960, 600), (1120, 740), (1500, 960), (1920, 1080)):
        window.resize(width, height)
        for index in range(7):
            window.show_page(index)
            complete_reports(window)
            qt_app.processEvents()
            assert not window.grab().isNull()
    window.show_page(0)
    window.hero.set_climb(4, 30, 5)
    assert not window.hero.grab().isNull()
    extras = [StepChip(kind, 40) for kind in ("up", "bonus", "filled", "partial", "stay", "down", "rest", "open", "empty")]
    extras += [Badge(kind, earned, .5) for kind in ("refill", "calendar") for earned in (True, False)]
    extras.append(Bar(.4, "#5FE0C2", 8, None, .7))
    switch_on, switch_off = Toggle("Açık"), Toggle("Kapalı")
    switch_on.setChecked(True)
    bars = ColumnBars(170)
    bars.resize(700, 170)
    bars.set_items([{"name": "Pzt", "value": "8,9 sa", "fraction": .9},
                    {"name": "Sal", "value": "9,2 sa", "fraction": 1, "strong": True},
                    {"name": "Çar", "value": "", "fraction": 0}])
    line = Bar(.6, "#7AA8FF")
    line.resize(300, 8)
    extras += [switch_on, switch_off, bars, line]
    extras += [Badge(kind, earned, .4) for kind in ("step", "flame", "clock", "tent", "peak", "flag")
               for earned in (True, False)]
    glow = GlowCard("#B79CFF")
    glow.resize(260, 240)
    paper = Confetti()
    paper.resize(400, 300)
    paper.burst(["#5FE0C2", "#F2C063"], 30)
    paper._advance()
    assert len(paper.pieces) == 30 and not paper.isHidden()
    note = Toast()
    note.announce("Kodlama tamamlandı!")
    assert note.text() == "Kodlama tamamlandı!" and not note.isHidden()
    extras += [glow, paper, note]
    ring = Ring(124)
    ring.set_state(.4, "01:02:03", "ÇALIŞIYOR", False, "#7AA8FF")
    done = Ring(60)
    done.set_state(1, "", "", True)
    compact = HeroBanner(radius=18)
    compact.resize(900, 128)
    mini = MiniTimer()
    mini.show_state("Kodlama", "#7AA8FF", "01:24:36", "2 sa 35 dk kaldı", .35, True)
    for widget in extras + [ring, done, compact, mini]:
        assert not widget.grab().isNull()
        widget.deleteLater()
    window.stop_timer()
    qt_app.processEvents()
    assert errors == [], errors
    assert notices == []


def test_mini_timer_shows_only_while_window_is_in_the_tray(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    first = repo.list_challenges()[0]
    window.show()
    window._goal_cards[first["id"]]["button"].click()
    sample(window, clocks, 2)
    assert window.mini is None
    window.close()
    assert not window.isVisible() and window.mini is not None and window.mini.isVisible()
    assert window.mini.clock.text() == "00:00:02" and window.mini.toggle.text() == "Duraklat"
    window.mini.toggle.click()
    assert window.timer.state == "paused" and window.mini.toggle.text() == "Devam Et"
    window.mini.toggle.click()
    assert window.timer.state == "running"
    window.mini.open.click()
    assert window.isVisible() and not window.mini.isVisible()
    window.mini_cb.setChecked(False)
    window.save_settings()
    assert repo.get_setting("mini_timer") is False
    window.close()
    assert not window.isVisible() and not window.mini.isVisible()
    window.show_normal()
    window.stop_timer()
    assert sum(s["seconds"] for s in repo.list_sessions()) == 2


def test_six_goals_wrap_without_sideways_scroll_at_1120(desktop, qt_app):
    from challenge30.ui.theme import STYLE
    window, repo, clocks, notices = desktop
    day = clocks.wall.date()
    repo.add_challenge("Uzun adlı beşinci hedef", "pages", 20, day)
    repo.add_challenge("Altıncı", "check", 1, day)
    window.setStyleSheet(STYLE)
    window.resize(1120, 740)
    window.show()
    window.refresh()
    qt_app.processEvents()
    assert window.goal_grid.count() == 6
    for index in range(7):
        window.show_page(index)
        complete_reports(window)
        qt_app.processEvents()
        assert window.stack.currentWidget().horizontalScrollBar().maximum() == 0, f"screen {index}"
    assert window._goal_cards[repo.list_challenges()[-1]["id"]]["button"].text() == "İşaretle"
    assert notices == []


def test_base_camp_never_claims_a_fall_and_offers_a_fresh_thirty_days(desktop):
    """Günlerce hiç çalışılmamış bir dönem: başlangıçta 'geri indin' denmez, yeni 30 gün önerilir."""
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"], today - timedelta(days=400))
    first = repo.add_challenge("Araştırma", "seconds", 14400, today - timedelta(days=16))
    second = repo.add_challenge("Kitap", "seconds", 900, today - timedelta(days=16))
    window.refresh()
    assert window.hero_title.text() == "Başlangıçtasın."
    assert window.hero.position == 0 and window.hero.fell_from is None
    # Boş günler fazla çalışmayla doldurulabilir; yine de temiz bir başlangıç önerilir.
    assert "16 eksik günü" in window.hero_sub.text() and "temiz bir 30 gün" in window.hero_sub.text()
    assert not window.hero_action.isHidden()
    chips = [window.week_layout.itemAt(i).layout().itemAt(0).widget() for i in range(window.week_layout.count())]
    assert [chip.kind for chip in chips] == ["empty"] * 6 + ["open"]
    captions = [window.week_layout.itemAt(i).layout().itemAt(2).widget().text() for i in range(6)]
    assert captions == ["boş gün"] * 6
    window.restart_climb()
    assert notices == []
    assert [repo.periods(ident)[-1]["start_date"] for ident in (first, second)] == [today.isoformat()] * 2
    assert window.hero_title.text() == "Başlangıçtasın." and window.hero_action.isHidden()
    assert window.hero_sub.text() == "Bugün bitirdiğin her hedef seni yukarı taşır; hepsini bitirirsen tam bir adım atarsın."
    assert window.stats.climb(as_of=today)["start"] == today
    window.restart_climb()
    assert notices[-1][0] == "Yeni 30 Gün"


def test_archived_goal_returns_from_the_goals_page_without_a_new_period(desktop):
    window, repo, clocks, notices = desktop
    challenge = repo.list_challenges()[0]
    periods = repo.periods(challenge["id"])
    window.archive_challenge(challenge)
    assert repo.get_challenge(challenge["id"])["archived"] and window.challenge_layout.count() == 3
    window.archived_cb.setChecked(True)
    assert window.manage_layout.count() == 1 and not window.archived_title.isHidden()
    card = window.manage_layout.itemAt(0).widget()
    restore = next(b for b in card.findChildren(QPushButton) if b.text() == "Arşivden Çıkar")
    restore.click()
    assert not repo.get_challenge(challenge["id"])["archived"]
    assert repo.periods(challenge["id"]) == periods
    assert window.challenge_layout.count() == 4 and window.timer_combo.findData(challenge["id"]) >= 0
    assert window.manage_layout.count() == 1 and window.archived_title.isHidden()     # "Arşivlenmiş hedef yok."
    assert notices == []


def test_goal_cards_show_the_thirty_day_strip_summary_and_live_progress(desktop):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"], today - timedelta(days=400))
    work = repo.add_challenge("Çalışma", "seconds", 600, today - timedelta(days=4), [0, 1, 2, 3, 4, 5, 6])
    for back, seconds in ((4, 600), (3, 300), (1, 900)):
        repo.add_entry(work, today - timedelta(days=back), seconds)
    window.refresh()
    card = window.challenge_layout.itemAt(0).widget()
    cells = [b for b in card.findChildren(QPushButton) if b.accessibleName().startswith("Çalışma ")]
    assert len(cells) == 30
    states = [b.accessibleName().rsplit(" ", 1)[1] for b in cells[:5]]
    # Dünkü 5 dakikalık fazla, en eski eksik günü (yarım kalan günü) doldurur.
    assert states == ["Tamamlandı", "Telafi", "Kaçırıldı", "Tamamlandı", "Bugün"]
    assert "telafi" in cells[1].toolTip() and "Sonradan tamamlandı" in cells[1].toolTip()
    texts = [item.text() for item in card.findChildren(QLabel)]
    assert "Günde 10 dk" in texts and "Her gün" in texts
    assert "3 / 4 · 1 telafi" in texts and "30 dk" in texts   # tam gün / geçen gün, dönem toplamı
    assert "10 dk geride" in texts                            # boş geçen günün açığı
    assert window._card_live[work][0].text() == "0 sn / 10 dk"
    assert main_window.MainWindow.target_text(14400, "seconds") == "Günde 4 sa"
    assert main_window.MainWindow.target_text(9000, "seconds") == "Günde 2 sa 30 dk"
    assert main_window.MainWindow.weekdays_text([0, 1, 2, 3, 4]) == "Hafta içi"
    assert main_window.MainWindow.weekdays_text([0, 2]) == "Haftada 2 gün"
    assert notices == []


def test_statistics_open_on_the_month_with_goal_and_weekday_bars(desktop, qt_app):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    first = repo.list_challenges()[0]
    repo.add_entry(first["id"], today, 5400)
    window.show_page(2)
    complete_reports(window)
    qt_app.processEvents()
    assert window.range_combo.currentIndex() == 2
    assert pydate(window.from_date.date()) == max(today.replace(day=1), window.stats.first_day())
    assert window.report_metrics[0].text() == "01:30:00"
    assert window.report_hints[0].text().startswith("günde ortalama")
    assert len(window.weekday_bars.items) == 7
    best = [item for item in window.weekday_bars.items if item["strong"]]
    assert len(best) == 1 and best[0]["fraction"] == 1 and best[0]["value"]
    assert window.most_label.text() == f"En çok çalışılan hedef: {first['name']}"
    bars = [window.goal_bars.itemAt(i).widget() for i in range(window.goal_bars.count())]
    bars = [bar for bar in bars if isinstance(bar, Bar)]
    assert len(bars) == 4 and bars[0].fraction == 1 and bars[1].fraction == 0
    assert notices == []


def test_history_quick_ranges_and_settings_switches(desktop, qt_app):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    window.show_page(3)
    complete_reports(window)
    assert [chip.isChecked() for chip, _ in window.history_chips] == [False, False, True]
    window.history_quick(7)
    complete_reports(window)
    assert pydate(window.history_start.date()) == today - timedelta(days=6)
    assert [chip.isChecked() for chip, _ in window.history_chips] == [False, True, False]
    window.history_chips[0][0].click()
    complete_reports(window)
    assert pydate(window.history_start.date()) == pydate(window.history_end.date()) == today
    assert [chip.isChecked() for chip, _ in window.history_chips] == [True, False, False]
    for control in (window.autostart, window.mini_cb, window.target_notify, window.end_notify):
        assert isinstance(control, Toggle)
    window.target_notify.setChecked(False)
    window.save_settings()
    assert repo.get_setting("target_notifications") is False
    assert notices[-1][0] == "Ayarlar Kaydedildi"


def test_day_window_suggests_what_is_left_and_explains_timer_work(desktop):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    first = repo.list_challenges()[0]                    # Trading: günde 4 saat
    repo.add_entry(first["id"], today, 3600)
    dialog = DayDialog(repo, first, today, window)
    assert dialog.value.value() == 180 and dialog.value.suffix() == " dk"
    assert "elle eklenen 1 sa 00 dk" in dialog.source.text()
    dialog.done(0)
    restart = ChallengeDialog(repo, window, first, True)
    assert not restart.name.isEnabled() and restart.target.value() == 240
    restart.done(0)
    assert notices == []


def test_banner_backdrop_is_rendered_once_per_size_and_shared(qt_app):
    first, second = HeroBanner(trail=True), HeroBanner(trail=True, radius=20)
    assert first.scene is second.scene                       # fotoğraf bir kez çözülür
    assert HeroBanner(scene='hesap').scene is HeroBanner(scene='hesap').scene
    first.resize(900, 430)
    assert first.backdrop() is first.backdrop()               # aynı boyutta yeniden çizilmez
    cached = first.backdrop()
    first.resize(1000, 430)
    assert first.backdrop() is not cached
    for banner in (first, second):
        banner.deleteLater()


def test_unchanged_screens_keep_their_widgets_instead_of_rebuilding(desktop):
    window, repo, clocks, notices = desktop
    first = repo.list_challenges()[0]
    card = window._goal_cards[first["id"]]["card"]
    strip = window.challenge_layout.itemAt(0).widget()
    week = window.week_layout.itemAt(0).layout()
    badge = window.badge_layout.itemAt(0).layout()
    window.refresh()
    window.refresh()
    assert window._goal_cards[first["id"]]["card"] is card
    assert window.challenge_layout.itemAt(0).widget() is strip
    assert window.week_layout.itemAt(0).layout() is week and window.badge_layout.itemAt(0).layout() is badge
    repo.add_entry(first["id"], clocks.wall.date(), 60)
    window.refresh()
    assert window._goal_cards[first["id"]]["card"] is card             # değer değişti, kart aynı
    assert window.challenge_layout.itemAt(0).widget() is not strip     # 30 günlük şerit yenilendi
    assert "1 dk" in window._goal_cards[first["id"]]["amount"].text()
    assert notices == []


def test_finishing_goals_celebrates_inside_the_window_and_fills_badges(desktop, qt_app):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"], today - timedelta(days=400))
    read = repo.add_challenge("Okuma", "pages", 10, today)
    walk = repo.add_challenge("Yürüyüş", "check", 1, today)
    window.show()
    window.refresh()
    assert window.badge_layout.count() == 10 and window.badge_caption.text().startswith("İlk tam gününde")
    assert window.toast.isHidden() and window.confetti.pieces == []
    repo.add_entry(read, today, 10)
    window.refresh()
    assert window.toast.text() == "Okuma tamamlandı!" and not window.toast.isHidden()
    assert len(window.confetti.pieces) == 70
    window.confetti.pieces.clear()
    window.refresh()
    assert window.confetti.pieces == []                                   # aynı hedef ikinci kez kutlanmaz
    repo.add_entry(walk, today, 1)
    window.refresh()
    assert window.toast.text().startswith("Bugünün bütün hedefleri tamam")
    assert len(window.confetti.pieces) == 150
    assert window.badge_caption.text() == "1 / 10 kazanıldı"
    assert window.hero.position == 1 and "·" in window.today_label.text() and window.motto.text().startswith("“")
    assert notices == []


def test_reset_keeps_a_backup_and_leaves_an_empty_app(desktop):
    window, repo, clocks, notices = desktop
    first = repo.list_challenges()[0]
    repo.add_entry(first["id"], clocks.wall.date(), 600)
    window.start_pause()
    sample(window, clocks, 3)
    window.reset_everything()
    assert notices[-1][0] == "Sıfırlandı"
    saved = list(window.backups.directory.glob("sifirlama-oncesi-*.sqlite3"))
    assert len(saved) == 1 and saved[0].name in notices[-1][1]
    assert repo.list_challenges(include_archived=True) == [] and repo.list_sessions() == []
    assert window.timer.state == "idle" and window.timer_combo.count() == 0
    assert window.hero_title.text() == "İlk hedefini ekle." and window.goal_grid.count() == 1
    assert window.challenge_layout.count() == 1 and window._goal_cards == {}
    for name, minutes in (("İngilizce", 120), ("Kodlama", 180), ("Biznes", 180), ("Kitap Okuma", 15)):
        repo.add_challenge(name, "seconds", minutes * 60, clocks.wall.date())
    window.refresh()
    assert len(window._goal_cards) == 4 and window.hero_title.text() == "Başlangıçtasın."
    assert window.timer_combo.count() == 4


def test_finishing_the_day_ends_the_session_and_can_be_taken_back(desktop):
    window, repo, clocks, notices = desktop
    first = repo.list_challenges()[0]
    day = window.workday.logical_day(clocks.wall)
    window._goal_cards[first["id"]]["button"].click()
    sample(window, clocks, 6)
    window.pause_timer()
    assert window.timer.state == "paused" and window.timer_clock.text() == "00:00:06"
    window.finish_day()
    assert notices[-1][0] == "Gün Tamamlandı" and first["name"] in notices[-1][1]
    # Yeni günde dünün süresi kartta kalmaz: oturum kapanır, sayaç sıfırdan başlar.
    assert window.timer.state == "idle" and window.timer_clock.text() == "00:00:00"
    assert window._goal_cards[first["id"]]["button"].text() == "Başlat"
    assert window._goal_cards[first["id"]]["ring"].caption != "DURAKLADI"
    assert repo.progress(first["id"], day) == 6 and repo.progress(first["id"], day + timedelta(days=1)) == 0
    assert window.workday.logical_day(clocks.wall) == day + timedelta(days=1)
    # İkinci basış sıradaki günü kapatmaz; yanlışlıkla bitirilen gün geri açılabilir.
    window.finish_day()
    assert notices[-1][0] == "Gün Geri Açıldı"
    assert window.workday.logical_day(clocks.wall) == day and repo.closed_days() == set()
    assert repo.progress(first["id"], day) == 6


def test_a_paused_session_does_not_follow_into_the_next_workday(desktop):
    window, repo, clocks, notices = desktop
    first = repo.list_challenges()[0]
    day = window.workday.logical_day(clocks.wall)
    window.start_pause()
    sample(window, clocks, 4)
    window.pause_timer()
    assert window.timer.state == "paused" and window.timer.session_day == day
    clocks.advance(86400)
    window.tick()
    assert window.timer.state == "idle" and window.timer_clock.text() == "00:00:00"
    assert repo.progress(first["id"], day) == 4 and repo.load_timer_state() is None
    assert notices == []


def test_a_running_session_counts_from_zero_on_the_new_workday(desktop):
    window, repo, clocks, notices = desktop
    first = repo.list_challenges()[0]
    clocks.wall = (clocks.wall + timedelta(days=1)).replace(hour=3, minute=59, second=50)
    window.refresh()
    day = window.workday.logical_day(clocks.wall)
    window.start_pause()
    sample(window, clocks, 15)                      # ten seconds before the cutoff, five after it
    assert window.timer.state == "running" and window.timer.session_day == day + timedelta(days=1)
    assert window.timer.elapsed == 5 and window.timer_clock.text() == "00:00:05"
    assert repo.progress(first["id"], day) == 10
    window.stop_timer()
    assert repo.progress(first["id"], day + timedelta(days=1)) == 5
    assert notices == []


def test_statistics_ranges_start_at_the_first_record_and_refresh_on_their_own(desktop, qt_app):
    from challenge30.ui.dialogs import qdate
    from challenge30.ui.theme import hours_text
    window, repo, clocks, notices = desktop
    today = window.workday.logical_day(clocks.wall)
    first = window.stats.first_day()
    goal = repo.list_challenges()[0]
    repo.add_entry(goal["id"], today, 1800)
    window.show_page(2)
    complete_reports(window)
    window.range_combo.setCurrentIndex(3)           # Yıllık: düğmeye basmadan yenilenir
    complete_reports(window)
    qt_app.processEvents()
    year_start = today.replace(month=1, day=1)
    assert pydate(window.from_date.date()) == max(first, year_start)
    assert window.current_report["start"] == max(first, year_start) and window.current_report["end"] == today
    assert ("İlk kaydın" in window.range_note.text()) == (first > year_start)
    assert window.report_metrics[0].text() == "00:30:00"
    tracked = (today - max(first, year_start)).days + 1
    assert window.report_hints[0].text() == f"günde ortalama {hours_text(1800 / tracked)}"
    window.range_combo.setCurrentIndex(4)
    complete_reports(window)
    window.from_date.setDate(qdate(today - timedelta(days=2)))
    assert window._stats_timer.isActive()
    window.refresh_stats(True)
    complete_reports(window)
    assert len(window.current_report["daily"]) == 3 and not window._stats_timer.isActive()
    window.from_date.setDate(qdate(today + timedelta(days=1)))
    window.refresh_stats(True)
    assert "sonra olamaz" in window.chart_hover.text() and len(window.current_report["daily"]) == 3
    assert notices == []


def test_history_offers_to_reopen_a_closed_day_before_a_correction(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    first = repo.list_challenges()[0]
    day = window.workday.logical_day(clocks.wall)
    repo.record_session(first["id"], clocks.wall, clocks.wall + timedelta(seconds=90), 90)
    window.workday.close_day(clocks.wall + timedelta(seconds=120))
    window.apply_history(main_window.grouped_sessions(repo.list_sessions()))
    window.history_table.selectRow(0)
    asked = []
    monkeypatch.setattr(main_window, "confirm",
                        lambda parent, title, text: asked.append(title) or title != "Gün Kapalı")
    window.delete_session()
    assert asked == ["Oturumu Sil", "Gün Kapalı"]
    assert day in repo.closed_days() and len(repo.list_sessions()) == 1
    monkeypatch.setattr(main_window, "confirm", lambda *args: True)
    window.delete_session()
    assert repo.list_sessions() == [] and day not in repo.closed_days()
    assert notices == []


def test_progress_cannot_be_added_to_a_day_that_has_not_come(desktop):
    window, repo, clocks, notices = desktop
    first = repo.list_challenges()[0]
    today = window.workday.logical_day(clocks.wall)
    future = DayDialog(repo, first, today + timedelta(days=1), window, today)
    assert not future.add.isEnabled() and "henüz gelmedi" in future.closed.text()
    current = DayDialog(repo, first, today, window, today)
    assert current.add.isEnabled() and "henüz gelmedi" not in current.closed.text()


def test_history_preset_follows_the_new_workday_but_a_manual_range_stays(desktop):
    from challenge30.ui.dialogs import qdate
    window, repo, clocks, notices = desktop
    today = window.workday.logical_day(clocks.wall)
    window.show_page(3)
    complete_reports(window)
    assert pydate(window.history_end.date()) == today
    clocks.advance(86400)
    window.tick()
    complete_reports(window)
    assert pydate(window.history_start.date()) == today - timedelta(days=28)
    assert pydate(window.history_end.date()) == today + timedelta(days=1)
    assert [chip.isChecked() for chip, _ in window.history_chips] == [False, False, True]
    window.history_start.setDate(qdate(today - timedelta(days=3)))
    window.refresh_history()
    complete_reports(window)
    clocks.advance(86400)
    window.tick()
    complete_reports(window)
    assert pydate(window.history_start.date()) == today - timedelta(days=3)
    assert pydate(window.history_end.date()) == today + timedelta(days=1)
    assert notices == []


def test_a_session_left_paused_by_an_older_version_is_closed_on_the_next_day(desktop, qt_app):
    window, repo, clocks, notices = desktop
    first = repo.list_challenges()[0]
    day = window.workday.logical_day(clocks.wall)
    window.start_pause()
    sample(window, clocks, 5)
    window.pause_timer()
    # Eski sürüm: gün bitirilirken oturum duraklatılmış kalıyor ve oturum günü saklanmıyordu.
    state = repo.load_timer_state()
    state.pop("session_day")
    window.workday.close_day(clocks.wall)
    state["saved_at"] = (clocks.wall + timedelta(seconds=30)).isoformat()
    repo.save_timer_state(state)
    restarted = main_window.MainWindow(repo)
    restarted.pulse.stop()
    try:
        assert restarted.timer.state == "idle" and repo.load_timer_state() is None
        assert restarted.timer_clock.text() == "00:00:00"
        assert restarted._goal_cards[first["id"]]["ring"].caption != "DURAKLADI"
        assert repo.progress(first["id"], day) == 5
    finally:
        qt_app.removeNativeEventFilter(restarted.power_filter)
        restarted._quitting = True
        restarted.tray.hide()
        restarted.close()
        restarted.deleteLater()


def test_greeting_follows_the_clock_including_the_hours_after_midnight():
    greeting = main_window.MainWindow.greeting
    assert [greeting(hour) for hour in (0, 2, 4, 5, 11, 12, 17, 18, 22, 23)] == [
        "İyi geceler", "İyi geceler", "İyi geceler", "Günaydın", "Günaydın",
        "İyi günler", "İyi günler", "İyi akşamlar", "İyi akşamlar", "İyi geceler"]


def test_cards_account_page_and_mountain_follow_debt_surplus_and_make_up(desktop, qt_app):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"], today - timedelta(days=400))
    work = repo.add_challenge("Çalışma", "seconds", 3600, today - timedelta(days=3))
    read = repo.add_challenge("Okuma", "seconds", 1800, today - timedelta(days=3))
    repo.add_entry(work, today - timedelta(days=3), 3600)             # sonraki gün boş, dün yarım
    repo.add_entry(work, today - timedelta(days=1), 1800)
    for back in (3, 2, 1):
        repo.add_entry(read, today - timedelta(days=back), 1800 + 600)   # her gün 10 dk fazla
    window.refresh()
    # Açık, dönemin kalan 27 çalışma gününe yayılır: 5400 sn / 27 = 200 sn, tam dakikaya yuvarlanır.
    assert window._goal_cards[work]["state"].text() == "1 sa 30 dk geride"
    assert window._goal_cards[work]["advice"].text() == "Her gün +4 dk ile dönem sonunda kapanır"
    assert window._goal_cards[read]["state"].text() == "30 dk birikim"
    assert window._goal_cards[read]["advice"].text() == "Eksik kalan bir günü kapatır"
    # Okuma her gün bitti: dolu ilk gün 1 adım, sonraki iki gün yarımşar adım (2 hedeften 1'i).
    assert window.hero.position == 2
    window.show_page(5)
    qt_app.processEvents()
    assert window.stack.currentIndex() == 5 and window.account_buttons["month"].isChecked()
    window.account_buttons["period"].click()
    assert window._account_window == "period" and window.account_buttons["period"].isChecked()
    assert window.account_metrics[0].text() == "1 sa 00 dk geride"   # 1 sa 30 dk açık, 30 dk birikim
    assert window.account_metrics[1].text() == "3 sa 30 dk" and window.account_layout.count() == 2
    rows = [[item.text() for item in window.account_layout.itemAt(i).widget().findChildren(QLabel)] for i in range(2)]
    assert "1 sa 30 dk geride" in rows[0] and "30 dk önde" in rows[1]
    # Satırda tek cümle durur; diğer sayılar satırın ipucundadır.
    assert any(text.startswith("Dönem sonuna yetişmek için günde ") for text in rows[0])
    assert not any("açığı kapatmak" in text.lower() for text in rows[0])
    tip = window.account_layout.itemAt(0).widget().toolTip()
    assert "Açığı kapatmak için günde +4 dk" in tip and "Bugüne kadar gereken: 3 sa 00 dk" in tip
    # Üç gün bitti: "bu gidişle" tahmini artık gösterilir.
    assert window.account_metrics[3].text() != "—" and "ortalamanla" in window.account_hints[3].text()
    assert window.month_table.rowCount() >= 1 and "sürüyor" not in window.month_table.item(0, 0).text()   # yalnız biten aylar
    assert window.period_table.item(0, 0).text() == "Henüz biten dönem yok"
    assert "kayıt yok" in window.last_week_layout.itemAt(0).widget().text() or window.last_week_caption.text()
    for key in ("week", "month", "year"):
        window.set_account_window(key)
        assert window.account_layout.count() == 2
        texts = [l.text() for i in range(2) for l in window.account_layout.itemAt(i).widget().findChildren(QLabel)]
        assert not any("30 gün başlat" in t for t in texts)          # yeni 30 gün önerisi yalnız dönem görünümünde
    # Yıl, dönemin bittiği günde kesilmez: kartlar yıl sonuna kadar, plan aynen sürerse diye sayar.
    texts = [item.text() for item in window.account_layout.itemAt(0).widget().findChildren(QLabel)]
    assert "Yıl sonuna kadar" in texts
    if today + timedelta(days=26) < date(today.year, 12, 31):
        assert "plan aynen sürerse" in window.account_note.text()
        assert "plan aynen sürerse" in window.account_layout.itemAt(0).widget().toolTip()
    # Bugün fazladan çalışınca açık kapanır: eksik günler dolar ve dağda adım olur.
    repo.add_entry(work, today, 3600 + 5400)
    repo.add_entry(read, today, 1800)
    window.refresh()
    assert window._goal_cards[work]["state"].text() == "Yolunda" and not window._goal_cards[work]["advice"].text().strip()
    assert window.hero.position == 4
    chips = [window.week_layout.itemAt(i).layout().itemAt(0).widget().kind for i in range(window.week_layout.count())]
    assert chips == ["up", "filled", "filled", "up"]
    card = window.challenge_layout.itemAt(0).widget()
    states = [b.accessibleName().rsplit(" ", 1)[1] for b in card.findChildren(QPushButton)
              if b.accessibleName().startswith("Çalışma ")][:4]
    assert states == ["Tamamlandı", "Telafi", "Telafi", "Tamamlandı"]
    assert window.streak_label.text() == "1 günlük seri"            # seri yalnız o gün yapılan günleri sayar
    assert notices == []


def test_break_reminder_after_uninterrupted_work_and_when_the_break_is_over(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    sent = []
    monkeypatch.setattr(window, "notify", lambda title, message: sent.append(title))
    window.break_work.setValue(5)
    window.break_rest.setValue(1)
    window.save_settings()
    assert notices[-1][0] == "Ayarlar Kaydedildi"
    assert (repo.get_setting("break_work_minutes"), repo.get_setting("break_rest_minutes")) == (5, 1)
    window.start_pause()
    sample(window, clocks, 299)
    assert sent == []
    sample(window, clocks, 2)
    assert sent == ["Mola Zamanı"]
    window.pause_timer()
    sample(window, clocks, 59)
    assert sent == ["Mola Zamanı"]
    sample(window, clocks, 2)
    assert sent == ["Mola Zamanı", "Mola Bitti"]
    window.break_notify.setChecked(False)
    window.save_settings()
    window.start_pause()
    sample(window, clocks, 400)
    assert sent == ["Mola Zamanı", "Mola Bitti"] and window.timer.state == "running"


def test_today_panel_sums_what_is_left_and_its_single_button_starts_the_next_goal(desktop, qt_app):
    from challenge30.ui.theme import STYLE
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"], today - timedelta(days=400))
    work = repo.add_challenge("Çalışma", "seconds", 3600, today)
    read = repo.add_challenge("Okuma", "seconds", 1800, today)
    walk = repo.add_challenge("Yürüyüş", "check", 1, today)
    repo.add_entry(work, today, 3600)                         # ilk hedef zaten tamam
    window.refresh()
    assert window.today_summary.text() == "Kalan 30 dk · 1 hedef daha"
    assert window.today_hint.text() == "Gün bitimine 16 sa 00 dk var"      # 12:00 → ertesi gün 04:00
    # Zamanlayıcı boşta: biten hedef atlanır, sıradaki bitmemiş süre hedefi seçili gelir.
    assert window.timer_combo.currentData() == read
    assert window.start_button.text() == "Başlat · Okuma" and not hasattr(window, "next_button")
    # Listeden elle seçilen (bitmiş) hedef yenilemede korunur; oturum durdurulunca sıra yine bitmemiş hedefe geçer.
    index = window.timer_combo.findData(work)
    window.timer_combo.setCurrentIndex(index)
    window.timer_combo.activated.emit(index)
    assert window.start_button.text() == "Başlat · Çalışma"
    window.refresh()
    assert window.timer_combo.currentData() == work
    window.start_button.click()
    assert window.timer.state == "running" and window.timer.challenge_id == work
    sample(window, clocks, 5)
    window.stop_timer()
    assert window.timer_combo.currentData() == read and window.start_button.text() == "Başlat · Okuma"
    window.start_button.click()
    assert window.timer.state == "running" and window.timer.challenge_id == read
    assert window.start_button.text() == "Duraklat"
    sample(window, clocks, 60)
    assert window.today_summary.text() == "Kalan 29 dk · 1 hedef daha"
    window.pause_timer()
    assert window.start_button.text() == "Devam et · Okuma"
    window.stop_timer()
    repo.add_entry(read, today, 1800)
    repo.add_entry(walk, today, 1)
    window.refresh()
    assert window.today_summary.text() == "Bugünün hedefleri tamam."
    assert window.start_button.text() == "Başlat · Okuma" and window.start_button.isEnabled()
    # "Günü erken kapat" çerçeveli, sıradan bir düğme: zamanlayıcıyla aynı panelde durur.
    assert window.finish_button.text() == "Günü erken kapat" and window.finish_button.objectName() != "ghost"
    assert window.finish_button.parentWidget() is window.start_button.parentWidget()
    # Uzun adlı hedef düğmede kısalır; panel dar pencerede de sayfayı yana kaydırmaz.
    repo.add_challenge("Uzun Adlı Bir Çalışma Hedefi", "seconds", 7200, today)
    window.setStyleSheet(STYLE)
    window.resize(1120, 740)
    window.show()
    window.refresh()
    assert window.start_button.text() == "Başlat · Uzun Adlı Bir Çal…"
    window.start_button.click()
    sample(window, clocks, 3)
    for card in window._goal_cards.values():                  # uzun öneri de kartı genişletmez
        card["advice"].setText("Her gün +1 sa 59 dk ile dönem sonunda kapanır")
    window.fit_pages()
    qt_app.processEvents()
    assert window.goal_grid.count() == 4
    def widths(layout, depth=0, out=None):
        out = [] if out is None else out
        for i in range(layout.count()):
            item = layout.itemAt(i); w = item.widget(); l = item.layout()
            name = "spacer"
            if w is not None:
                text = getattr(w, "text", "")
                name = (w.objectName() or type(w).__name__) + ":" + str(text() if callable(text) else text)[:14]
            elif l is not None:
                name = type(l).__name__
            out.append((depth, name, item.minimumSize().width(), item.sizeHint().width(), item.geometry().width()))
            sub = l if l is not None else (w.layout() if w is not None else None)
            if sub is not None and depth < 4:
                widths(sub, depth + 1, out)
        return out
    page = window.stack.currentWidget()
    rows = [r for r in widths(page.widget().layout()) if r[2] > 120]
    report = f"viewport={page.viewport().width()} page={page.widget().width()} min={page.widget().layout().minimumSize().width()} rows={rows}"
    assert page.horizontalScrollBar().maximum() == 0, report
    window.resize(960, 600)
    qt_app.processEvents()
    assert window.start_button.geometry().right() <= window.start_button.parentWidget().width()
    window.stop_timer()
    assert notices == []


def test_settings_save_themselves_shortly_after_a_change(desktop):
    window, repo, clocks, notices = desktop
    window.end_notify.setChecked(False)                 # Ayarlar sayfası açık değil: kayıt planlanmaz
    assert not window._settings_timer.isActive()
    window.end_notify.setChecked(True)
    window.show()
    window.show_page(4)
    window.end_notify.setChecked(False)
    window.break_work.setValue(25)
    assert window._settings_timer.isActive() and repo.get_setting("end_notifications", True) is True
    window.show_page(0)                                 # sayfadan çıkınca bekleyen değişiklik hemen kaydedilir
    assert not window._settings_timer.isActive()
    assert repo.get_setting("end_notifications", True) is False and repo.get_setting("break_work_minutes") == 25
    assert window.settings_status.text().startswith("Kaydedildi") and not window.end_notify.isChecked()
    assert notices == []


def test_shutdown_saves_measured_work_without_any_click(desktop):
    window, repo, clocks, notices = desktop
    first = repo.list_challenges()[0]
    day = window.workday.logical_day(clocks.wall)
    window.start_pause()
    sample(window, clocks, 3)                           # 5 saniyelik ara kayıttan önce: henüz diskte yok
    assert repo.progress(first["id"], day) == 0
    window.save_now()                                   # Windows kapanmak için izin istiyor
    assert repo.progress(first["id"], day) == 3 and window.timer.state == "running"
    sample(window, clocks, 2)
    window.session_ending()                             # oturum gerçekten kapanıyor
    assert repo.progress(first["id"], day) == 5 and window.timer.state == "paused"
    assert repo.load_timer_state()["state"] == "paused" and window._quitting
    window._quitting = False
    assert notices == []


def test_goal_can_be_deleted_from_its_card_after_a_backup(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    wrong = repo.add_challenge("Yanlış açılan", "seconds", 600, today)
    repo.add_entry(wrong, today, 120)
    window.refresh()
    index = window.timer_combo.findData(wrong)
    window.timer_combo.setCurrentIndex(index)
    window.start_pause()
    sample(window, clocks, 3)
    card = next(window.challenge_layout.itemAt(i).widget() for i in range(window.challenge_layout.count())
                if any(l.text() == "Yanlış açılan" for l in window.challenge_layout.itemAt(i).widget().findChildren(QLabel)))
    # Sil, kartın … menüsünde (yeni tasarım): menü açılınca "Sil" seçilir.
    more = next(b for b in card.findChildren(QPushButton) if b.accessibleName() == "Hedef işlemleri")
    menus = []
    monkeypatch.setattr(window, "show_menu", lambda menu, anchor: menus.append(menu))

    def remove():
        more.click()
        next(a for a in menus[-1].actions() if a.text().startswith("Sil")).trigger()
    asked = []
    monkeypatch.setattr(main_window, "confirm", lambda parent, title, text: asked.append(text) or False)
    remove()
    assert repo.get_challenge(wrong) is not None and window.timer.state == "running"     # vazgeçildi
    monkeypatch.setattr(main_window, "confirm", lambda parent, title, text: asked.append(text) or True)
    remove()
    assert "Yanlış açılan" in asked[0] and "elle eklenen" in asked[0] and "yedek" in asked[0]
    assert repo.get_challenge(wrong) is None and window.timer.state == "idle"
    assert window.timer_combo.findData(wrong) < 0 and wrong not in window._goal_cards
    saved = list(window.backups.directory.glob("silme-oncesi-*.sqlite3"))
    assert len(saved) == 1 and notices[-1][0] == "Hedef Silindi" and saved[0].name in notices[-1][1]


def test_edit_window_applies_working_days_to_the_whole_period(desktop):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    ident = repo.add_challenge("İngilizce", "seconds", 7200, today - timedelta(days=12), [0, 1, 2, 3, 4, 5])
    dialog = ChallengeDialog(repo, window, repo.get_challenge(ident))
    assert not dialog.start.isVisibleTo(dialog)                    # düzenlemede tarih sorulmaz
    assert "tamamına" in " ".join(l.text() for l in dialog.findChildren(QLabel))
    dialog.weekdays[5].setChecked(False)
    dialog.save()
    days = [today - timedelta(days=12) + timedelta(days=n) for n in range(30)]
    assert all(repo.day_goal(ident, day)["rest"] == (day.weekday() >= 5) for day in days)
    assert notices == []


def test_mountain_shows_quarter_steps(desktop):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"], today - timedelta(days=400))
    ids = [repo.add_challenge(f"Hedef {n}", "seconds", 600, today - timedelta(days=1)) for n in range(4)]
    for cid in ids:
        repo.add_entry(cid, today - timedelta(days=1), 600)
    repo.add_entry(ids[0], today, 600)
    window.refresh()
    assert window.hero.position == 1.25
    assert window.hero_title.text() == "Zirveye 28¾ adım kaldı."
    assert window.hero_sub.text().startswith("Bugün 1 / 4 hedef bitti: ¼ adım çıktın.")
    chips = [window.week_layout.itemAt(i).layout().itemAt(0).widget().kind for i in range(window.week_layout.count())]
    captions = [window.week_layout.itemAt(i).layout().itemAt(2).widget().text() for i in range(window.week_layout.count())]
    assert chips == ["up", "partial"] and captions == ["+1 adım", "+¼ adım"]
    assert not window.hero.grab().isNull()
    assert notices == []


def test_weekly_habit_card_counts_the_week_and_today_button_toggles(desktop):
    from challenge30.ui import planner_ui
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    monday = today - timedelta(days=today.weekday())
    sport = repo.add_habit("Spor", 3, monday - timedelta(days=14), "#78A9FF")
    window.refresh()
    card = window._habit_cards[sport]
    assert window.goal_grid.count() == 4 and not window.habit_frame.isHidden()   # 4 hedef; spor "Haftalık hedef" kutusunda
    assert card["ring"].text == "0/3" and card["ring"].caption == "BU HAFTA"
    assert card["button"].text() == "Bugün yaptım"
    card["button"].click()
    assert today in repo.habit_days(sport)
    card = window._habit_cards[sport]
    assert card["ring"].text == "1/3" and card["button"].text() == "Bugün yapıldı"
    card["button"].click()                                                  # yanlışlıkla: geri al
    assert today not in repo.habit_days(sport) and window._habit_cards[sport]["ring"].text == "0/3"
    # Hedefler: son 5 hafta, güne tıklayınca düzeltilir; ay ve yıl sayıları görünür.
    window.show_page(1)
    panel = window.habit_layout.itemAt(0).widget()
    cells = [b for b in panel.findChildren(QPushButton) if b.accessibleName().startswith("Spor ")]
    assert len(cells) == 35
    target = next(b for b in cells if b.isEnabled() and "yapılmadı" in b.accessibleName())
    target.click()
    qt_app_events = __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.processEvents
    qt_app_events()
    assert len(repo.habit_days(sport)) == 1
    texts = [l.text() for l in window.habit_layout.itemAt(0).widget().findChildren(QLabel)]
    assert any(t.startswith("Bu ay (") for t in texts) and any(t.startswith("Bu yıl (") for t in texts)
    assert notices == []


def test_tasks_page_lists_by_deadline_and_dashboard_shows_upcoming(desktop):
    from challenge30.ui.planner_ui import TaskDialog
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    late = repo.add_task("Fizik ödevi", "ders", today - timedelta(days=2))
    repo.add_task("Uzak teslim", "is", today + timedelta(days=20))
    dialog = TaskDialog(repo, window, today=today)
    dialog.title.setText("Teklif gönder")
    dialog.category.setCurrentIndex(dialog.category.findData("is"))
    dialog.has_time.setChecked(True)
    dialog.save()
    assert any(t["title"] == "Teklif gönder" and t["due_time"] == "18:00" for t in repo.list_tasks())
    window.refresh()
    upcoming = [l.text() for i in range(window.upcoming_layout.count())
                if window.upcoming_layout.itemAt(i).layout() is not None
                for l in [window.upcoming_layout.itemAt(i).layout().itemAt(j).widget()
                          for j in range(window.upcoming_layout.itemAt(i).layout().count())] if isinstance(l, QLabel)]
    assert "Fizik ödevi" in upcoming and "Teklif gönder" in upcoming and "Uzak teslim" not in upcoming
    assert "2 gün gecikti" in upcoming
    window.show_page(6)
    assert window.stack.currentIndex() == 6 and window.task_groups.count() == 3   # geciken, bugün, daha sonra
    window.set_task_done(late, True)
    window.refresh_tasks()
    assert window.task_summary_label.text().startswith(f"{['Ocak','Şubat','Mart','Nisan','Mayıs','Haziran','Temmuz','Ağustos','Eylül','Ekim','Kasım','Aralık'][today.month-1]}: 1 görev bitti")
    assert window.task_groups.count() == 3                                    # bugün, daha sonra, bitenler
    assert notices == []


def test_add_goal_window_can_create_a_weekly_goal(desktop):
    window, repo, clocks, notices = desktop
    dialog = ChallengeDialog(repo, window)
    dialog.kind.setCurrentIndex(dialog.kind.findData("weekly"))
    assert not dialog.weekdays[0].isVisibleTo(dialog) and dialog.weekly_hint.isVisibleTo(dialog)
    dialog.name.setText("Yüzme")
    dialog.per_week.setValue(2)
    dialog.save()
    assert [(h["name"], h["per_week"]) for h in repo.list_habits()] == [("Yüzme", 2)]
    assert len(repo.list_challenges()) == 4                                 # süre hedefi eklenmedi
    assert notices == []


def test_hesap_shows_weekly_habit_counts_and_settings_opens_history(desktop):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    sport = repo.add_habit("Spor", 3, today - timedelta(days=20), "#78A9FF")
    repo.set_habit_day(sport, today, True)
    window.refresh()
    window.show_page(5)
    assert window.nav_group.button(5).isChecked()
    assert window.habit_account_panel.isVisibleTo(window) and window.habit_account_layout.count() == 1
    card = window.habit_account_layout.itemAt(0).widget()
    ring = card.findChild(Ring)
    month = window.habit_summaries()[0]["windows"]["month"]
    assert ring.text == f"{month['done']}/{month['target']}" and ring.caption == "BU AY · GÜN"
    texts = [l.text() for l in card.findChildren(QLabel)]
    assert "Spor" in texts and "Hedefi tutan hafta" in texts
    window.set_account_window("year")
    card = window.habit_account_layout.itemAt(0).widget()
    assert card.findChild(Ring).caption == "BU YIL · GÜN"
    assert any("Ay ay:" in t for t in [l.text() for l in card.findChildren(QLabel)])
    # 30 gün görünümü hedeflerin dönemini izler (başlangıçtan beri değil).
    window.set_account_window("period")
    card = window.habit_account_layout.itemAt(0).widget()
    assert card.findChild(Ring).caption == "BU DÖNEM · GÜN"
    texts = [l.text() for l in card.findChildren(QLabel)]
    assert "Dönem sonuna kadar" in texts and any(t.startswith("Dönem ") and "–" in t for t in texts)
    # Geçmiş menüde değil; Ayarlar'daki düğmeyle açılır ve Ayarlar seçili kalır.
    window.show_page(4)
    opener = next(b for b in window.stack.widget(4).findChildren(QPushButton) if b.text().startswith("Aç"))
    opener.click()
    assert window.stack.currentIndex() == 3 and window.nav_group.button(4).isChecked()
    back = next(b for b in window.stack.widget(3).findChildren(QPushButton) if "Ayarlar" in b.text())
    back.click()
    assert window.stack.currentIndex() == 4
    assert notices == []


def test_banner_small_fall_is_a_note_not_an_overlapping_ring(qt_app):
    banner = HeroBanner(trail=True)
    banner.resize(1400, 430)
    banner.set_climb(1, 30, fell_from=1.25)
    image = banner.grab()                                               # çizim hatasız biter
    assert not image.isNull()
    banner.set_climb(1, 30, fell_from=6)
    assert not banner.grab().isNull()


def test_sync_panel_connects_publishes_and_blocks_a_second_running_timer(desktop, tmp_path, monkeypatch):
    from challenge30.database import Repository
    from challenge30.sync import FOLDER_NAME, SyncEngine
    from challenge30.ui import sync_ui
    window, repo, clocks, notices = desktop
    monkeypatch.setattr(sync_ui, "drive_candidates", lambda: [])          # gerçek Drive'a asla dokunma
    monkeypatch.setattr(sync_ui, "confirm", lambda *args: True)
    monkeypatch.setattr(sync_ui, "info", lambda parent, title, text: notices.append((title, text)))
    (tmp_path / "win-data").mkdir()
    (tmp_path / "mac-data").mkdir()
    drive = tmp_path / "Drive"
    drive.mkdir()
    engine = SyncEngine(repo, tmp_path / "win-data", "1.8.0")
    window.init_sync(engine)
    window.sync_timer.stop()
    window.show_page(4)
    assert window.sync_connect_button.isVisibleTo(window) and "Kapalı" in window.sync_status.text()
    window.connect_drive(folder=drive)
    assert engine.enabled and engine.gen == 1 and engine.folder == drive / FOLDER_NAME
    assert any(title == "Senkron Açık" for title, _ in notices)
    assert "Açık" in window.sync_status.text() and window.sync_now_button.isVisibleTo(window)
    # İkinci bilgisayar aynı verileri alır.
    other_repo = Repository(tmp_path / "mac.sqlite3")
    other = SyncEngine(other_repo, tmp_path / "mac-data", "1.8.0")
    other.connect(drive)
    assert other.poll()["adopted"]
    assert [c["name"] for c in other_repo.list_challenges()] == [c["name"] for c in repo.list_challenges()]
    # Mac'te zamanlayıcı çalışıyor: burada başlatmak önce onu durdurmayı ister; hayır denirse başlamaz.
    other.heartbeat({"state": "running", "challenge": "Kodlama"})
    window.sync_step()
    window.update_timer()
    assert window._remote_timer and "çalışıyor" in window.timer_status.text()
    asked = []
    monkeypatch.setattr(sync_ui, "confirm", lambda *args: asked.append(args[2]) or False)
    window.start_pause()
    assert window.timer.state == "idle" and asked and "Kodlama" in asked[0]
    other_repo.close()
    assert notices[-1][0] == "Senkron Açık"


def wait_for(condition, seconds=5.0):
    import time
    from PySide6.QtCore import QCoreApplication
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QCoreApplication.processEvents()
        if condition():
            return True
        time.sleep(0.02)
    return False


def test_update_panel_finds_new_release_downloads_and_restarts(desktop, tmp_path, monkeypatch):
    from challenge30 import updater
    from challenge30.ui import update_ui
    window, repo, clocks, notices = desktop
    asked, launched, quits = [], [], []
    monkeypatch.setattr(update_ui, "confirm", lambda *args: asked.append(args[2]) or True)
    monkeypatch.setattr(update_ui, "info", lambda parent, title, text: notices.append((title, text)))
    monkeypatch.setattr(updater, "check", lambda current: {
        "latest": "9.9.9", "tag": "v9.9.9", "newer": True, "notes": "", "page": "",
        "asset": {"name": "Challenge30-Windows.zip", "url": "https://example.invalid/w.zip", "size": 50 * 1048576}})
    monkeypatch.setattr(updater, "download", lambda asset, folder, progress: (progress(5, 10), folder / "paket.zip")[1])
    monkeypatch.setattr(updater, "prepare", lambda package, target, pid, work=None: ["betik", str(package), str(target), pid])
    monkeypatch.setattr(updater, "launch", lambda command: launched.append(command))
    monkeypatch.setattr(window, "quit_app", lambda: quits.append(True))
    window._update_target = tmp_path / "kurulum"
    window.show_page(4)
    assert not window.update_install_button.isVisibleTo(window) and not window.update_chip.isVisibleTo(window)
    window.check_updates(manual=True)
    assert wait_for(lambda: window._update_job is None and window._update is not None)
    assert window.update_install_button.isVisibleTo(window) and window.update_chip.isVisibleTo(window)
    assert "9.9.9" in window.update_status.text()
    assert window.update_chip.text() == "Güncelleme var · 9.9.9"
    window.start_update()
    assert asked and "50 MB" in asked[0]
    assert wait_for(lambda: launched)
    assert launched[0][2] == str(tmp_path / "kurulum") and launched[0][3] == os.getpid()
    assert "kuruluyor" in window.update_status.text()
    assert wait_for(lambda: quits, 2)
    # Otomatik denetim kapatılınca ayar saklanır.
    window.update_auto.setChecked(False)
    assert repo.get_setting("update_check") is False


def test_update_check_failure_is_reported_only_when_asked(desktop, monkeypatch):
    from challenge30 import updater
    from challenge30.ui import update_ui
    window, repo, clocks, notices = desktop
    monkeypatch.setattr(update_ui, "info", lambda parent, title, text: notices.append((title, text)))

    def offline(current):
        raise OSError("ağ yok")
    monkeypatch.setattr(updater, "check", offline)
    window.check_updates(manual=False)
    assert wait_for(lambda: window._update_job is None and window._update_checked is not None)
    assert notices == [] and "ulaşılamadı" in window.update_status.text()
    window.check_updates(manual=True)
    assert wait_for(lambda: notices)
    assert notices[-1][0] == "Güncelleme" and "ağ yok" in notices[-1][1]
