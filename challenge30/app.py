"""Uygulama yaşam döngüsü ve komut satırı giriş noktası."""
import argparse
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import sys
from PySide6.QtCore import QLocale,QTimer,QTranslator,QLibraryInfo,QLockFile
from PySide6.QtGui import QFont,QIcon,QFontDatabase
from PySide6.QtNetwork import QLocalServer,QLocalSocket
from PySide6.QtWidgets import QApplication,QMessageBox,QSystemTrayIcon,QFileDialog
from .database import Repository,DatabaseRecoveryError
from .integrations import data_directory,asset_path
from .ui.theme import STYLE

def instance_lock(data):
    """Claim a data directory before probing or replacing its IPC endpoint."""
    lock=QLockFile(str(Path(data)/'challenge30.lock'))
    # A long-running instance must not lose its lock merely because it is old.
    # QLockFile can still recognize a lock belonging to a dead local process.
    lock.setStaleLockTime(0)
    return lock if lock.tryLock(0) else None

def startup_maintenance(repo):
    """Join saved five-second timer pieces so the data file stays small and fast.

    Totals per day never change. Before the first large clean-up a separate
    safety copy is written next to the regular backups. Any problem is logged
    and skipped: maintenance must never keep the application from opening.
    """
    try:
        pending=repo.compact_sessions(dry_run=True)
        if not pending:return 0
        if pending>2000:
            from datetime import datetime
            from .backups import BackupService
            service=BackupService(repo)
            service.manual_backup(service.directory/f'birlestirme-oncesi-{datetime.now():%Y%m%d-%H%M%S}.sqlite3')
        removed=repo.compact_sessions()
        if removed>2000:repo.reclaim_space()
        logging.getLogger(__name__).info('Kayıt bakımı: %s parça birleştirildi',removed)
        return removed
    except Exception:
        logging.getLogger(__name__).exception('Kayıt bakımı atlandı')
        return 0

