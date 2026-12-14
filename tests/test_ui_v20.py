"""2.0 tasarımı: yeni üst menü, hedef ikonları, zil, görev filtreleri, Hesap halkası, Ayarlar kartları."""
from __future__ import annotations

from datetime import timedelta

from PySide6.QtWidgets import QLabel, QPushButton

from challenge30.ui import main_window
from challenge30.ui.dialogs import ChallengeDialog
from challenge30.ui.icons import GOAL_ICONS, SHAPES, goal_icon, guess_icon, pixmap
from challenge30.ui.widgets import DayCell, MonthCalendar, WeekDots
from test_ui import complete_reports, desktop, qt_app, sample  # noqa: F401  (shared fixtures)


def test_every_icon_draws_and_goal_names_get_a_sensible_icon(qt_app):
    for name in SHAPES:
        assert not pixmap(name, '#FFFFFF', 20).isNull()
    assert set(GOAL_ICONS) <= set(SHAPES)
    assert guess_icon('İngilizce') == 'globe' and guess_icon('Kodlama') == 'code'
    assert guess_icon('Biznes') == 'briefcase' and guess_icon('Kitap Okuma') == 'book'
    assert guess_icon('İdman') == 'dumbbell' and guess_icon('Trading') == 'chart'
    assert guess_icon('Bambaşka bir şey') == 'target'
    assert goal_icon({'name': 'Kodlama', 'icon': 'music'}) == 'music'          # seçilen ikon tahmini ezer
    assert goal_icon({'name': 'Kodlama', 'icon': 'yok-boyle-ikon'}) == 'code'


def test_goal_icon_is_saved_as_a_setting_and_shown_on_the_cards(desktop):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    dialog = ChallengeDialog(repo, window)
    dialog.name.setText('Hobi')
    assert dialog.chosen_icon() == 'target'                 # tahmin yok
    dialog.name.setText('Gitar')
    assert dialog.chosen_icon() == 'music'                  # addan tahmin
    dialog.icon_buttons['music'].click()
    dialog.name.setText('Gitar çalış')                      # elle seçilen ikon adı değişince kaybolmaz
    assert dialog.chosen_icon() == 'music'
    dialog.save()
    ident = next(c['id'] for c in repo.list_challenges() if c['name'] == 'Gitar çalış')
    assert repo.get_challenge(ident)['icon'] == 'music' and repo.goal_icons()[str(ident)] == 'music'
    window.refresh()
    assert window._goal_cards[ident]['icon'] == 'music'
    edit = ChallengeDialog(repo, window, repo.get_challenge(ident))
    assert edit.chosen_icon() == 'music'
    edit.icon_buttons['star'].click()
    edit.save()
    assert repo.get_challenge(ident)['icon'] == 'star'
    assert notices == []


