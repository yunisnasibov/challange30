"""Örnek veriyle bütün ekranların görüntüsünü kaydeder; kişisel veriye dokunmaz.

Kullanım:  python scripts/capture.py <çıktı klasörü>
"""
from datetime import datetime, timedelta
import os
from pathlib import Path
import sys
import tempfile
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QLocale
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPixmap
from PySide6.QtWidgets import QApplication

from challenge30.database import Repository
from challenge30.domain import WorkdayService
from challenge30.integrations import asset_path
from challenge30.ui import dialogs, main_window
from challenge30.ui.theme import STYLE

GOALS = [('Trading', 14400, list(range(7)), '#5FE0C2', 'CCPCCCMCCCC', 7800),
         ('Kodlama', 14400, list(range(7)), '#7AA8FF', 'CCCCPCCCCCC', 5076),
         ('İngilizce', 7200, [0, 1, 2, 3, 4], '#B79CFF', 'CCCCCCCCCCC', 7920),
         ('Kitap Okuma', 900, list(range(7)), '#F2C063', 'CMCCCPCCCCC', 0)]


def seed(repo, today, empty_yesterday=False):
    """Eleven days of history ending yesterday, plus part of today."""
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge['id'], today - timedelta(days=400))
    start = today - timedelta(days=11)
    for name, target, weekdays, color, history, today_seconds in GOALS:
        ident = repo.add_challenge(name, 'seconds', target, start, weekdays, color)
        for index, mark in enumerate(history):
            day = start + timedelta(days=index)
            goal = repo.day_goal(ident, day)
            if goal is None or goal['rest'] or mark == 'M' or (empty_yesterday and index == len(history) - 1):
                continue
            repo.add_entry(ident, day, target if mark == 'C' else target * .5)
        if today_seconds:
            repo.add_entry(ident, today, today_seconds)
    # Haftada 3 gün spor ve birkaç görev (Görevler sayfası ve Genel Bakış şeridi için).
    sport = repo.add_habit('Spor', 3, start, '#FF9FB0')
    for back in (11, 9, 7, 5, 4, 2, 1):
        repo.set_habit_day(sport, today - timedelta(days=back), True)
    repo.add_task('Fizik ödevi', 'ders', today - timedelta(days=1))
    repo.add_task('Müşteriye teklif', 'is', today, '18:00', 'Fiyatı güncelle')
    repo.add_task('Sunum hazırla', 'is', today + timedelta(days=2))
    repo.add_task('Kitap iade', 'kisisel', today + timedelta(days=9))
    done = repo.add_task('Matematik quiz', 'ders', today - timedelta(days=3))
    repo.set_task_done(done, True, datetime.combine(today - timedelta(days=4), datetime.min.time()))


def save(widget, path):
    """Render a widget (even a transparent scrolling page) on the app's dark ground."""
    canvas = QPixmap(widget.size())
    canvas.fill(QColor('#070B12'))
    widget.render(canvas)
    if not canvas.save(str(path)):
        raise RuntimeError(f'Görüntü kaydedilemedi: {path}')


def open_window(repo, app, width, height):
    window = main_window.MainWindow(repo)
    window.pulse.stop()
    window.resize(width, height)
    window.show()
    app.processEvents()
    return window


