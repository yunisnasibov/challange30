"""Ekran geçişlerinin ve çizimin süresini örnek veriyle ölçer; kişisel veriye dokunmaz.

Kullanım:  python scripts/olc.py
"""
from datetime import datetime, timedelta
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import QLocale
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication

from capture import seed
from challenge30.database import Repository
from challenge30.domain import WorkdayService
from challenge30.integrations import asset_path
from challenge30.ui import main_window
from challenge30.ui.theme import STYLE


def measure(label, action, repeat=7):
    samples = []
    for _ in range(repeat):
        begin = time.perf_counter()
        action()
        samples.append((time.perf_counter() - begin) * 1000)
    print(f'{label:<34} ortanca {statistics.median(samples):7.1f} ms   en uzun {max(samples):7.1f} ms')


def main():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    QLocale.setDefault(QLocale(QLocale.Language.Turkish, QLocale.Country.Turkey))
    QFontDatabase.addApplicationFont(str(asset_path('Manrope.ttf')))
    app.setFont(QFont('Manrope', 10))
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    main_window.MainWindow.background_backup = lambda self: None
    main_window.set_windows_startup = lambda enabled: None
    main_window.info = lambda *args: None
    with tempfile.TemporaryDirectory() as folder:
        repo = Repository(Path(folder) / 'olcum.sqlite3')
        today = WorkdayService(repo).logical_day(datetime.now())
        seed(repo, today)
        begin = time.perf_counter()
        window = main_window.MainWindow(repo)
        window.pulse.stop()
        window.resize(1440, 960)
        window.show()
        app.processEvents()
        window.grab()
        print(f'{"açılış (pencere + ilk çizim)":<34} {(time.perf_counter() - begin) * 1000:7.1f} ms')

        def settle():
            window.pool.waitForDone(10000)
            app.processEvents()
            app.processEvents()
            window.grab()

        def page(index):
            def run():
                window.show_page(index)
                settle()
            return run

        for index, name in enumerate(['Genel Bakış', 'Hedefler', 'İstatistikler', 'Geçmiş', 'Ayarlar']):
            measure(f'sayfaya geçiş: {name}', page(index))
        window.show_page(0)
        settle()

        def refresh():
            window.refresh()
            settle()
        measure('yenileme (her işlemden sonra)', refresh)
        measure('yalnız dağ görseli çizimi', lambda: window.hero.grab(), 15)
        measure('yalnız pencere çizimi', lambda: window.grab(), 15)

        bar = window.stack.widget(0).verticalScrollBar()

        def scroll():
            for step in range(0, bar.maximum() + 1, max(1, bar.maximum() // 12)):
                bar.setValue(step)
                app.processEvents()
                window.grab()
            bar.setValue(0)
        measure('kaydırma (12 adım)', scroll, 3)

        def timer_round():
            window.start_pause()
            settle()
            window.tick()
            settle()
            window.stop_timer()
            settle()
        measure('zamanlayıcı başlat + durdur', timer_round, 3)
        measure('saniyelik tik (çalışırken)', lambda: (window.tick(), app.processEvents(), window.grab()), 10)
        window.timer.pause()
        window._quitting = True
        window.pool.waitForDone(10000)
        window.tray.hide()
        window.close()
        window.deleteLater()
        app.processEvents()
        repo.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