def test_top_bar_tabs_streak_and_bell_with_recent_notices(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    assert [b.objectName() for b in window.nav_group.buttons()] == ['tab'] * 5
    assert window.streak_label.objectName() == 'streak' and not window.streak_icon.pixmap().isNull()
    shown = []
    monkeypatch.setattr(main_window.QSystemTrayIcon, 'isSystemTrayAvailable', staticmethod(lambda: False))
    before = len(window._notices)
    window.notify('Kodlama tamamlandı', 'Günlük hedef bitti.')
    assert len(window._notices) == before + 1 and window._notices[0]['title'] == 'Kodlama tamamlandı'
    assert window.unread_notices() >= 1 and not window.bell_dot.isHidden()
    window.show_notices()
    assert window.unread_notices() == 0 and window.bell_dot.isHidden()
    for popup in window.findChildren(main_window.QFrame):
        if popup.isWindow() and popup is not window:
            shown.append(popup)
            popup.close()
    assert shown
    assert notices == []


def test_overview_keeps_every_figure_in_the_new_layout(desktop, qt_app):
    window, repo, clocks, notices = desktop
    first = repo.list_challenges()[0]
    repo.add_entry(first['id'], clocks.wall.date(), 600)
    window.refresh()
    card = window._goal_cards[first['id']]
    assert card['left'].text().endswith('kaldı') or card['left'].text().endswith('Tamamlandı')
    assert window.today_worked.text().endswith('çalıştın')
    assert window.today_summary.text() and window.today_hint.text()
    assert window.day_end_label.text().startswith('Çalışma günü bitişi')
    assert window.stop_button.toolTip().startswith('Durdur')
    # Tam ekran düğmesi: zamanlayıcı boştayken yalnız hatırlatır, pencere gizlenmez.
    window.show()
    window.compact_mode()
    assert window.isVisible() and window.toast.text().startswith('Zamanlayıcıyı başlatınca')
    assert notices == []


def test_goal_card_menu_offers_the_old_buttons(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    menus = []
    monkeypatch.setattr(window, 'show_menu', lambda menu, anchor: menus.append(menu))
    window.show_page(1)
    card = window.challenge_layout.itemAt(0).widget()
    more = next(b for b in card.findChildren(QPushButton) if b.accessibleName() == 'Hedef işlemleri')
    more.click()
    titles = [a.text() for a in menus[-1].actions() if a.text()]
    assert titles[:2] == ['Düzenle', 'Yeni 30 Gün Başlat'] and 'Arşivle' in titles and any(t.startswith('Sil') for t in titles)
    texts = [l.text() for l in card.findChildren(QLabel)]
    assert any(t.startswith('Dönem hedefi') for t in texts)
    assert notices == []


def test_tasks_filter_sort_and_calendar_day(desktop, qt_app):
    window, repo, clocks, notices = desktop
    today = clocks.wall.date()
    repo.add_task('Fizik ödevi', 'ders', today)
    repo.add_task('Teklif', 'is', today + timedelta(days=1))
    repo.add_task('Kitap iade', 'kisisel', today + timedelta(days=2))
    window.refresh()
    window.show_page(6)

    def titles():
        from PySide6.QtCore import QEvent
        qt_app.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        return [l.text() for l in window.stack.widget(6).widget().findChildren(QLabel) if l.objectName() == 'rowtitle']
    assert {'Fizik ödevi', 'Teklif', 'Kitap iade'} <= set(titles())
    window.set_task_filter('is')
    assert 'Teklif' in titles() and 'Fizik ödevi' not in titles()
    window.set_task_filter('all')
    window.pick_task_day(today + timedelta(days=2))
    assert titles() == ['Kitap iade'] and not window.task_day_chip.isHidden()
    window.pick_task_day(today + timedelta(days=2))                     # aynı güne tekrar: filtre kalkar
    assert len(titles()) >= 3 and window.task_day_chip.isHidden()
    window.set_task_sort('title')
    window.shift_task_month(1)
    assert window.task_calendar.month.month == (today.replace(day=1) + timedelta(days=32)).month
    assert window.task_week_label.text().endswith('görev tamamlandı') or 'görev yok' in window.task_week_label.text()
    assert window.tasks_banner.sub_label.text().startswith('Bugün')
    assert notices == []


def test_account_ring_switches_between_due_and_window_target(desktop, qt_app):
    window, repo, clocks, notices = desktop
    window.show_page(5)
    complete_reports(window)
    assert window.account_ring_buttons['target'].text() == {'week': 'Hafta hedefi', 'month': 'Ay hedefi',
                                                            'period': 'Dönem hedefi', 'year': 'Yıl hedefi'}[window._account_window]
    window.set_account_ring('target')
    assert window.account_ring_buttons['target'].isChecked() and window._account_ring == 'target'
    assert window.account_today.text() != ''
    window.open_account_history('months')
    assert not window.month_panel.isHidden()
    window.open_account_history('months')
    assert window.month_panel.isHidden()
    window.open_account_history('sessions')
    assert window.stack.currentIndex() == 3
    assert notices == []


def test_new_widgets_paint(qt_app):
    from datetime import date
    dots = WeekDots('#5FE0C2')
    dots.resize(320, 62)
    dots.set_state([0, 2], 3)
    cells = [DayCell(status, '#7AA8FF', .5, today) for status in
             ('Tamamlandı', 'Telafi', 'Kısmi', 'Kaçırıldı', 'Dinlenme', 'Gelecek', 'Bugün') for today in (False, True)]
    calendar = MonthCalendar()
    calendar.resize(360, 300)
    calendar.set_state(date(2026, 12, 1), date(2026, 12, 23), {date(2026, 12, 24): ['#78A9FF']}, date(2026, 12, 25))
    for widget in [dots, calendar] + cells:
        if isinstance(widget, DayCell):
            widget.resize(20, 28)
        assert not widget.grab().isNull()
        widget.deleteLater()
