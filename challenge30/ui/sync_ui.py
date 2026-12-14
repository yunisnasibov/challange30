"""Senkron (Google Drive) için arayüz: düzenli eşitleme, Ayarlar paneli, "Buraya al".

MainWindow bu sınıfı karışım olarak alır. ``self.sync`` yoksa (testler, eski kurulum)
her şey sessizce devre dışı kalır.
"""
from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QPushButton, QVBoxLayout

from ..sync import FOLDER_NAME, drive_candidates
from .dialogs import confirm, info
from .theme import button, label, panel

LOGGER = logging.getLogger(__name__)
SYNC_INTERVAL_MS = 15000
TAKEOVER_WAIT_SECONDS = 60


class SyncMixin:
    """Ortak klasörle düzenli eşitleme ve tek zamanlayıcı kuralı."""

    # ---- kurulum ------------------------------------------------------------------------
    def init_sync(self, engine):
        self.sync = engine
        self._takeover = None
        self._remote_timer = None
        self.sync_timer = QTimer(self)
        self.sync_timer.setInterval(SYNC_INTERVAL_MS)
        self.sync_timer.timeout.connect(self.sync_step)
        self.paint_sync_status()
        if engine is None:
            return
        self.sync_timer.start()
        QTimer.singleShot(600, self.sync_step)
        QTimer.singleShot(1800, self.offer_found_drive)

    def sync_on(self):
        return getattr(self, 'sync', None) is not None and self.sync.enabled

    def timer_info(self):
        state = self.timer.state
        if state == 'idle':
            return {'state': 'idle'}
        challenge = self.repo.get_challenge(self.timer.challenge_id) if self.timer.challenge_id else None
        return {'state': state, 'challenge': challenge['name'] if challenge else '',
                'elapsed': int(self.timer.elapsed), 'at': datetime.now().isoformat(timespec='seconds')}

    # ---- düzenli eşitleme ---------------------------------------------------------------
    def sync_step(self, force=False):
        if not self.sync_on() or self._timer_fault:
            self.paint_sync_status()
            return
        if self.repo.conn.in_transaction:
            return
        running = self.timer.state == 'running'
        result = self.sync.poll(self.timer_info(), running=running, force_publish=force)
        try:
            self._remote_timer = self.sync.remote_timer() if self.timer.state != 'running' else None
        except Exception:
            self._remote_timer = None
        if result.get('adopted'):
            self.after_adopt(result['adopted'])
        request = result.get('takeover')
        if request:
            self.hand_over_timer(request)
        self.paint_sync_status()

    def sync_soon(self):
        """Bir değişiklikten sonra (ör. zamanlayıcı durdu) birkaç saniye içinde gönder."""
        if self.sync_on():
            QTimer.singleShot(2500, self.sync_step)

    def after_adopt(self, adopted):
        try:
            self.timer.after_sync()
        except Exception:
            LOGGER.exception('Zamanlayıcı senkron sonrası güncellenemedi')
        self._signatures = {}
        self.reload_preferences()
        self.refresh()
        source = adopted.get('from') or 'Diğer bilgisayar'
        added = adopted.get('added') or {}
        extra = sum(added.values()) if added else 0
        text = f'{source} bilgisayarındaki değişiklikler alındı'
        if extra:
            text += f'; buradaki {extra} kayıt da eklendi'
        if hasattr(self, 'toast'):
            self.toast.announce(text)

    def hand_over_timer(self, request):
        """Diğer bilgisayar zamanlayıcıyı istedi: burada durdur ve bildir."""
        try:
            if self.timer.state == 'running':
                self.timer.pause()
            self.sync.release(request, {'state': 'idle'})
        except Exception:
            LOGGER.exception('Zamanlayıcı devredilemedi')
            return
        self.refresh()
        if hasattr(self, 'toast'):
            self.toast.announce(f"Zamanlayıcı {request.get('from') or 'diğer bilgisayar'}a alındı")

    # ---- tek zamanlayıcı ----------------------------------------------------------------
    def remote_running(self):
        if not self.sync_on():
            return None
        try:
            return self.sync.remote_timer()
        except Exception:
            LOGGER.exception('Diğer bilgisayarın zamanlayıcısı okunamadı')
            return None

    def guard_start(self, start):
        """Başka bilgisayarda zamanlayıcı çalışıyorsa önce onu durdurmayı ister; sonra ``start``."""
        remote = self.remote_running()
        if not remote or self.timer.state == 'running':
            start()
            return
        where = remote.get('name') or 'Diğer bilgisayar'
        if not confirm(self, 'Zamanlayıcı Başka Bilgisayarda',
                       f"Zamanlayıcı şu an {where}'da çalışıyor ({remote.get('challenge') or 'bir hedef'}).\n\n"
                       f"Onu durdurup burada başlatayım mı? Orada sayılan süre kaydedilir ve buraya gelir."):
            return
        self.sync.request_takeover(remote['device_id'])
        self._takeover = {'device': remote['device_id'], 'where': where, 'start': start,
                          'since': datetime.now()}
        self.timer_status.setText(f'{where} zamanlayıcısı durduruluyor…')
        self.start_button.setEnabled(False)
        QTimer.singleShot(3000, self.wait_takeover)

    def wait_takeover(self):
        pending = self._takeover
        if not pending:
            return
        try:
            done = self.sync.takeover_done(pending['device'])
        except Exception:
            done = False
        waited = (datetime.now() - pending['since']).total_seconds()
        if not done and waited < TAKEOVER_WAIT_SECONDS:
            QTimer.singleShot(3000, self.wait_takeover)
            return
        self._takeover = None
        self.sync.clear_request()
        self.start_button.setEnabled(True)
        if done:
            self.sync_step()                      # durdurulan oturumu içeren kopyayı al
        elif not confirm(self, 'Cevap Gelmedi',
                         f"{pending['where']} cevap vermedi (kapalı ya da çevrimdışı olabilir).\n\n"
                         'Yine de burada başlatayım mı? İki bilgisayarda sayılan süreler sonra birleştirilir; '
                         'aynı zaman iki kez sayılmaz.'):
            self.update_timer()
            return
        pending['start']()

    # ---- Ayarlar paneli -----------------------------------------------------------------
    def build_sync_panel(self, box):
        """Ayarlar'daki "Senkronizasyon ve yedekleme" kartının Google Drive satırı."""
        from .theme import icon_label, line, with_icon
        row = QHBoxLayout()
        row.setSpacing(16)
        row.setContentsMargins(0, 8, 0, 10)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        title = label('Google Drive', 'setname')
        title.setStyleSheet('font-size:16px;font-weight:600;')
        texts.addWidget(title)
        self.sync_status = label('', 'soft')
        self.sync_status.setWordWrap(True)
        self.sync_status.setStyleSheet('font-size:13px;')
        texts.addWidget(self.sync_status)
        self.sync_detail = label('', 'rowhint')
        self.sync_detail.setWordWrap(True)
        texts.addWidget(self.sync_detail)
        row.addLayout(texts, 1)
        buttons = QVBoxLayout()
        buttons.setSpacing(6)
        self.sync_connect_button = with_icon(button('Bağlan', self.connect_drive), 'link', '#5FE0C2', 17)
        self.sync_connect_button.setObjectName('outline')
        self.sync_connect_button.setToolTip('Google Drive\'a bağla: veriler diğer bilgisayarınla aynı kalır.')
        self.sync_now_button = with_icon(button('Şimdi eşitle', lambda checked=False: self.sync_step(force=True)), 'refresh', '#5FE0C2', 16)
        self.sync_now_button.setObjectName('outline')
        self.sync_off_button = button('Bağlantıyı kes', self.disconnect_drive)
        self.sync_off_button.setObjectName('ghost')
        for widget in (self.sync_connect_button, self.sync_now_button, self.sync_off_button):
            buttons.addWidget(widget)
        buttons.addStretch()
        row.addLayout(buttons)
        box.addLayout(row)
        box.addWidget(line())
        self.paint_sync_status()

    def paint_sync_status(self):
        if not hasattr(self, 'sync_status'):
            return
        engine = getattr(self, 'sync', None)
        on = self.sync_on()
        self.sync_connect_button.setVisible(engine is not None and not on)
        self.sync_now_button.setVisible(on)
        self.sync_off_button.setVisible(on)
        if engine is None:
            self.sync_status.setText('Bu kurulumda senkron kullanılamıyor.')
            self.sync_detail.setText('')
            return
        if not on:
            self.sync_status.setText('Kapalı · veriler yalnız bu bilgisayarda.')
            self.sync_detail.setText('Bağlanınca veriler, ayarlar ve zamanlayıcı Google Drive üzerinden diğer '
                                     'bilgisayarınla aynı kalır. Aynı anda yalnız bir bilgisayarda zamanlayıcı çalışır.')
            return
        parts = [f"Açık · {engine.folder}"]
        if engine.last_error:
            parts = [f"Drive'a ulaşılamadı: {engine.last_error}"]
        self.sync_status.setText(parts[0])
        others = []
        try:
            for state in engine.remote_states():
                status = 'şu an açık' if engine.online(state) else f'son görülme {state.get("heartbeat", "")[:16].replace("T", " ")}'
                others.append(f"{state.get('platform') or state.get('name')}: {status}")
        except Exception:
            pass
        detail = [engine.last_event] if engine.last_event else []
        detail += others or ['Diğer bilgisayar henüz bağlanmadı.']
        self.sync_detail.setText(' · '.join(detail))

    def connect_drive(self, *_args, folder=None):
        engine = self.sync
        if folder is None:
            found = drive_candidates()
            if len(found) == 1:
                folder = found[0]
            else:
                start = str(found[0]) if found else str(Path.home())
                chosen = QFileDialog.getExistingDirectory(self, "Google Drive klasörünü seç (Drive'ım)", start)
                if not chosen:
                    return
                folder = Path(chosen)
        engine.connect(Path(folder))
        try:
            remote = engine.newest_remote()
        except Exception:
            remote = None
        if remote and engine.gen == 0:
            when = (remote.get('published_at') or '')[:16].replace('T', ' ')
            if not confirm(self, 'Drive\'da Veri Bulundu',
                           f"Google Drive'da {remote.get('platform') or 'diğer bilgisayar'} verileri var (son kayıt {when}).\n\n"
                           'Bu bilgisayar o verileri kullansın mı? Buradaki şimdiki verilerin yedeği alınır.'):
                engine.disconnect()
                self.paint_sync_status()
                return
        self.sync_step(force=True)
        if engine.enabled and not engine.last_error:
            info(self, 'Senkron Açık', f"Veriler şu klasörde eşitleniyor:\n{engine.folder}")

    def disconnect_drive(self, *_):
        if not confirm(self, 'Senkronu Kapat', 'Bu bilgisayar Google Drive ile eşitlemeyi bıraksın mı? '
                                               'Buradaki veriler silinmez; Drive\'daki kopya da kalır.'):
            return
        try:
            self.sync.shutdown(self.timer_info())
        except Exception:
            LOGGER.exception('Kapatmadan önce gönderilemedi')
        self.sync.disconnect()
        self.paint_sync_status()

    def offer_found_drive(self):
        """İlk açılışta (ör. Mac'te) Drive'da Challenge 30 verisi varsa bağlanmayı önerir."""
        engine = getattr(self, 'sync', None)
        if engine is None or engine.enabled or engine.state.get('offered'):
            return
        for root in drive_candidates():
            target = root / FOLDER_NAME
            if (target / 'cihazlar').is_dir():
                engine.state['offered'] = True
                engine._save_state()
                if confirm(self, 'Google Drive\'da Veri Bulundu',
                           'Google Drive\'da Challenge 30 verilerin bulundu. Bu bilgisayarda da aynı veriler '
                           'kullanılsın ve iki bilgisayar eşit kalsın mı?'):
                    self.connect_drive(folder=target)
                return

    def sync_shutdown(self):
        engine = getattr(self, 'sync', None)
        if engine is not None:
            engine.shutdown(self.timer_info())
