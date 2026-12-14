"""Ayarlar → Güncelleme: GitHub'da yeni sürüm var mı, varsa tek düğmeyle indir ve yeniden başlat.

İnternet yalnız burada kullanılır; "Otomatik denetle" kapatılırsa uygulama kendiliğinden
hiç bağlanmaz. Ağ işleri arka plan iş parçacığında yapılır, arayüz donmaz.
"""
from __future__ import annotations

import logging
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout

from .. import __version__, updater
from .dialogs import confirm, info
from .theme import button, label, panel
from .widgets import Toggle

LOGGER = logging.getLogger(__name__)
CHECK_EVERY_MS = 6 * 60 * 60 * 1000
FIRST_CHECK_MS = 12000


class UpdateMixin:
    def init_updates(self, auto=None):
        """``auto``: açılışta ve 6 saatte bir kendiliğinden denetle (paketli kurulumda varsayılan)."""
        self._update = None
        self._update_error = ''
        self._update_checked = None
        self._update_job = None
        self._update_progress = (0, 0)
        self.update_poll = QTimer(self)
        self.update_poll.setInterval(300)
        self.update_poll.timeout.connect(self.poll_update_job)
        self.update_check_timer = QTimer(self)
        self.update_check_timer.setInterval(CHECK_EVERY_MS)
        self.update_check_timer.timeout.connect(lambda: self.check_updates(manual=False))
        self._update_target = updater.install_target()
        if auto is None:
            auto = self._update_target is not None
        if self._update_target is not None:
            try:
                updater.cleanup_old()
            except Exception:
                LOGGER.exception('Eski güncelleme dosyaları temizlenemedi')
        if auto and self.repo.get_setting('update_check', True):
            self.update_check_timer.start()
            QTimer.singleShot(FIRST_CHECK_MS, lambda: self.check_updates(manual=False))
        self.paint_update_status()

    # ---- arka plan işi ------------------------------------------------------------------
    def _run_job(self, kind, work):
        if self._update_job and not self._update_job['done']:
            return False
        job = {'kind': kind, 'done': False, 'result': None, 'error': ''}

        def run():
            try:
                job['result'] = work()
            except Exception as exc:          # ağ yok, GitHub cevap vermedi...
                LOGGER.warning('Güncelleme işi başarısız: %s', exc, exc_info=True)
                job['error'] = str(exc) or exc.__class__.__name__
            finally:
                job['done'] = True
        self._update_job = job
        threading.Thread(target=run, name=f'guncelleme-{kind}', daemon=True).start()
        self.update_poll.start()
        self.paint_update_status()
        return True

    def poll_update_job(self):
        job = self._update_job
        if job is None:
            self.update_poll.stop()
            return
        if not job['done']:
            self.paint_update_status()
            return
        self.update_poll.stop()
        self._update_job = None
        if job['kind'] == 'check':
            self.finish_check(job)
        else:
            self.finish_download(job)

    # ---- denetleme ----------------------------------------------------------------------
    def check_updates(self, manual=True):
        self._update_manual = manual
        self._run_job('check', lambda: updater.check(__version__))

    def finish_check(self, job):
        self._update_checked = datetime.now()
        if job['error']:
            self._update_error = job['error']
            if self._update_manual:
                info(self, 'Güncelleme', f"GitHub'a ulaşılamadı:\n{job['error']}")
        else:
            self._update_error = ''
            found = job['result']
            was_known = bool(self._update and self._update.get('latest') == found.get('latest'))
            self._update = found
            if found['newer'] and not was_known and not self._update_manual and hasattr(self, 'notify'):
                self.notify('Challenge 30 güncellemesi hazır',
                            f"{found['latest']} sürümü çıktı. Ayarlar → Güncelleme'den tek tıkla kurabilirsin.")
            elif self._update_manual and not found['newer']:
                info(self, 'Güncelleme', f'Bu bilgisayardaki sürüm ({__version__}) en güncel sürüm.')
        self.paint_update_status()

    # ---- indirme ve kurma ---------------------------------------------------------------
    def start_update(self, *_):
        found = self._update or {}
        asset = found.get('asset')
        if not (found.get('newer') and asset and self._update_target):
            return
        size = f"{asset['size'] / 1048576:.0f} MB" if asset.get('size') else 'paket'
        if not confirm(self, 'Güncelle ve Yeniden Başlat',
                       f"Challenge 30 {found['latest']} indirilecek ({size}). Bitince uygulama kapanıp yeni "
                       'sürümle yeniden açılır.\n\nVerilerin ve ayarların değişmez; çalışan zamanlayıcı önce kaydedilir.'):
            return
        folder = Path(tempfile.mkdtemp(prefix='challenge30-guncelleme-'))
        self._update_folder = folder

        def progress(got, total):
            self._update_progress = (got, total)
        self._run_job('download', lambda: updater.download(asset, folder / 'indirilen', progress))

    def finish_download(self, job):
        if job['error']:
            info(self, 'Güncellenemedi', f"Paket indirilemedi:\n{job['error']}\n\nUygulama olduğu gibi çalışmaya devam ediyor.")
            self.paint_update_status()
            return
        try:
            command = updater.prepare(job['result'], self._update_target, os.getpid(), work=self._update_folder)
            updater.launch(command)
        except Exception as exc:
            LOGGER.exception('Güncelleme hazırlanamadı')
            info(self, 'Güncellenemedi', f'Yeni sürüm yerine konamadı:\n{exc}\n\nUygulama olduğu gibi çalışmaya devam ediyor.')
            self.paint_update_status()
            return
        LOGGER.info('Güncelleme başlatıldı: %s → %s', __version__, (self._update or {}).get('latest'))
        self.update_status.setText('Yeni sürüm kuruluyor; uygulama birazdan yeniden açılacak…')
        QTimer.singleShot(300, self.quit_app)

    # ---- Ayarlar paneli -----------------------------------------------------------------
    def build_update_panel(self, box):
        """Ayarlar'daki "Uygulama" kartının güncelleme satırları."""
        self.update_auto = Toggle('Otomatik denetle')
        self.update_auto.setChecked(bool(self.repo.get_setting('update_check', True)))
        self.update_auto.toggled.connect(self.set_update_auto)
        self.setting_row(box, 'Güncellemeleri otomatik denetle', 'Açılışta ve 6 saatte bir GitHub\'da yeni sürüm var mı diye bakar. '
                                                                 'Kapalıyken uygulama internete hiç bağlanmaz.', self.update_auto, True)
        frame = QFrame()
        frame.setObjectName('row')
        frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(0, 12, 0, 12)
        inner.setSpacing(6)
        head = QHBoxLayout()
        title = label('Güncelleme', 'setname')
        title.setStyleSheet('font-size:16px;font-weight:600;')
        head.addWidget(title)
        head.addStretch()
        self.update_check_button = button('Şimdi denetle', lambda checked=False: self.check_updates(manual=True))
        self.update_check_button.setObjectName('outline')
        head.addWidget(self.update_check_button)
        inner.addLayout(head)
        self.update_status = label('', 'soft')
        self.update_status.setWordWrap(True)
        self.update_status.setStyleSheet('font-size:13px;')
        inner.addWidget(self.update_status)
        self.update_detail = label('', 'rowhint')
        self.update_detail.setWordWrap(True)
        inner.addWidget(self.update_detail)
        self.update_install_button = button('Güncelle ve yeniden başlat', self.start_update)
        self.update_install_button.setObjectName('primary')
        inner.addWidget(self.update_install_button, 0, Qt.AlignmentFlag.AlignLeft)
        box.addWidget(frame)

    def set_update_auto(self, on):
        self.repo.set_setting('update_check', bool(on))
        if on and self._update_target is not None:
            self.update_check_timer.start()
        else:
            self.update_check_timer.stop()

    def paint_update_status(self):
        if not hasattr(self, 'update_status') or not hasattr(self, 'update_poll'):
            return
        found = self._update or {}
        job = self._update_job
        busy = bool(job and not job['done'])
        can_install = bool(found.get('newer') and found.get('asset') and self._update_target is not None)
        self.update_install_button.setVisible(can_install and not busy)
        if hasattr(self, 'update_chip'):
            self.update_chip.setVisible(can_install)
            if can_install:
                self.update_chip.setText(f"Güncelleme var · {found['latest']}")
        self.update_check_button.setEnabled(not busy)
        if busy and job['kind'] == 'download':
            got, total = self._update_progress
            share = f' · %{int(got * 100 / total)}' if total else ''
            text = f"{found.get('latest')} indiriliyor{share}…"
        elif busy:
            text = 'GitHub\'da yeni sürüm aranıyor…'
        elif found.get('newer'):
            text = f"Yeni sürüm hazır: {found['latest']} (bu bilgisayarda {__version__})."
            if not found.get('asset'):
                text += ' Bu bilgisayar için paket henüz yok.'
        elif self._update_error:
            text = f"Bu sürüm: {__version__}. GitHub'a ulaşılamadı."
        elif found:
            text = f'Bu sürüm: {__version__} · en güncel.'
        else:
            text = f'Bu sürüm: {__version__}.'
        self.update_status.setText(text)
        detail = []
        if self._update_target is None:
            detail.append('Kaynak koddan çalışıyor: güncelleme yerine kodu güncelle.')
        if self._update_checked:
            detail.append(f'Son kontrol {self._update_checked:%H:%M}')
        others = self.other_versions()
        if others:
            detail.append(others)
        self.update_detail.setText(' · '.join(detail))

    def other_versions(self):
        """Senkrondaki diğer bilgisayarın sürümü farklıysa söyler."""
        engine = getattr(self, 'sync', None)
        if engine is None or not engine.enabled:
            return ''
        try:
            states = engine.remote_states()
        except Exception:
            return ''
        notes = []
        for state in states:
            version = state.get('app_version')
            if version and version != __version__:
                where = state.get('platform') or 'Diğer bilgisayar'
                newer = updater.parse_version(version) > updater.parse_version(__version__)
                notes.append(f"{where}'ta {version} var" + (' (bu bilgisayarı da güncelle)' if newer else ' (onu da güncelle)'))
        return ' · '.join(notes)