def fit_to_screen(window):
    """Keep the first window inside small or scaled displays (e.g. 1366x768, 150%)."""
    try:
        screen=window.screen() or QApplication.primaryScreen()
        if screen is None:return
        area=screen.availableGeometry()
        width=min(window.width(),max(window.minimumWidth(),area.width()-24))
        height=min(window.height(),max(window.minimumHeight(),area.height()-48))
        window.resize(width,height)
        window.move(area.x()+max(0,(area.width()-width)//2),area.y()+max(0,(area.height()-height-32)//2))
    except Exception:
        logging.getLogger(__name__).exception('Pencere ekrana sığdırılamadı')

def main(argv=None):
    parser=argparse.ArgumentParser(description='Challenge 30 · Türkçe hedef takibi')
    parser.add_argument('--tray',action='store_true',help='Sistem tepsisinde aç')
    parser.add_argument('--data-dir',type=Path,help='Veri dizini (test veya taşınabilir kullanım)')
    parser.add_argument('--smoke-test',action='store_true',help='Arayüzü aç, kısa kontrol sonrası güvenle çık')
    parser.add_argument('--screenshot',type=Path,help='Açılış ekranını PNG olarak kaydet')
    args=parser.parse_args(argv)
    app=QApplication(sys.argv[:1]); app.setApplicationName('Challenge30'); app.setOrganizationName('Challenge30')
    app.setApplicationDisplayName('Challenge 30'); app.setQuitOnLastWindowClosed(False)
    QLocale.setDefault(QLocale(QLocale.Language.Turkish,QLocale.Country.Turkey))
    QFontDatabase.addApplicationFont(str(asset_path('Manrope.ttf')))
    app.setFont(QFont('Manrope',10)); app.setStyle('Fusion'); app.setStyleSheet(STYLE)
    app.setWindowIcon(QIcon(str(asset_path('icon-mac.svg' if sys.platform=='darwin' else 'icon.svg'))))
    translator=QTranslator(app)
    if translator.load('qtbase_tr',QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):app.installTranslator(translator)
    data=args.data_dir or data_directory(); data.mkdir(parents=True,exist_ok=True)
    # The file lock is authoritative: simultaneous startup cannot remove a live
    # process's IPC endpoint or open the same timer database twice.
    import hashlib
    name='Challenge30-'+hashlib.sha256(str(data.resolve()).lower().encode()).hexdigest()[:20]
    lock=instance_lock(data)
    if lock is None:
        socket=QLocalSocket(); socket.connectToServer(name)
        if socket.waitForConnected(1000):socket.write(b'open'); socket.waitForBytesWritten(500); socket.disconnectFromServer(); return 0
        if args.smoke_test:
            print('Veri klasörü kilitli veya kilit oluşturulamadı.',file=sys.stderr);return 1
        QMessageBox.critical(None,'Uygulama Açılamadı','Bu veri klasörü başka bir Challenge 30 tarafından kullanılıyor veya klasöre yazılamıyor. Diğer uygulamayı kontrol edip yeniden deneyin.');return 1
    # Older releases only own the IPC endpoint. Respect an already running
    # older version as well, rather than deleting its endpoint during upgrade.
    socket=QLocalSocket(); socket.connectToServer(name)
    if socket.waitForConnected(300):
        socket.write(b'open');socket.waitForBytesWritten(500);socket.disconnectFromServer();lock.unlock();return 0
    handler=RotatingFileHandler(data/'challenge30.log',maxBytes=2_000_000,backupCount=3,encoding='utf-8')
    logging.basicConfig(handlers=[handler],level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s %(message)s')
    QLocalServer.removeServer(name); server=QLocalServer(app)
    if not server.listen(name):
        lock.unlock()
        QMessageBox.critical(None,'Uygulama Açılamadı','Uygulama kilidi oluşturulamadı. Diğer Challenge 30 pencerelerini kapatıp yeniden deneyin.'); return 1
    repo=None
    try:
        database_path=data/'challenge30.sqlite3'
        try:repo=Repository(database_path)
        except DatabaseRecoveryError as exc:
            if args.smoke_test:raise
            from .ui.dialogs import confirm,info
            info(None,'Veri Dosyası Açılamadı',f'{exc}\n\nÖzgün dosya korunuyor. Doğrulanmış bir yedek seçerek kurtarma yapabilirsiniz.')
            selected,_=QFileDialog.getOpenFileName(None,'Kurtarma İçin Yedek Seç',str(data/'yedekler'),'SQLite Yedeği (*.sqlite3 *.db)')
            if not selected:return 1
            if not confirm(None,'Verileri Kurtar','Özgün veri dosyası ve yan dosyaları kurtarma klasöründe korunacak. Seçtiğiniz yedek doğrulandıktan sonra veriler geri yüklenecek. Devam edilsin mi?'):return 1
            rescue=Repository.recover_database(database_path,selected)
            repo=Repository(database_path); repo.save_timer_state(None)
            info(None,'Veriler Kurtarıldı',f'Yedek geri yüklendi. Özgün dosyaların kopyası:\n{rescue}')
        startup_maintenance(repo)
        from .upgrades import apply_plan_rule
        apply_plan_rule(repo)
        from .ui.main_window import MainWindow
        from .sync import SyncEngine
        from . import __version__
        # Duman testi gerçek Drive klasörüne dokunmaz.
        try:sync=None if args.smoke_test else SyncEngine(repo,data,__version__)
        except Exception:
            logging.exception('Senkron başlatılamadı');sync=None
        window=MainWindow(repo,args.tray,sync);fit_to_screen(window)
        if not args.tray or args.smoke_test or not QSystemTrayIcon.isSystemTrayAvailable():window.show()
        def connect():
            client=server.nextPendingConnection()
            if client:
                client.waitForReadyRead(100); client.readAll(); window.show_normal(); client.disconnectFromServer(); client.deleteLater()
        server.newConnection.connect(connect)
        def save_exit():
            if repo is not None:
                window.timer.pause()
                try:window.sync_shutdown()
                except Exception:logging.exception('Kapanışta senkron yapılamadı')
                window.pool.waitForDone(); repo.close()
        app.aboutToQuit.connect(save_exit)
        if args.screenshot:
            def capture():
                args.screenshot.parent.mkdir(parents=True,exist_ok=True)
                if not window.grab().save(str(args.screenshot)):raise RuntimeError('Ekran görüntüsü kaydedilemedi.')
            QTimer.singleShot(1200,capture)
        if args.smoke_test:QTimer.singleShot(2600,window.quit_app)
        return app.exec()
    except Exception as exc:
        logging.exception('Uygulama açılamadı')
        if repo:
            try:repo.close()
            except Exception:pass
        if args.smoke_test:
            print(f'Uygulama açılamadı: {exc}',file=sys.stderr);return 1
        QMessageBox.critical(None,'Uygulama Açılamadı',f'{exc}\n\nMevcut veriler korunmuştur. Günlük dosyası: {data / "challenge30.log"}');return 1
    finally:server.close();lock.unlock()

if __name__=='__main__':raise SystemExit(main())