def close_window(window, app):
    window.pulse.stop()
    window.timer.pause()
    window._quitting = True
    window.pool.waitForDone(10000)
    window.tray.hide()
    if window.mini is not None:
        window.mini.hide()
    window.close()
    window.deleteLater()
    app.processEvents()


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else 'ekran-goruntuleri').resolve()
    out.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    QLocale.setDefault(QLocale(QLocale.Language.Turkish, QLocale.Country.Turkey))
    QFontDatabase.addApplicationFont(str(asset_path('Manrope.ttf')))
    app.setFont(QFont('Manrope', 10))
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    main_window.MainWindow.background_backup = lambda self: None
    main_window.set_windows_startup = lambda enabled: None
    names = ['genel-bakis', 'hedefler', 'istatistikler', 'gecmis', 'ayarlar', 'hesap', 'gorevler']
    with tempfile.TemporaryDirectory() as folder:
        repo = Repository(Path(folder) / 'ornek.sqlite3')
        today = WorkdayService(repo).logical_day(datetime.now())
        seed(repo, today)
        for width, height, tag in ((1440, 960, ''), (1120, 740, '-kucuk')):
            window = open_window(repo, app, width, height)
            for index, name in enumerate(names):
                window.show_page(index)
                window.pool.waitForDone(10000)
                app.processEvents()
                app.processEvents()
                save(window, out / f'{index + 1}-{name}{tag}.png')
                save(window.stack.widget(index).widget(), out / f'{index + 1}-{name}{tag}-tum-sayfa.png')
            if not tag:
                window.show_page(0)
                kodlama = next(c for c in repo.list_challenges() if c['name'] == 'Kodlama')
                window._goal_cards[kodlama['id']]['button'].click()
                window.tick()
                app.processEvents()
                save(window, out / '6-zamanlayici-calisiyor.png')
                window._hidden_to_tray = True
                window.update_mini()
                app.processEvents()
                save(window.mini, out / '7-mini-zamanlayici.png')
                window._hidden_to_tray = False
                window.update_mini()
                window.stop_timer()
                reading = next(c for c in repo.list_challenges() if c['name'] == 'Kitap Okuma')
                repo.add_entry(reading['id'], today, 900)
                window.refresh()                                   # hedef tamamlandı: konfeti + bildirim
                for _ in range(22):
                    window.confetti._advance()
                app.processEvents()
                save(window, out / '16-kutlama.png')
                window.confetti.pieces.clear()
                window.confetti.hide()
                window.toast.hide()
                window.stack.widget(0).verticalScrollBar().setValue(420)
                app.processEvents()
                save(window, out / '17-rozetler.png')
                window.stack.widget(0).verticalScrollBar().setValue(0)
                trading = repo.list_challenges()[0]
                for title, dialog in (('8-gun-penceresi', dialogs.DayDialog(repo, trading, today, window)),
                                      ('9-hedef-duzenle', dialogs.ChallengeDialog(repo, window, trading))):
                    dialog.show()
                    app.processEvents()
                    save(dialog, out / f'{title}.png')
                    dialog.done(0)
                    dialog.deleteLater()
            close_window(window, app)
        repo.close()
        repo = Repository(Path(folder) / 'bos-gun.sqlite3')
        seed(repo, today, empty_yesterday=True)
        window = open_window(repo, app, 1440, 960)
        save(window, out / '10-bos-gunden-sonra.png')
        close_window(window, app)
        repo.close()
        # Günlerce hiç çalışılmamış dönem + arşivde bir hedef: başlangıç ekranı ve geri alma.
        repo = Repository(Path(folder) / 'bos-donem.sqlite3')
        for challenge in repo.list_challenges():
            repo.archive_challenge(challenge['id'], today - timedelta(days=400))
        begin = today - timedelta(days=16)
        research = repo.add_challenge('arastirma', 'seconds', 14400, begin, list(range(7)), '#7AA8FF')
        repo.add_challenge('Kitap Okuma', 'seconds', 900, begin, list(range(7)), '#F2C063')
        business = repo.add_challenge('biznesimiz', 'seconds', 14400, begin, [0, 1, 2, 3, 4, 5], '#5FE0C2')
        repo.add_entry(business, begin, 6800)
        repo.add_entry(business, begin + timedelta(days=1), 16452)
        repo.add_entry(research, today, 13)
        repo.archive_challenge(business)
        window = open_window(repo, app, 1440, 960)
        save(window, out / '11-hic-calisilmamis-donem.png')
        window.archived_cb.setChecked(True)
        window.show_page(1)
        app.processEvents()
        save(window, out / '12-hedefler-arsivle.png')
        for title, dialog in (('13-yeni-donem-penceresi', dialogs.ChallengeDialog(repo, window, repo.get_challenge(research), True)),
                              ('14-gun-penceresi-bos', dialogs.DayDialog(repo, repo.get_challenge(research), today, window))):
            dialog.show()
            app.processEvents()
            save(dialog, out / f'{title}.png')
            dialog.done(0)
            dialog.deleteLater()
        for index, name in ((2, 'istatistikler'), (3, 'gecmis'), (4, 'ayarlar'), (5, 'hesap')):
            window.show_page(index)
            window.pool.waitForDone(10000)
            app.processEvents()
            app.processEvents()
            save(window, out / f'15-bos-donem-{name}.png')
        close_window(window, app)
        repo.close()
    print(f'{len(list(out.glob("*.png")))} görüntü kaydedildi: {out}')
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException:
        traceback.print_exc()
        raise SystemExit(1)
