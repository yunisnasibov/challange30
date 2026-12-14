import sys
import ctypes
import json
import logging
import math
import time
from datetime import date,datetime,timedelta
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,QTime,QObject,Signal,QRunnable,QThreadPool,QAbstractNativeEventFilter,QRectF
from PySide6.QtGui import QIcon,QAction,QColor
from PySide6.QtWidgets import (QMainWindow,QWidget,QFrame,QVBoxLayout,QHBoxLayout,QGridLayout,
    QStackedWidget,QScrollArea,QComboBox,QLineEdit,QProgressBar,QPushButton,QButtonGroup,QTableWidget,
    QTableWidgetItem,QHeaderView,QCheckBox,QTimeEdit,QDateEdit,QFileDialog,QSystemTrayIcon,QMenu,QDialog,
    QFormLayout,QDoubleSpinBox,QTextEdit,QSizePolicy)
import pyqtgraph as pg
from ..domain import WorkdayService
from ..reports import StatsService,completion_percent,is_complete
from ..backups import BackupService
from .planner_ui import PlannerMixin
from .sync_ui import SyncMixin
from .update_ui import UpdateMixin
from ..timer import TimerEngine
from .. import __version__
from ..integrations import asset_path,set_windows_startup,grouped_sessions,startup_title,IS_MAC
from .icons import goal_icon,pixmap as icon_pixmap
from .theme import (Landscape,ScenicPanel,CompactNumberBox,label,button,panel,icon_button,with_icon,icon_label,line,seg_bar,icon_box,duration,amount,percentage,nav_icon,COLORS,
    whole_percent,shown_percent,shown_amount,hours_text,dot_icon,short_hours,steps_text,step_place)
from .dialogs import ChallengeDialog,DayDialog,confirm,info,qdate,pydate
from .widgets import (DayCell,HeroBanner,Ring,StepChip,MiniTimer,Toggle,Bar,ColumnBars,GlowCard,Badge,Confetti,Toast,
    SmoothScrollArea)

LOGGER=logging.getLogger(__name__)
MONTHS=['Ocak','Şubat','Mart','Nisan','Mayıs','Haziran','Temmuz','Ağustos','Eylül','Ekim','Kasım','Aralık']
WEEKDAYS=['Pazartesi','Salı','Çarşamba','Perşembe','Cuma','Cumartesi','Pazar']
SHORT_DAYS=['Pzt','Sal','Çar','Per','Cum','Cmt','Paz']
NUMERIC_COLUMNS=('Gerçek Süre','Tamamlama','Tam Gün','Hedef Üstü','İlerleme','Gereken','Yapılan','Fark')
AHEAD,ON_TRACK,BEHIND,FAR_BEHIND='#5FE0C2','#9AA8B8','#F2C063','#FF9FB0'
NAV_OWNER={3:4,2:5}      # menüde olmayan sayfa hangi menü düğmesinin altında: Geçmiş → Ayarlar, İstatistikler → Hesap
def quantity(value,unit):
    """Hesap ve etiketlerde miktar: süre "3 sa 20 dk", işaretle "4 kez", diğerleri kendi birimiyle."""
    if unit=='seconds':return hours_text(value)
    if unit=='check':return f'{int(round(float(value)))} kez'
    return amount(round(float(value),2),unit)
MONTHS_TO=['Ocak\'a','Şubat\'a','Mart\'a','Nisan\'a','Mayıs\'a','Haziran\'a','Temmuz\'a','Ağustos\'a','Eylül\'e','Ekim\'e','Kasım\'a','Aralık\'a']
def month_to(month):
    """Yönelme ekli ay adı: 18 Aralık'a, 30 Eylül'e."""
    return MONTHS_TO[month-1]
def pace_text(value,unit):
    """Günlük tempo ("yetişmek için günde ...")."""
    return quantity(value,unit)
def extra_text(value,unit):
    """Günlük telafi önerisi: süre tam dakikaya yukarı yuvarlanır (en az 1 dk)."""
    return quantity(max(60,math.ceil(float(value)/60)*60),unit) if unit=='seconds' else quantity(value,unit)
TINTS={AHEAD:'rgba(95,224,194,38)',BEHIND:'rgba(242,192,99,40)',FAR_BEHIND:'rgba(255,159,176,40)',ON_TRACK:'rgba(255,255,255,16)'}
def blend(color,base='#0D131C',share=.38):
    """Hedef renginin koyu zemine karışmış, soluk hali (sonradan dolan günler için)."""
    a,b=QColor(color),QColor(base)
    return QColor(int(b.red()+(a.red()-b.red())*share),int(b.green()+(a.green()-b.green())*share),int(b.blue()+(a.blue()-b.blue())*share)).name()
MOTTOS=['Küçük adımlar dağ aşar.','Bugünkü emek, yarınki zirve.','Başlamak işin yarısıdır.','Damlaya damlaya göl olur.',
    'Dün yaptığın bugünü taşır; bugün yaptığın yarını.','Zirve bir günde çıkılmaz, bir günde de bırakılmaz.','Yavaş git ama durma.',
    'Bir saat odak, bir gün dağınıklıktan iyidir.','Her tam gün bir adım yukarı.','İstikrar yetenekten güçlüdür.',
    'Bugün kendine verdiğin sözü tut.','Zor gün de bir adımdır.','Sabırla koruk helva olur.','Emek olmadan yemek olmaz.']

class PercentageAxis(pg.AxisItem):
    def tickStrings(self,values,scale,spacing):
        return [percentage(v) if 0<=v<=100 else '' for v in values]
    def boundingRect(self):
        # Grid-enabled AxisItem otherwise clips labels centered at both endpoints.
        return super().boundingRect().adjusted(0,-15,0,15)

class QuietPlot(pg.PlotWidget):
    """Grafik fare tekerleğini yutmaz: tekerlek sayfayı kaydırmaya devam eder."""
    def wheelEvent(self,event):
        event.ignore()

class TaskSignals(QObject):
    done=Signal(str,str)
class BackupTask(QRunnable):
    def __init__(self,callback,title):super().__init__(); self.callback=callback; self.title=title; self.signals=TaskSignals()
    def run(self):
        try:result=self.callback(); self.signals.done.emit(self.title,str(result) if result else '')
        except Exception as exc:self.signals.done.emit('İşlem Başarısız',str(exc))

class ReportSignals(QObject):
    done=Signal(int,object,str)
class ReportTask(QRunnable):
    def __init__(self,repo,start,end,generation,now=None):
        super().__init__(); self.repo=repo; self.start=start; self.end=end; self.generation=generation; self.now=now; self.signals=ReportSignals()
    def run(self):
        snapshot=None
        try:
            from ..database import Repository
            snapshot=Repository(':memory:')
            # A short online snapshot provides a consistent persisted report while live work continues.
            with self.repo.lock:self.repo.conn.backup(snapshot.conn)
            # Rapor, pencerenin kullandığı saatle hesaplanır: "bugün" her iki yerde de aynı gündür.
            result=StatsService(snapshot,now=self.now).report(self.start,self.end)
            self.signals.done.emit(self.generation,result,'')
        except Exception as exc:self.signals.done.emit(self.generation,None,str(exc))
        finally:
            if snapshot:snapshot.close()

class HistoryTask(QRunnable):
    def __init__(self,repo,start,end,generation):
        super().__init__(); self.repo=repo; self.start=start; self.end=end; self.generation=generation; self.signals=ReportSignals()
    def run(self):
        snapshot=None
        try:
            from ..database import Repository
            snapshot=Repository(':memory:')
            with self.repo.lock:self.repo.conn.backup(snapshot.conn)
            rows=grouped_sessions(snapshot.list_sessions(self.start,self.end))
            self.signals.done.emit(self.generation,rows,'')
        except Exception as exc:self.signals.done.emit(self.generation,None,str(exc))
        finally:
            if snapshot:snapshot.close()

class PowerFilter(QAbstractNativeEventFilter):
    def __init__(self,window):super().__init__(); self.window=window
    def nativeEventFilter(self,event_type,message):
        if event_type in (b'windows_generic_MSG',b'windows_dispatcher_MSG'):
            try:
                from ctypes import wintypes
                msg=ctypes.cast(int(message),ctypes.POINTER(wintypes.MSG)).contents
                if msg.message==0x218 and msg.wParam==4:
                    self.window.timer.suspend()
                    try:self.window.sync_step(force=True)
                    except Exception:LOGGER.exception('Uyku öncesi senkron yapılamadı')
                # Windows kapanıyor ya da oturum kapanıyor: hiçbir şeye basılmasa da her şey hemen yazılır.
                elif msg.message==0x11:self.window.save_now()
                elif msg.message==0x16 and msg.wParam:self.window.session_ending()
            except Exception:LOGGER.exception('Güç olayı işlenemedi')
        return False,0

def tray_icon(fallback):
    # macOS menu bar wants a one-colour template image that the system tints for light/dark bars.
    if sys.platform!='darwin':return fallback
    icon=QIcon();icon.addFile(str(asset_path('tray-mac.png')));icon.addFile(str(asset_path('tray-mac@2x.png')));icon.setIsMask(True)
    return icon

class MainWindow(QMainWindow,PlannerMixin,SyncMixin,UpdateMixin):
    def __init__(self,repo,tray_start=False,sync=None,auto_update=None):
        super().__init__(); self.repo=repo; self.workday=WorkdayService(repo); self.stats=StatsService(repo)
        self.timer=TimerEngine(repo); self.backups=BackupService(repo); self.pool=QThreadPool.globalInstance()
        self._tasks=[]; self._report_tasks=[]; self._report_generation=0; self._history_tasks=[]; self._history_generation=0; self._quitting=False; self._tick_count=0; self._notified=set(); self._end_notified=None;self._timer_fault=None
        self._card_live={};self._maintenance_day=None;self._maintenance_due=True;self._maintenance_retry=0.0;self._tray_tip='Challenge 30'
        self.sync=None;self._remote_timer=None;self._takeover=None;self._update=None;self._update_job=None;self._update_target=None;self._goal_cards={};self._climb=None;self.mini=None;self._hidden_to_tray=False;self._mini_enabled=True
        self.setWindowTitle('Challenge 30'); self.setWindowIcon(QIcon(str(asset_path('icon-mac.png' if sys.platform=='darwin' else 'icon.svg'))))
        self.resize(1500,960); self.setMinimumSize(960,600)
        self._signatures={};self._celebrated=set();self._celebration_ready=False
        self._accounts=None;self._credits={};self._account_window='month';self._week_notice=None
        self._focus_since=None;self._break_pending=False;self._break_until=None
        self._cutoff=None;self._chosen_goal=None;self._settings_loading=True;self._dated_eyebrows=[]
        base=Landscape(); self.setCentralWidget(base); self.confetti=Confetti(base); self.toast=Toast(base); shell=QVBoxLayout(base); shell.setContentsMargins(0,0,0,0); shell.setSpacing(0)
        topbar=QFrame(); topbar.setObjectName('topbar'); topbar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
        nav=QHBoxLayout(topbar); nav.setContentsMargins(26,0,26,0); nav.setSpacing(0)
        logo=label();logo.setPixmap(QIcon(str(asset_path('icon.svg'))).pixmap(34,34));nav.addWidget(logo);nav.addSpacing(12)
        brand=label('Challenge 30');brand.setStyleSheet('font-size:21px;font-weight:800;');nav.addWidget(brand);nav.addStretch(2)
        self.stack=QStackedWidget(); self.nav_group=QButtonGroup(self)
        self._fit_timer=QTimer(self);self._fit_timer.setSingleShot(True);self._fit_timer.setInterval(0);self._fit_timer.timeout.connect(self._fit_now)
        # Sayfa numaraları sabittir (sonradan eklenenler: Hesap 5, Görevler 6); menüdeki sıra ayrıca verilir.
        # İstatistikler (2) menüde yok, bilgisi Hesap'ta; Geçmiş (3) Ayarlar'ın ve Hesap'ın içinden açılır.
        for position,(title,index) in enumerate([('Genel Bakış',0),('Hedefler',1),('Görevler',6),('Hesap',5),('Ayarlar',4)]):
            b=button(title); b.setObjectName('tab'); b.setCheckable(True); b.setCursor(Qt.CursorShape.PointingHandCursor); b.clicked.connect(lambda checked=False,i=index:self.show_page(i))
            self.nav_group.addButton(b,index)
            if position:nav.addSpacing(36)
            nav.addWidget(b)
        self.nav_group.button(0).setChecked(True); nav.addStretch(2)
        self.side_day=label('','muted'); self.side_day.hide(); nav.addWidget(self.side_day)
        # Yeni sürüm çıkınca görünür; tıklayınca Ayarlar'daki Güncelleme paneline gider.
        self.update_chip=button('Güncelleme var',lambda checked=False:self.show_page(4));self.update_chip.setObjectName('primary');self.update_chip.setVisible(False);nav.addWidget(self.update_chip);nav.addSpacing(16)
        nav.addWidget(line(True,30));nav.addSpacing(22)
        self.streak_icon=icon_label('flame','#F59E3D',22);nav.addWidget(self.streak_icon);nav.addSpacing(8)
        self.streak_label=label('','streak'); nav.addWidget(self.streak_label);nav.addSpacing(20)
        self._notices=[];self._notices_seen=''
        self.bell=icon_button('bell','Bildirimler',self.show_notices,38,'#E3E9F1','bell',19);nav.addWidget(self.bell)
        self.bell_dot=label('',None);self.bell_dot.setParent(self.bell);self.bell_dot.setFixedSize(9,9);self.bell_dot.move(24,6)
        self.bell_dot.setStyleSheet('background:#FF9FB0;border-radius:4px;');self.bell_dot.hide()
        topbar.setFixedHeight(68); shell.addWidget(topbar)
        shell.addWidget(self.stack,1)
        self.build_dashboard(); self.build_challenges(); self.build_stats(); self.build_history(); self.build_settings(); self.build_accounts(); self.build_tasks()
        self.load_notices()
        self.build_tray(); self.power_filter=PowerFilter(self)
        from PySide6.QtWidgets import QApplication
        QApplication.instance().installNativeEventFilter(self.power_filter)
        # Windows oturumu kapanırken X'in tepsiye küçültme davranışı kapanışı engellememeli.
        try:QApplication.instance().commitDataRequest.connect(self.session_ending)
        except (AttributeError,RuntimeError,TypeError):LOGGER.info('Oturum kapanış bildirimi kullanılamıyor')
        recovery=self.timer.recover(); self.refresh(); self._celebration_ready=True
        self.pulse=QTimer(self); self.pulse.setInterval(1000); self.pulse.timeout.connect(self.tick); self.pulse.start()
        self.background_backup()
        self.init_sync(sync)
        self.init_updates(auto_update)
        QTimer.singleShot(3000,self.check_task_reminders)
        if recovery and recovery.get('was_running'):
            ended='Zamanlayıcı duraklatıldı.' if self.timer.state=='paused' else 'Oturum önceki güne ait olduğu için kapatıldı; bugün sayaç sıfırdan başlar.'
            QTimer.singleShot(500,lambda:info(self,'Oturum Kurtarıldı',f"Kesilen oturumun güvenli biçimde kaydedilmiş {duration(recovery.get('elapsed',0))} süresi korundu. {ended} Geçmişten düzeltme yapabilirsiniz."))
        elif recovery and recovery.get('reason')=='invalid_state':
            QTimer.singleShot(500,lambda:info(self,'Zamanlayıcı Kaydı Okunamadı',recovery.get('error','Zamanlayıcı durumu okunamadı. Kaydedilen çalışma oturumların korunuyor.')))
        if tray_start and QSystemTrayIcon.isSystemTrayAvailable():self.hide();self._hidden_to_tray=True;self.update_mini()

    def notice_file(self):
        try:
            path=Path(self.repo.path)
            return path.parent/'bildirimler.json' if path.name and str(path)!=':memory:' else None
        except Exception:return None
    def load_notices(self):
        """Zil düğmesinin listesi: bu cihazda gösterilen son bildirimler (senkrona girmez)."""
        path=self.notice_file()
        try:data=json.loads(path.read_text(encoding='utf-8')) if path and path.exists() else {}
        except Exception:data={}
        self._notices=[n for n in data.get('items',[]) if isinstance(n,dict) and 'title' in n][:40]
        self._notices_seen=str(data.get('seen_at') or (self._notices[0]['at'] if self._notices else ''))
        self.paint_bell()
    def remember_notice(self,title,message):
        self._notices.insert(0,{'at':datetime.now().isoformat(timespec='seconds'),'title':str(title),'message':str(message)})
        del self._notices[40:]
        self.save_notices();self.paint_bell()
    def save_notices(self):
        path=self.notice_file()
        if path is None:return
        try:path.write_text(json.dumps({'items':self._notices,'seen_at':self._notices_seen},ensure_ascii=False),encoding='utf-8')
        except Exception:LOGGER.warning('Bildirim listesi kaydedilemedi',exc_info=True)
    def unread_notices(self):
        return sum(1 for n in self._notices if str(n.get('at',''))>str(self._notices_seen or ''))
    def paint_bell(self):
        if not hasattr(self,'bell_dot'):return
        unread=self.unread_notices()
        self.bell_dot.setVisible(unread>0);self.bell.setToolTip(f'Bildirimler · {unread} yeni' if unread else 'Bildirimler')
    def show_notices(self):
        """Zil: son bildirimler küçük bir açılır listede."""
        popup=QFrame(self,Qt.WindowType.Popup);popup.setObjectName('panel');popup.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
        popup.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose,True);popup.setFixedWidth(380)
        box=QVBoxLayout(popup);box.setContentsMargins(18,14,18,14);box.setSpacing(8)
        head=QHBoxLayout();head.addWidget(label('Bildirimler','cardhead'));head.addStretch()
        head.addWidget(label(f'{len(self._notices)} kayıt' if self._notices else '','muted'));box.addLayout(head)
        if not self._notices:
            empty=label('Henüz bildirim yok. Hedef tamamlanınca, gün sonu yaklaşınca, mola ve görev hatırlatmalarında burada görünür.','rowhint');empty.setWordWrap(True);box.addWidget(empty)
        fresh=self.unread_notices()
        for index,notice in enumerate(self._notices[:12]):
            if index:box.addWidget(line())
            row=QVBoxLayout();row.setSpacing(2)
            top=QHBoxLayout();title=label(notice['title'],'rowtitle');title.setWordWrap(True);top.addWidget(title,1)
            try:when=datetime.fromisoformat(notice.get('at',''))
            except ValueError:when=None
            stamp=label((when.strftime('%H:%M') if when and when.date()==date.today() else (when.strftime('%d.%m %H:%M') if when else '')),'rowhint')
            if index<fresh:stamp.setStyleSheet('color:#5FE0C2;font-weight:800;')
            top.addWidget(stamp,0,Qt.AlignmentFlag.AlignTop);row.addLayout(top)
            if notice.get('message'):text=label(notice['message'],'rowhint');text.setWordWrap(True);row.addWidget(text)
            box.addLayout(row)
        if len(self._notices)>12:box.addWidget(label(f'… ve {len(self._notices)-12} eski bildirim','muted'))
        popup.adjustSize()
        anchor=self.bell.mapToGlobal(self.bell.rect().bottomRight())
        popup.move(anchor.x()-popup.width(),anchor.y()+8);popup.show()
        self._notices_seen=datetime.now().isoformat(timespec='seconds');self.save_notices();self.paint_bell()
    def page(self):
        scroll=SmoothScrollArea(); scroll.setWidgetResizable(True); content=QWidget(); content.setObjectName('page'); content.setStyleSheet('QWidget#page {background:transparent;}')
        scroll.setWidget(content); layout=QVBoxLayout(content); layout.setContentsMargins(24,20,24,20); layout.setSpacing(14);layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.stack.addWidget(scroll); return content,layout
    def fit_pages(self):
        """Kaydırılan her sayfanın içeriğine gereken yüksekliği tanır.

        İçerik değiştiğinde Qt sayfayı eski yüksekliğinde tutup kutuları sıkıştırabiliyor (alt satırın
        kesilmesi, panellerin üst üste binmesi). Gereken yükseklik burada açıkça verilir.
        """
        self._fit_now();self._fit_timer.start()          # yeni eklenen kutular çizildikten sonra bir kez daha
    def _fit_now(self):
        width=max(1,self.stack.width()-10)
        self.arrange_rows(width)
        for index in range(self.stack.count()):
            scroll=self.stack.widget(index)
            if not isinstance(scroll,QScrollArea):continue
            content=scroll.widget();layout=content.layout() if content is not None else None
            if layout is None:continue
            need=layout.totalHeightForWidth(width) if layout.hasHeightForWidth() else layout.totalSizeHint().height()
            if content.minimumHeight()!=need:content.setMinimumHeight(need)
    def arrange_rows(self,width):
        """Yan yana duran kutular dar pencerede alt alta dizilir (sayfa yana taşmaz)."""
        from PySide6.QtWidgets import QBoxLayout
        for row,limit in getattr(self,'_responsive_rows',[]):
            wanted=QBoxLayout.Direction.LeftToRight if width>=limit else QBoxLayout.Direction.TopToBottom
            if row.direction()!=wanted:row.setDirection(wanted)
        if hasattr(self,'_tile_cells'):self.place_tiles(width>=1330)
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'stack'):self.arrange_rows(max(1,self.stack.width()-10))
    def heading(self,layout,title,subtitle,scene='ayarlar',dated=False):
        """Sayfanın fotoğraflı başlığı: üstte (isteğe bağlı) tarih, büyük başlık, altında kısa açıklama."""
        banner=HeroBanner(radius=18,scene=scene);banner.setFixedHeight(196)
        box=QVBoxLayout(banner);box.setContentsMargins(34,22,34,24);box.setSpacing(4);box.addStretch()
        eyebrow=label('','eyebrowlight');eyebrow.setVisible(bool(dated));box.addWidget(eyebrow)
        if dated:self._dated_eyebrows.append(eyebrow)
        heading=label(title,'pagetitle');box.addWidget(heading)
        sub=label(subtitle,'pagesub');sub.setWordWrap(True);sub.setMaximumWidth(760);box.addWidget(sub);box.addStretch()
        layout.addWidget(banner)
        banner.eyebrow,banner.title_label,banner.sub_label=eyebrow,heading,sub
        return banner
    def paint_dated_eyebrows(self,today):
        upper=lambda value:value.replace('i','İ').upper()
        text=f"{today.day} {upper(MONTHS[today.month-1])} {today.year}   •   {upper(WEEKDAYS[today.weekday()])}"
        for item in self._dated_eyebrows:
            if item.property('fixed'):continue
            item.setText(text)
    def build_dashboard(self):
        _,outer=self.page();outer.setSpacing(18);outer.setContentsMargins(24,18,24,24)
        # Fotoğraflı başlık: gün, tarih, dağdaki yer; yazılar solda, patika sağda zirveye çıkar.
        self.hero=HeroBanner(trail=True,radius=20)
        head=QVBoxLayout(self.hero);head.setContentsMargins(36,26,36,24);head.setSpacing(6)
        self.today_label=label('','eyebrowlight');head.addWidget(self.today_label)
        self.hero_title=label('','herotitle');self.hero_title.setWordWrap(True);self.hero_title.setMaximumWidth(700);head.addWidget(self.hero_title)
        self.hero_sub=label('','herosub');self.hero_sub.setWordWrap(True);self.hero_sub.setMaximumWidth(600);head.addWidget(self.hero_sub)
        self.eligible_label=label('','heronote');head.addWidget(self.eligible_label)
        self.forecast_label=label('','heronote');self.forecast_label.setWordWrap(True);self.forecast_label.setMaximumWidth(600);head.addWidget(self.forecast_label)
        self.hero_action=button('Bugünden yeni 30 gün başlat',self.restart_climb);self.hero_action.setObjectName('herobutton');self.hero_action.hide()
        action_row=QHBoxLayout();action_row.setContentsMargins(0,6,0,0);action_row.addWidget(self.hero_action);action_row.addStretch();head.addLayout(action_row);head.addStretch()
        def guard():
            rect=None
            for item in (self.today_label,self.hero_title,self.hero_sub,self.eligible_label,self.forecast_label,self.hero_action):
                if item.isVisible() and item.text():
                    box=QRectF(item.geometry());width=item.fontMetrics().boundingRect(0,0,int(box.width()),2000,int(Qt.TextFlag.TextWordWrap),item.text()).width()
                    box.setWidth(min(box.width(),width+4));rect=box if rect is None else rect.united(box)
            return rect
        self.hero.text_guard=guard
        outer.addWidget(self.hero)
        # Zamanlayıcı çubuğu: hedef, saat, durum ve düğmeler tek satırda; not ve günü kapatma ince ikinci satırda.
        strip,t=panel();t.setContentsMargins(22,14,18,12);t.setSpacing(10)
        row=QHBoxLayout();row.setSpacing(12)
        self.timer_icon=label();self.timer_icon.setFixedSize(30,30);row.addWidget(self.timer_icon,0,Qt.AlignmentFlag.AlignVCenter)
        self.timer_combo=QComboBox();self.timer_combo.setObjectName('goalpick');self.timer_combo.setMinimumWidth(120);self.timer_combo.currentIndexChanged.connect(self.switch_timer);self.timer_combo.activated.connect(self.goal_chosen)
        self.timer_combo.setToolTip('Zamanlayıcının çalışacağı hedef. Boştayken sıradaki bitmemiş hedef kendiliğinden seçilir.');row.addWidget(self.timer_combo,0,Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(line(True,40),0,Qt.AlignmentFlag.AlignVCenter);row.addSpacing(10)
        self.timer_clock=label('00:00:00','bigclock');row.addWidget(self.timer_clock,0,Qt.AlignmentFlag.AlignVCenter)
        self.timer_state_icon=label();self.timer_state_icon.setFixedSize(26,26);row.addWidget(self.timer_state_icon,0,Qt.AlignmentFlag.AlignVCenter)
        state=QVBoxLayout();state.setSpacing(1);state.addStretch()
        self.timer_status=label('Başlamaya hazır','setname');self.timer_status.setMinimumWidth(110);state.addWidget(self.timer_status)
        self.remaining=label('','rowhint');state.addWidget(self.remaining);state.addStretch();row.addLayout(state,5)
        add=with_icon(button('Süre ekle',self.manual_current),'plus','#EEF2F6',18);add.setObjectName('ghost');add.setStyleSheet('QPushButton#ghost {color:#EEF2F6;font-size:15px;padding:8px 8px;}')
        add.setToolTip('Zamanlayıcı olmadan yaptığın çalışmayı seçili hedefe elle ekler.');row.addWidget(add,0,Qt.AlignmentFlag.AlignVCenter)
        self.start_button=button('Odaklanmaya Başla',self.start_pause,True);self.start_button.setMinimumHeight(46);self.start_button.setMinimumWidth(150)
        self.start_button.setStyleSheet('QPushButton#primary {font-size:15px;border-radius:12px;padding:8px 16px;}');row.addWidget(self.start_button,0,Qt.AlignmentFlag.AlignVCenter)
        self.stop_button=icon_button('stop','Durdur · oturumu bitirir ve kaydeder',self.stop_timer,46,'#C3CCD8','',16)
        self.stop_button.setStyleSheet('QPushButton {border-radius:12px;padding:0;} QPushButton:disabled {background:transparent;border-color:#1A2330;}')
        row.addWidget(self.stop_button,0,Qt.AlignmentFlag.AlignVCenter)
        self.expand_button=icon_button('expand','Mini zamanlayıcıya geç (pencere küçülür, sayaç köşede kalır)',self.compact_mode,44,'#E3E9F1','iconbtn',24);row.addWidget(self.expand_button,0,Qt.AlignmentFlag.AlignVCenter)
        for item in (self.timer_status,self.remaining):item.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        t.addLayout(row);t.addWidget(line())
        bottom=QHBoxLayout();bottom.setSpacing(12)
        self.today_hint=label('','rowhint');self.today_hint.setWordWrap(True);self.today_hint.setMinimumWidth(240);self.today_hint.setMaximumWidth(460);bottom.addWidget(self.today_hint,0,Qt.AlignmentFlag.AlignVCenter)
        self.timer_note=QLineEdit();self.timer_note.setPlaceholderText('Oturum notu (isteğe bağlı)');bottom.addWidget(self.timer_note,1)
        self.finish_button=button('Günü erken kapat',self.finish_day)
        self.finish_button.setToolTip('Gün kendiliğinden gün bitiş saatinde kapanır; buna basman gerekmez.\nErken kapatırsan bundan sonraki çalışman yarına yazılır.')
        bottom.addWidget(self.finish_button)
        self.day_end_label=label('','rowhint');bottom.addWidget(self.day_end_label)
        t.addLayout(bottom);outer.addWidget(strip)
        # Bugünün hedefleri: başlık satırı, kartlar.
        line_row=QHBoxLayout();line_row.setSpacing(12);line_row.addWidget(label('Bugünün hedefleri','sectiontitle'));line_row.addSpacing(14)
        line_row.addWidget(icon_label('clock','#C3CCD8',20),0,Qt.AlignmentFlag.AlignVCenter)
        self.today_worked=label('','tilelabel');line_row.addWidget(self.today_worked,0,Qt.AlignmentFlag.AlignVCenter)
        self.today_dot=label('•','tilelabel');line_row.addWidget(self.today_dot,0,Qt.AlignmentFlag.AlignVCenter)
        self.today_summary=label('','tilelabel');line_row.addWidget(self.today_summary,0,Qt.AlignmentFlag.AlignVCenter);line_row.addSpacing(10)
        self.motto=label('','motto');self.motto.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);line_row.addWidget(self.motto,1,Qt.AlignmentFlag.AlignVCenter)
        add_goal=with_icon(button('Hedef ekle',self.add_challenge),'plus','#5FE0C2',16);add_goal.setObjectName('textlink');line_row.addWidget(add_goal);line_row.addSpacing(16)
        all_goals=button('Tüm hedefler',lambda checked=False:self.show_page(1));all_goals.setObjectName('textlink');all_goals.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        with_icon(all_goals,'arrow-up-right','#5FE0C2',16);line_row.addWidget(all_goals);outer.addLayout(line_row)
        self.goal_grid=QGridLayout();self.goal_grid.setSpacing(18);outer.addLayout(self.goal_grid)
        # Haftalık hedefler ve bugünün görevleri yan yana.
        self.bottom_row=QHBoxLayout();self.bottom_row.setSpacing(18);self._responsive_rows=[(self.bottom_row,1250)]
        self.habit_frame,self.habit_layout_dash=panel();self.habit_frame.setObjectName('card');self.habit_layout_dash.setContentsMargins(22,18,22,18);self.habit_layout_dash.setSpacing(14)
        self.bottom_row.addWidget(self.habit_frame,1)
        self.build_upcoming(self.bottom_row)
        outer.addLayout(self.bottom_row)
        # Son 7 gün ve tırmanış kuralları.
        week,w=panel();w.setContentsMargins(22,18,22,18);w.setSpacing(14)
        whead=QHBoxLayout();whead.setSpacing(12);whead.addWidget(label('Son 7 gün','cardhead'));self.week_caption=label('','muted');whead.addWidget(self.week_caption);whead.addStretch();w.addLayout(whead)
        wrow=QHBoxLayout();wrow.setSpacing(24)
        self.week_layout=QHBoxLayout();self.week_layout.setSpacing(6);wrow.addLayout(self.week_layout,3)
        rules=QFrame();rules.setObjectName('tile');rules.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
        rl=QVBoxLayout(rules);rl.setContentsMargins(16,12,16,12);rl.setSpacing(8);rl.addWidget(label('NASIL TIRMANILIR','eyebrow'))
        for kind,text in (('up','Bütün hedefler bitti: 1 adım yukarı'),('partial','Bazıları bitti: her biten hedef adımın bir payı (4 hedefte ¼ adım)'),('stay','Çalıştın ama hiçbiri bitmedi: yerinde kalırsın'),('down','Hiç çalışılmadı: 1 adım geri (başlangıçtan aşağı inilmez)'),('rest','Dinlenme günü: adım yok, yerinde kalırsın')):
            r=QHBoxLayout();r.setSpacing(10);r.addWidget(StepChip(kind,26));rule=label(text);rule.setWordWrap(True);r.addWidget(rule,1);rl.addLayout(r)
        hint=label('Fazla çalıştığın süre aynı hedefin en eski eksik gününü doldurur; dolan gün de sayılır. Boşluk yoksa birikim olarak kalır. Zirve, 30 gün içindeki çalışma günlerin kadardır; planı değiştirirsen yeniden hesaplanır.','muted');hint.setWordWrap(True);rl.addWidget(hint)
        wrow.addWidget(rules,2);w.addLayout(wrow);outer.addWidget(week)
        badges,bl=panel();bl.setContentsMargins(22,18,22,18);bl.setSpacing(12);bhead=QHBoxLayout();bhead.setSpacing(12);bhead.addWidget(label('Rozetler','cardhead'));self.badge_caption=label('','muted');bhead.addWidget(self.badge_caption);bhead.addStretch();bl.addLayout(bhead)
        self.badge_layout=QHBoxLayout();self.badge_layout.setSpacing(6);bl.addLayout(self.badge_layout);outer.addWidget(badges)
        row=QHBoxLayout();row.setSpacing(18); self.metrics=[]
        for title,name,tint in (('Günlük Tamamlama','target-arrow','#5FE0C2'),('Gerçek Çalışma','stopwatch','#78A9FF'),('Hedef Üstü Süre','hourglass','#F2C063'),('En Uzun Seri','flame','#F59E3D')):
            fr,l=panel();l.setContentsMargins(20,16,20,16);inner=QHBoxLayout();inner.setSpacing(14);inner.addWidget(icon_label(name,tint,30),0,Qt.AlignmentFlag.AlignVCenter)
            texts=QVBoxLayout();texts.setSpacing(2);texts.addWidget(label(title,'tilelabel'));value=label('—','tilevalue');texts.addWidget(value);inner.addLayout(texts,1)
            l.addLayout(inner);row.addWidget(fr,1);self.metrics.append(value)
        self.metrics[0].setStyleSheet('color:#5FE0C2;');self.metrics[2].setStyleSheet('color:#F2C063;')
        outer.addLayout(row)
        recent,l=panel();l.setContentsMargins(22,18,22,18); h=QHBoxLayout(); h.addWidget(label('Son çalışmalar','cardhead')); h.addStretch()
        more=button('Tümünü gör',lambda:self.show_page(3));more.setObjectName('textlink');more.setLayoutDirection(Qt.LayoutDirection.RightToLeft);with_icon(more,'arrow-right','#5FE0C2',16);h.addWidget(more); l.addLayout(h)
        self.recent=QTableWidget(0,4);self.recent.setHorizontalHeaderLabels(['Hedef','Başlangıç','Gerçek Süre','Not']);self.setup_table(self.recent);self.recent.setFixedHeight(136);l.addWidget(self.recent);outer.addWidget(recent)
    def compact_mode(self):
        """Tam ekran düğmesi: pencere küçülür, sayaç köşedeki mini zamanlayıcıda sürer."""
        if self.timer.state not in ('running','paused') or not self.timer.challenge_id:
            self.toast.announce('Zamanlayıcıyı başlatınca mini zamanlayıcıya geçebilirsin.');return
        if not self._mini_enabled:
            self.toast.announce('Mini zamanlayıcı Ayarlar’da kapalı.');return
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.hide();self._hidden_to_tray=True;self.update_mini()
        else:self.showMinimized()
    def refresh_goals(self):
        """Bugünün hedef kartları: halka, ilerleme ve tek düğme."""
        today=self.workday.logical_day(datetime.now()); challenges=self.repo.list_challenges()
        goals={c['id']:self.repo.day_goal(c['id'],today) for c in challenges}
        habits=self.repo.list_habits()
        signature=repr([(c['id'],c['name'],c['color'],c['unit'],c['target'],goals[c['id']] and (goals[c['id']]['unit'],goals[c['id']]['target'],goals[c['id']]['rest'])) for c in challenges])+repr([(h['id'],h['name'],h['color'],h['per_week']) for h in habits])
        if signature==self._signatures.get('goals') and self.goal_grid.count():
            # Aynı hedefler: kartlar yeniden kurulmaz (titreme olmaz), yalnız değerleri güncellenir.
            for c in challenges:self.paint_goal(c['id'],self.repo.progress(c['id'],today))
            self.paint_balances();self.paint_habit_cards();self.update_today();return
        self._signatures['goals']=signature
        self.clear_layout(self.goal_grid); self._goal_cards={}; self._habit_cards={}
        if not challenges and not habits:
            self.goal_grid.addWidget(label('Henüz bir hedef yok. + Hedef Ekle ile ilk hedefini oluştur.','muted'),0,0);self.update_today();return
        columns=max(2,min(4,len(challenges)))
        for i,c in enumerate(challenges):
            goal=self.repo.day_goal(c['id'],today); unit=goal['unit'] if goal else c['unit']; target=goal['target'] if goal else c['target']
            card=GlowCard(c['color']);card.setObjectName('glass');card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True);card.glow_y=108
            v=QVBoxLayout(card);v.setContentsMargins(20,16,16,18);v.setSpacing(6)
            top=QHBoxLayout();top.setSpacing(0)
            mark=icon_label(goal_icon(c),c['color'],30);mark.setToolTip(c['name']);top.addWidget(mark,0,Qt.AlignmentFlag.AlignTop)
            top.addStretch()
            more=icon_button('more','Diğer işlemler',None,34,'#C3CCD8');more.clicked.connect(lambda checked=False,c=c,b=more:self.goal_menu(c,b));top.addWidget(more,0,Qt.AlignmentFlag.AlignTop)
            v.addLayout(top);v.addSpacing(-30)
            ring=Ring(156);v.addWidget(ring,0,Qt.AlignmentFlag.AlignHCenter);v.addSpacing(6)
            name=label(c['name'],'goaltitle');name.setAlignment(Qt.AlignmentFlag.AlignHCenter);name.setWordWrap(True);name.setToolTip(c['name']);v.addWidget(name)
            amount_label=label('','goalamount');amount_label.setAlignment(Qt.AlignmentFlag.AlignHCenter);amount_label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);v.addWidget(amount_label)
            left=label('','goalleft');left.setAlignment(Qt.AlignmentFlag.AlignHCenter);left.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);v.addWidget(left)
            # Durum: renkli, belirgin bir etiket (geride / birikim / yolunda) ve altında bugünkü öneri (telafi).
            state=label('','pill');state.setAlignment(Qt.AlignmentFlag.AlignCenter);state.setFixedHeight(28);v.addSpacing(4);v.addWidget(state,0,Qt.AlignmentFlag.AlignHCenter)
            # Öneri kartı genişletmez: dar kartta alt satıra kırılır, düğmeler yine aynı hizada kalır.
            advice=label(' ','rowhint');advice.setAlignment(Qt.AlignmentFlag.AlignHCenter|Qt.AlignmentFlag.AlignTop);advice.setWordWrap(True);advice.setMinimumHeight(18)
            advice.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);v.addWidget(advice);v.addStretch()
            action=button('Başlat',lambda checked=False,c=c:self.goal_action(c));action.setMinimumHeight(38);action.setCursor(Qt.CursorShape.PointingHandCursor);v.addWidget(action)
            self._goal_cards[c['id']]={'name':c['name'],'card':card,'ring':ring,'amount':amount_label,'left':left,'state':state,'advice':advice,'button':action,'unit':unit,'target':target,'color':c['color'],'rest':bool(goal and goal['rest']),'icon':goal_icon(c)}
            self.goal_grid.addWidget(card,i//columns,i%columns)
            self.paint_goal(c['id'],self.repo.progress(c['id'],today))
        # Haftada X gün hedefleri kartların altındaki "Haftalık hedef" kutusunda.
        self.build_habit_cards(0,columns)
        for column in range(columns):self.goal_grid.setColumnStretch(column,1)
        self.paint_balances();self.update_today()
    def goal_menu(self,c,anchor):
        """Kartın … menüsü: kartın düğmesiyle aynı işler ve hedefin diğer işlemleri."""
        today=self.workday.logical_day(datetime.now());menu=QMenu(self)
        card=self._goal_cards.get(c['id'])
        if card:menu.addAction(card['button'].text(),lambda c=c:self.goal_action(c))
        menu.addAction('Bugünün kaydı · süre ekle',lambda c=c,d=today:self.open_day(c,d))
        menu.addSeparator()
        menu.addAction('Düzenle',lambda c=c:self.edit_challenge(c))
        menu.addAction('Hedefler sayfasında göster',lambda:self.show_page(1))
        self.show_menu(menu,anchor)
    def update_today(self):
        """Bugün özeti: kalan toplam süre, gün bitimine kalan zaman ve sıradaki hedef."""
        cards=[(ident,g) for ident,g in self._goal_cards.items() if not g['rest']]
        pending=[(ident,g) for ident,g in cards if not g.get('done')]
        remaining=sum(max(0.0,g['target']-g.get('actual',0.0)) for _,g in pending if g['unit']=='seconds')
        others=sum(1 for _,g in pending if g['unit']!='seconds')
        left=None
        if self._cutoff is not None and hasattr(self,'_last_workday'):
            left=max(0.0,(datetime.combine(self._last_workday+timedelta(days=1),self._cutoff)-datetime.now()).total_seconds())
        until=f'Gün bitimine {hours_text(left)} var' if left is not None else ''
        if not self._goal_cards:summary,hint='Henüz hedef yok.','+ Hedef Ekle ile ilk hedefini oluştur.'
        elif not cards:summary,hint='Bugün dinlenme günü.','İstersen yine çalışabilirsin; süre birikime yazılır.'
        elif not pending:summary,hint='Bugünün hedefleri tamam.',(until+' · ' if until else '')+'Fazladan çalışırsan birikime yazılır.'
        else:
            parts=[f'Kalan {hours_text(remaining)}'] if remaining>0 else []
            if others:parts.append(f'{others} hedef işaretlenecek' if not parts else f'{others} hedef daha')
            summary=' · '.join(parts);tight=left is not None and remaining>left
            hint=until+(' · bugünün hepsi artık yetişmiyor, en önemlisinden başla' if tight else '')
        self.today_summary.setText(summary);self.today_hint.setText(hint)
        if hasattr(self,'today_worked'):
            worked=sum(g.get('actual',0.0) for g in self._goal_cards.values() if g['unit']=='seconds')
            self.today_worked.setText(f'{hours_text(worked)} çalıştın' if self._goal_cards else '')
            self.today_worked.setVisible(bool(self._goal_cards));self.today_dot.setVisible(bool(self._goal_cards) and bool(summary))
    def goal_chosen(self,*_):
        """Hedef açılır listeden elle seçildi: boştayken bu seçim korunur."""
        self._chosen_goal=self.timer_combo.currentData()
    def pick_next(self):
        """Zamanlayıcı boştayken seçili hedef bittiyse sıradaki bitmemiş süre hedefini seçer; elle yapılan seçime dokunmaz."""
        if self.timer.state!='idle' or self._timer_fault:return
        current=self.timer_combo.currentData();card=self._goal_cards.get(current)
        if current is not None and current==self._chosen_goal:return
        if card and not card.get('done') and not card['rest']:return
        for ident,g in self._goal_cards.items():
            if g['unit']!='seconds' or g['rest'] or g.get('done'):continue
            index=self.timer_combo.findData(ident)
            if index>=0:
                self.timer_combo.blockSignals(True);self.timer_combo.setCurrentIndex(index);self.timer_combo.blockSignals(False)
                return
    @staticmethod
    def balance_text(goal):
        """Kart durumu: (etiket, öneri, renk). Açık varsa bugün için önerilen telafi de verilir."""
        balance,unit=goal['balance'],goal['unit']
        if unit=='check':return '','',ON_TRACK
        target=goal['windows']['period']['today_target'] or 0
        if balance<-1e-9:
            advice=f"Her gün +{extra_text(goal['suggestion'],unit)} ile dönem sonunda kapanır" if goal.get('suggestion') else 'Fazla çalıştıkça kapanır'
            return f'{quantity(-balance,unit)} geride',advice,(FAR_BEHIND if target and -balance>2*target else BEHIND)
        if balance>1e-9:return f'{quantity(balance,unit)} birikim','Eksik kalan bir günü kapatır',AHEAD
        return ('Yolunda' if goal['windows']['period']['elapsed_days'] else ''),'',ON_TRACK
    def paint_balances(self):
        """Her hedef kartındaki durum etiketi (30 günlük dönemin açığı ya da birikimi) ve öneri satırı."""
        goals={g['challenge_id']:g for g in (self._accounts or {}).get('goals',[])}
        tints=TINTS
        for ident,card in self._goal_cards.items():
            text,advice,color=self.balance_text(goals[ident]) if ident in goals else ('','',ON_TRACK)
            card['state'].setText(text)       # boşken de yer tutar: kartların hizası bozulmaz
            card['state'].setStyleSheet(f"QLabel {{background:{tints[color] if text else 'transparent'};color:{'#C3CCD8' if color==ON_TRACK else color};border-radius:14px;padding:0 14px;font-size:13px;font-weight:800;}}")
            card['state'].setToolTip('Bu 30 günlük dönemde biten günlerin toplamına göre. Fazla çalışma eski eksik günleri doldurur.' if text else '')
            card['advice'].setText(advice or ' ')
    def paint_goal(self,ident,actual):
        g=self._goal_cards.get(ident)
        if not g:return
        unit,target,color=g['unit'],g['target'],g['color'];share=completion_percent(actual,target);done=is_complete(share)
        running=self.timer.state=='running' and self.timer.challenge_id==ident
        paused=self.timer.state=='paused' and self.timer.challenge_id==ident
        g['amount'].setText(amount(actual,'check') if unit=='check' else shown_amount(actual,unit)+' / '+amount(target,unit))
        if running:g['ring'].set_state(share/100,duration(int(self.timer.elapsed)),'ÇALIŞIYOR',False,color)
        elif paused:g['ring'].set_state(share/100,duration(int(self.timer.elapsed)),'DURAKLADI',False,color)
        elif done:g['ring'].set_state(1,'%100','',True,color)
        else:g['ring'].set_state(share/100,whole_percent(share),'DİNLENME' if g['rest'] else '',False,color)
        if 'left' in g:
            if done:left,tone='✓  Tamamlandı','#5FE0C2'
            elif g['rest']:left,tone='Dinlenme günü · çalışmak isteğe bağlı','#AEB9C7'
            elif unit=='check':left,tone='Bugün henüz işaretlenmedi','#AEB9C7'
            else:left,tone=(hours_text(max(0.0,target-actual)) if unit=='seconds' else amount(max(0.0,target-actual),unit))+' kaldı','#AEB9C7'
            g['left'].setText(left)
            if g.get('left_tone')!=tone:g['left_tone']=tone;g['left'].setStyleSheet(f'color:{tone};'+('font-weight:800;font-size:15px;' if done else ''))
        if unit!='seconds':text='Tamamlandı' if done else ('İşaretle' if unit=='check' else 'İlerleme ekle')
        elif running:text='Duraklat'
        elif paused:text='Devam Et'
        else:text='Fazladan çalış' if done else 'Başlat'
        g['button'].setText(text)
        look=('running' if running else 'idle',color)
        if g.get('look')!=look:
            # Stil yalnız durum değişince yeniden uygulanır; her saniye yeniden hesaplanmaz.
            g['look']=look
            tint=QColor(color)
            g['button'].setStyleSheet(f"QPushButton {{background:{color};color:#070B12;font-weight:800;border:none;border-radius:10px;}}" if running else
                f"QPushButton {{background:rgba({tint.red()},{tint.green()},{tint.blue()},18);border:1.5px solid rgba({tint.red()},{tint.green()},{tint.blue()},150);border-radius:10px;font-weight:800;}} QPushButton:hover {{background:rgba({tint.red()},{tint.green()},{tint.blue()},45);}}")
            g['card'].setStyleSheet(f"QFrame#glass {{border:2px solid {color};}}" if running else '')
        g['card'].set_glow(color,.30 if running else (.24 if done else .13))
        g['done']=bool(done);g['actual']=float(actual)
        key=(self._last_workday,ident) if hasattr(self,'_last_workday') else None
        if done and key and key not in self._celebrated:
            self._celebrated.add(key)
            if self._celebration_ready and not g['rest']:self.celebrate(ident)
    def celebrate(self,ident):
        """Bir hedef bugün ilk kez tamamlandığında pencere içinde kısa bir kutlama."""
        if not self.isVisible():return
        challenge=self.repo.get_challenge(ident);cards=[g for g in self._goal_cards.values() if not g['rest']]
        everything=bool(cards) and all(g.get('done') for g in cards)
        if everything:
            self.toast.announce('Bugünün bütün hedefleri tamam · dağda 1 adım yukarı!');self.confetti.burst([g['color'] for g in cards]+['#FFFFFF','#F2C063'],150)
        elif challenge:
            self.toast.announce(f"{challenge['name']} tamamlandı!");self.confetti.burst([challenge['color'],'#FFFFFF'],70)
    def goal_action(self,c):
        """Karttaki tek düğme: süre hedefinde başlat/duraklat, diğerlerinde ilerleme ekle."""
        today=self.workday.logical_day(datetime.now());goal=self.repo.day_goal(c['id'],today)
        if (goal['unit'] if goal else c['unit'])!='seconds':self.open_day(c,today);return
        if self._timer_fault:self.retry_timer_recording();return
        if self.timer.state=='running' and self.timer.challenge_id==c['id']:self.pause_timer();return
        index=self.timer_combo.findData(c['id'])
        if index<0:return
        if self.timer_combo.currentIndex()!=index:self.timer_combo.setCurrentIndex(index)
        if not (self.timer.state=='running' and self.timer.challenge_id==c['id']):self.start_pause()
    def refresh_climb(self):
        """Dağdaki konum, başlık ve son 7 günün adımları."""
        today=self.workday.logical_day(datetime.now());climb=self.stats.climb(as_of=today);self._climb=climb
        position,total=climb['position'],climb['total'];fell=climb['fell_yesterday'] and position<total
        fell_by=climb.get('fell_by') or 1
        self.hero.set_climb(position,total,position+fell_by if fell else None)
        restartable=False
        if climb['start'] is None:title,sub='İlk hedefini ekle.','Hedef ekleyince tırmanış başlar.'
        elif climb['start']>today:title,sub='Tırmanış yakında başlıyor.',f"İlk gün: {climb['start']:%d.%m.%Y}"
        elif climb['summit']:title,sub='Zirvedesin!',f"{total} adımın hepsini çıktın. İstersen yeni bir 30 gün başlat.";restartable=True
        elif climb['finished']:title,sub=f'Dönem bitti: {step_place(position)}da kaldın.','Yeni bir 30 günle tırmanışa baştan başlayabilirsin.';restartable=True
        else:
            last=climb['days'][-1] if climb['days'] else None
            stepped=bool(last) and last['date']==today and last['outcome'] in ('up','rest') and last['delta']>0
            partly=bool(last) and last['date']==today and last['outcome']=='partial' and last['delta']>0
            if fell:title,sub=f'Dün {steps_text(fell_by)} adım geri indin.','Dün hiç çalışmadın. Bugün biten her hedef seni yeniden yukarı taşır; fazladan çalıştığın süre dünün boşluğunu doldurur ve o adımı geri getirir.'
            elif position==0 and not stepped:
                title='Başlangıçtasın.'
                sub='Bugün bitirdiğin her hedef seni yukarı taşır; hepsini bitirirsen tam bir adım atarsın.'
            else:
                title=f'Zirveye {steps_text(total-position)} adım kaldı.'
                if stepped:sub='Bugünün adımını attın. Yarın devam.'
                elif partly:sub=f"Bugün {last['met']} / {last['goals']} hedef bitti: {steps_text(last['delta'])} adım çıktın. Kalanları da bitirirsen tam bir adım olur."
                else:sub='Bugün biten her hedef seni biraz yukarı taşır; hepsi bitince tam bir adım.'
            if climb['out_of_reach']:
                restartable=True
                sub=('Dün hiç çalışmadın. ' if fell else '')+f"Zirve bu dönemde artık yetişmiyor: kalan {climb['days_left']} çalışma gününde en fazla {steps_text(climb['reachable'])}. adıma çıkabilirsin. İstersen bugünden temiz bir 30 gün başlat."
            elif climb.get('makeup_days'):
                # Kalan günler tek başına yetmiyor: eksik günler fazla çalışmayla doldurulabilir.
                missing=climb['makeup_days'];restartable=missing>=10 or (position==0 and missing>=3)   # iyi giden birine yeniden başla denmez
                if not (fell and missing==1):sub+=f' Zirve için {missing} eksik günü de telafi etmen gerekiyor.'+(' İstersen bugünden temiz bir 30 gün de başlatabilirsin.' if restartable else '')
        self.hero_title.setText(title);self.hero_sub.setText(sub);self.hero_action.setVisible(restartable and bool(self.repo.list_challenges()))
        forecast=climb.get('forecast')
        self.forecast_label.setText(f'Bu tempoyla dönem sonunda {forecast}. adımda olursun.' if forecast and forecast>position and not climb['summit'] and not climb['finished'] else '')
        captions={'up':'+1 adım','filled':'+1 telafi','stay':'yerinde','rest':'dinlenme','open':'sürüyor','planned':'plan değişti'}
        days=climb['days'][-7:]
        signature=repr([(entry['date'],entry['outcome'],entry['delta']) for entry in days])+today.isoformat()
        if signature==self._signatures.get('week') and self.week_layout.count():return
        self._signatures['week']=signature
        self.clear_layout(self.week_layout)
        if not days:self.week_layout.addWidget(label('Tırmanış başlayınca son günlerin burada görünür.','muted'))
        for entry in days:
            # Başlangıçtayken boş geçen gün düşüş değildir: ayrı, sakin bir işaretle gösterilir.
            kind='empty' if entry['outcome']=='down' and entry['delta']==0 else entry['outcome']
            column=QVBoxLayout();column.setSpacing(5);column.addWidget(StepChip(kind,40),0,Qt.AlignmentFlag.AlignHCenter)
            current=entry['date']==today;day_label=label('Bugün' if current else SHORT_DAYS[entry['date'].weekday()])
            day_label.setAlignment(Qt.AlignmentFlag.AlignHCenter);day_label.setToolTip(f"{entry['date']:%d.%m.%Y}")
            if current:day_label.setStyleSheet('font-weight:800;')
            caption=label('boş gün' if kind=='empty' else (captions['planned'] if entry.get('planned_later') else (f"+{steps_text(entry['delta'])} adım" if kind=='partial' else captions.get(entry['outcome'],'−1 adım'))),'muted');caption.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            column.addWidget(day_label);column.addWidget(caption);column.addStretch();self.week_layout.addLayout(column,1)
    def restart_climb(self):
        """Etkin bütün hedefler için bugünden yeni bir 30 günlük dönem başlatır."""
        today=self.workday.logical_day(datetime.now())
        if not confirm(self,'Yeni 30 Gün Başlat',f'Bütün etkin hedefler için {today:%d.%m.%Y} tarihinden yeni bir 30 günlük dönem başlasın mı?\nEski kayıtların silinmez; tırmanış başlangıçtan yeniden başlar.'):return
        try:
            if self.timer.state!='idle':self.timer.stop()
            count=self.repo.restart_active_challenges(today);self.refresh()
            if not count:info(self,'Yeni 30 Gün','Hedeflerinin dönemi zaten bugün başlıyor.')
        except Exception as exc:self.refresh();info(self,'Yeni Dönem Başlatılamadı',str(exc))
    def update_mini(self):
        """Pencere tepsideyken köşede küçük zamanlayıcı."""
        wanted=bool(self._hidden_to_tray and self._mini_enabled and not self._timer_fault and self.timer.state in ('running','paused') and self.timer.challenge_id)
        if not wanted:
            if self.mini is not None and self.mini.isVisible():self.mini.hide()
            return
        if self.mini is None:
            mini=self.mini=MiniTimer();mini.toggle_requested.connect(self.mini_toggle);mini.open_requested.connect(self.show_normal)
            self.destroyed.connect(lambda *_:mini.deleteLater())
        c=self.repo.get_challenge(self.timer.challenge_id) or {'name':'Odak','color':'#5FE0C2','target':1}
        day=self.workday.logical_day(datetime.now());goal=self.repo.day_goal(self.timer.challenge_id,day);target=goal['target'] if goal else c['target']
        actual=self.repo.progress(self.timer.challenge_id,day)+(self.timer.unsaved_seconds if self.timer.state=='running' else 0)
        share=completion_percent(actual,target)
        left='Günlük hedef tamam' if is_complete(share) else amount(max(0,target-actual),'seconds')+' kaldı'
        self.mini.show_state(c['name'],c['color'],duration(int(self.timer.elapsed)),left,share/100,self.timer.state=='running')
        if not self.mini.isVisible():self.mini.place();self.mini.show()
    def mini_toggle(self):
        if self.timer.state=='running':self.pause_timer()
        else:self.resume_timer()

    def setup_table(self,table):
        header=table.horizontalHeader();header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);header.setSectionResizeMode(table.columnCount()-1,QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        if table.horizontalHeaderItem(table.columnCount()-1).text()!='Not':header.setSectionResizeMode(table.columnCount()-1,QHeaderView.ResizeMode.ResizeToContents)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter);table.verticalHeader().hide();table.verticalHeader().setDefaultSectionSize(34)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers);table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows);table.setAlternatingRowColors(True);table.setShowGrid(False);table.setWordWrap(False)
        for col in range(table.columnCount()):
            title=table.horizontalHeaderItem(col).text()
            if title in NUMERIC_COLUMNS:
                table.horizontalHeaderItem(col).setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
    def clear_layout(self,layout):
        while layout.count():
            item=layout.takeAt(0)
            if item.widget():item.widget().hide();item.widget().deleteLater()
            elif item.layout():self.clear_layout(item.layout())
    @staticmethod
    def target_text(target,unit):
        """Günlük hedefin kısa yazımı: Günde 4 sa, Günde 15 dk, Günde 20 sayfa."""
        if unit=='check':return 'Günde 1 kez'
        if unit=='seconds':
            hours,minutes=divmod(int(round(float(target)/60)),60)
            return 'Günde '+(f'{hours} sa'+(f' {minutes} dk' if minutes else '') if hours else f'{minutes} dk')
        return 'Günde '+amount(target,unit)
    @staticmethod
    def weekdays_text(weekdays):
        days=sorted(set(weekdays or []))
        if len(days)==7:return 'Her gün'
        if days==[0,1,2,3,4]:return 'Hafta içi'
        if days==[5,6]:return 'Hafta sonu'
        return f'Haftada {len(days)} gün' if days else 'Dinlenme'
    def cards_signature(self,challenges,today,streaks):
        """Hedef kartlarını belirleyen her şey; değişmediyse kartlar yeniden kurulmaz."""
        parts=[today.isoformat()]
        for c in challenges:
            periods=self.repo.periods(c['id']); period=next((p for p in reversed(periods) if self.to_date(p['start_date'])<=today<=self.to_date(p['end_date'])),periods[-1] if periods else None)
            days=[]
            if period:
                start=self.to_date(period['start_date']);end=self.to_date(period['end_date'])
                for i in range((end-start).days+1):
                    day=start+timedelta(days=i);g=self.repo.day_goal(c['id'],day)
                    days.append(((g['period_id'],g['rest'],g['target'],g['unit']) if g else None,self.repo.progress(c['id'],day)))
            parts.append((c['id'],c['name'],c['color'],c['unit'],c['target'],period and (period['id'],period['start_date'],period['end_date'],tuple(period['weekdays'])),days,streaks.get(c['id'])))
        parts.append(sorted((key[0],key[1].isoformat(),round(value,6)) for key,value in self._credits.items()))
        parts.append([(g['challenge_id'],round(g['balance'],6),round(g['windows']['period']['target'],3),round(g['windows']['period']['remaining'],3),round(g.get('suggestion') or 0,3)) for g in (self._accounts or {}).get('goals',[])])
        return repr(parts)
    def refresh_badges(self,streaks=None):
        """Rozetler: kazanılanlar renkli, sıradakiler ilerlemesiyle."""
        today=self.workday.logical_day(datetime.now())
        badges=self.stats.achievements(as_of=today,streaks=streaks,climb=self._climb)
        earned=sum(b['earned'] for b in badges)
        self.badge_caption.setText(f'{earned} / {len(badges)} kazanıldı' if earned else 'İlk tam gününde ilk rozetini alırsın.')
        signature=repr([(b['key'],b['earned'],b['progress']) for b in badges])
        if signature==self._signatures.get('badges') and self.badge_layout.count():return
        self._signatures['badges']=signature;self.clear_layout(self.badge_layout)
        for b in badges:
            column=QVBoxLayout();column.setSpacing(4);mark=Badge(b['kind'],b['earned'],b['fraction']);mark.setToolTip(b['hint']);column.addWidget(mark,0,Qt.AlignmentFlag.AlignHCenter)
            title=label(b['title'],'badgetitle');title.setAlignment(Qt.AlignmentFlag.AlignHCenter);title.setToolTip(b['hint'])
            if not b['earned']:title.setStyleSheet('color:#9AA8B8;')
            note=label(b['progress'],'badgehint');note.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            column.addWidget(title);column.addWidget(note);self.badge_layout.addLayout(column,1)
    def stat_box(self,title,value,color=None):
        box=QVBoxLayout();box.setSpacing(3);box.addWidget(label(title,'statlabel'));shown=label(value,'statvalue');box.addWidget(shown)
        if color:shown.setStyleSheet(f'color:{color};')
        return box
    def refresh_cards(self,streaks=None):
        """Hedefler sayfası: her etkin hedef için 30 günlük şerit, özet ve işlemler."""
        today=self.workday.logical_day(datetime.now())
        streaks=self.stats.streaks(as_of=today) if streaks is None else streaks
        challenges=self.repo.list_challenges()
        accounts={g['challenge_id']:g for g in (self._accounts or {}).get('goals',[])}
        signature=self.cards_signature(challenges,today,streaks)
        if signature==self._signatures.get('cards') and self.challenge_layout.count():return
        self._signatures['cards']=signature
        self.clear_layout(self.challenge_layout); self._card_live={}
        if not challenges:self.challenge_layout.addWidget(label('Henüz bir hedef yok. İlk hedefini ekleyerek başlayabilirsin.','muted'),0,0)
        for index,challenge in enumerate(challenges):
            color=challenge['color'];f,l=panel();l.setContentsMargins(22,18,22,16);l.setSpacing(12)
            periods=self.repo.periods(challenge['id']); period=next((p for p in reversed(periods) if self.to_date(p['start_date'])<=today<=self.to_date(p['end_date'])),periods[-1] if periods else None)
            goal=self.repo.day_goal(challenge['id'],today); actual=self.repo.progress(challenge['id'],today)
            current_unit=goal['unit'] if goal else challenge['unit']
            current_target=goal['target'] if goal else challenge['target']
            tint=QColor(color)
            head=QHBoxLayout();head.setSpacing(12)
            head.addWidget(icon_box(goal_icon(challenge),color,42,22))
            title=label(challenge['name'],'cardhead');title.setWordWrap(True);title.setToolTip(challenge['name']);head.addWidget(title,1)
            target_chip=label(self.target_text(current_target,current_unit),'chip')
            target_chip.setStyleSheet(f'color:{color};background:rgba({tint.red()},{tint.green()},{tint.blue()},34);border-radius:12px;padding:5px 14px;');head.addWidget(target_chip)
            if period:head.addWidget(label(self.weekdays_text(period['weekdays']),'chip'))
            more=icon_button('more','Hedef işlemleri',None,34,'#C3CCD8');more.clicked.connect(lambda checked=False,c=challenge,b=more:self.card_menu(c,b));head.addWidget(more)
            l.addLayout(head)
            today_row=QHBoxLayout();today_row.setSpacing(12)
            today_row.addWidget(label('Bugün','rowhint'))
            amount_label=label(shown_amount(actual,current_unit)+' / '+amount(current_target,current_unit),'rowvalue');amount_label.setToolTip('Bugünkü ilerleme');today_row.addWidget(amount_label)
            progress=QProgressBar(); progress.setTextVisible(False); progress.setFixedHeight(6);progress.setValue(int(completion_percent(actual,current_target)))
            progress.setStyleSheet(f"QProgressBar {{background:#1E2A3B;border-radius:3px;}} QProgressBar::chunk {{background:{color};border-radius:3px;}}"); today_row.addWidget(progress,1)
            done_today=is_complete(completion_percent(actual,current_target))
            left_label=label('','rowvalue');left_label.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter);today_row.addWidget(left_label)
            l.addLayout(today_row)
            self._card_live[challenge['id']]=(amount_label,progress,current_target,current_unit,left_label)
            self.paint_card_left(challenge['id'],actual)
            if period:
                start=self.to_date(period['start_date']);end=self.to_date(period['end_date']);done=end<today;days=(end-start).days+1
                strip=QHBoxLayout();strip.setSpacing(4);full=counted=made_up=0;total=0.0
                for i in range(days):
                    day=start+timedelta(days=i); g=self.repo.day_goal(challenge['id'],day); a=self.repo.progress(challenge['id'],day)
                    if g and g['period_id']!=period['id']:g=None
                    rest=g and g['rest'];future=day>today;complete=g and is_complete(completion_percent(a,g['target']))
                    # Telafi: bu güne, aynı hedefin başka günlerindeki fazla çalışmadan sayılan miktar.
                    credit=self._credits.get((challenge['id'],day),0.0) if g and not rest and not future and not complete else 0.0
                    filled=credit>0 and is_complete(completion_percent(a+credit,g['target']))
                    status='Gelecek' if future else ('Dinlenme' if rest else ('Tamamlandı' if complete else ('Telafi' if filled else ('Kısmi' if a>0 or credit>0 else ('Bugün' if day==today else 'Kaçırıldı')))))
                    if g and not rest and not future:
                        total+=a
                        if complete:full+=1;counted+=1
                        elif filled:made_up+=1;counted+=1
                        elif day<today:counted+=1
                    share=completion_percent(a+credit,g['target'])/100 if g and g['target'] else 0.0
                    cell=DayCell(status,color,share,day==today,blend(color))
                    note=f"\n+{amount(credit,g['unit'])} telafi (sonradan fazla çalışmayla)" if credit>0 else ''
                    cell.setToolTip(f"{day:%d.%m.%Y} · {'Sonradan tamamlandı' if status=='Telafi' else status}\n{amount(a,g['unit'] if g else challenge['unit'])}{note}"); cell.setAccessibleName(f"{challenge['name']} {day:%d.%m.%Y} {status}")
                    cell.clicked.connect(lambda checked=False,c=challenge,d=day:self.open_day(c,d)); strip.addWidget(cell,1)
                l.addLayout(strip)
                dates=QHBoxLayout();dates.setSpacing(8)
                dates.addWidget(label(f"{start.day} {MONTHS[start.month-1][:3]} {start.year}",'rowhint'));dates.addStretch()
                caption=('Dönem bitti' if done else f"{max(0,min(days,(today-start).days+1))}. gün / {days}")
                caption_label=label(caption,'rowvalue');caption_label.setStyleSheet(f'color:{color};');caption_label.setToolTip(f"{start:%d.%m} – {end:%d.%m.%Y}");dates.addWidget(caption_label);dates.addStretch()
                dates.addWidget(label(f"{end.day} {MONTHS[end.month-1][:3]} {end.year}",'rowhint'));l.addLayout(dates)
                l.addWidget(line())
                streak=streaks.get(challenge['id'],{'current':0,'longest':0})
                stats=QHBoxLayout();stats.setSpacing(16)
                stats.addLayout(self.stat_box('Seri',f"{streak['current']} gün"));stats.addLayout(self.stat_box('Rekor',f"{streak['longest']} gün"))
                stats.addLayout(self.stat_box('Tam gün',f"{full+made_up} / {counted}"+(f' · {made_up} telafi' if made_up else '')))
                account=accounts.get(challenge['id'])
                if account and current_unit!='check':
                    text,_,tone=self.balance_text(account);stats.addLayout(self.stat_box('Durum',text or 'Yolunda',tone if text else AHEAD))
                stats.addStretch()
                stats.addLayout(self.stat_box('Toplam',hours_text(total) if current_unit=='seconds' else (f'{full} gün' if current_unit=='check' else amount(total,current_unit))))
                l.addLayout(stats)
                # Dönem hedefi: 30 günün toplamı, kalanı ve gerideyse günlük telafi önerisi.
                if account and current_unit!='check':
                    w=account['windows']['period'];foot=QFrame();foot.setObjectName('subtile');foot.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
                    fl=QHBoxLayout(foot);fl.setContentsMargins(12,9,14,9);fl.setSpacing(8)
                    fl.addWidget(icon_label('stopwatch',color,18));fl.addWidget(label(f"Dönem hedefi {quantity(w['target'],current_unit)}",'rowvalue'))
                    behind=account['balance']<-1e-9
                    tail=f"{quantity(w['remaining'],current_unit)} kaldı"
                    if behind and account.get('suggestion'):tail+=f" · Telafi için günde +{extra_text(account['suggestion'],current_unit)}"
                    rest_label=label(tail,'rowvalue');rest_label.setStyleSheet(f"color:{BEHIND if behind else '#C3CCD8'};");rest_label.setWordWrap(True);rest_label.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                    fl.addWidget(rest_label,1)
                    l.addWidget(foot)
            else:l.addWidget(label('Bu hedefin henüz bir dönemi yok.','muted'))
            f.setMinimumHeight(l.sizeHint().height());self.challenge_layout.addWidget(f,index//2,index%2)
        for column in range(2):self.challenge_layout.setColumnStretch(column,1)

    def build_challenges(self):
        _,outer=self.page();outer.setSpacing(16);outer.setContentsMargins(24,18,24,24)
        self.goals_banner=self.heading(outer,'Hedefler','Her hedefin 30 günü, serisi ve toplamı. Bir güne tıklayıp o günün kaydını açabilirsin.','hedefler',True)
        self.goals_banner.eyebrow.setProperty('fixed',True);self.goals_banner.eyebrow.setStyleSheet('color:#C9B8FF;')
        row=QHBoxLayout();row.setSpacing(14)
        tabs,items=seg_bar([('active','Aktif hedefler'),('archive','Arşiv')],'active')
        self.active_tab=items['active'];self.archived_cb=items['archive']
        self.archived_cb.setToolTip('Arşivlenen hedefler ve haftalık hedefler: geri alma, yeni dönem, silme.')
        self.archived_cb.toggled.connect(lambda checked:(self.refresh_challenges(),self.paint_goal_tabs()))
        row.addWidget(tabs);row.addStretch()
        for name,color,edge,kind in [('Tam','#5FE0C2','#5FE0C2','full'),('Kısmi','#F2C063','#F2C063','half'),('Sonradan tamamlandı',blend('#5FE0C2'),'#5FE0C2','full'),('Boş gün','#3A4658','#3A4658','full'),('Dinlenme','#5B6778','#5B6778','dash'),('Bugün','transparent','#EEF2F6','ring')]:
            dot=label('');dot.setFixedSize(14,14)
            if kind=='dash':dot.setStyleSheet(f'border:none;border-bottom:2px solid {color};margin:6px 2px;')
            elif kind=='ring':dot.setStyleSheet(f'background:transparent;border:1.5px solid {edge};border-radius:4px;')
            elif kind=='half':dot.setStyleSheet(f'background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1E2A3B,stop:0.5 #1E2A3B,stop:0.51 {color},stop:1 {color});border-radius:4px;')
            else:dot.setStyleSheet(f'background:{color};border:1px solid {edge};border-radius:4px;')
            row.addWidget(dot);row.addWidget(label(name,'rowhint'));row.addSpacing(4)
        add=with_icon(button('Hedef ekle',self.add_challenge,True),'plus','#06231D',16);add.setMinimumHeight(42);row.addSpacing(6);row.addWidget(add)
        outer.addLayout(row)
        self.active_box=QWidget();active=QVBoxLayout(self.active_box);active.setContentsMargins(0,0,0,0);active.setSpacing(16)
        self.challenge_layout=QGridLayout();self.challenge_layout.setSpacing(18);active.addLayout(self.challenge_layout)
        outer.addWidget(self.active_box)
        self.build_habit_manage(outer)
        self.archived_title=label('Arşivlenen hedefler','sectiontitle');self.archived_title.hide();outer.addWidget(self.archived_title)
        self.manage_layout=QGridLayout();self.manage_layout.setSpacing(18);outer.addLayout(self.manage_layout);outer.addStretch()
    def card_menu(self,c,anchor):
        """Hedef kartının … menüsü: eskiden kartın altındaki düğmeler."""
        menu=QMenu(self)
        menu.addAction('Düzenle',lambda c=c:self.edit_challenge(c))
        menu.addAction('Yeni 30 Gün Başlat',lambda c=c:self.restart_challenge(c))
        menu.addAction('Bugünün kaydını aç',lambda c=c:self.open_day(c,self.workday.logical_day(datetime.now())))
        menu.addSeparator()
        menu.addAction('Arşivle',lambda c=c:self.archive_challenge(c))
        remove=menu.addAction('Sil (önce yedek alınır)',lambda c=c:self.delete_challenge(c))
        remove.setToolTip('Hedefi ve bütün kayıtlarını kalıcı olarak siler (önce yedek alınır).')
        self.show_menu(menu,anchor)
    def paint_card_left(self,ident,actual):
        live=self._card_live.get(ident)
        if not live or len(live)<5:return
        target,unit,left=live[2],live[3],live[4]
        if is_complete(completion_percent(actual,target)):left.setText('Tamamlandı');left.setStyleSheet('color:#5FE0C2;')
        elif unit=='check':left.setText('Bekliyor');left.setStyleSheet('color:#C3CCD8;')
        else:left.setText((hours_text(max(0.0,target-actual)) if unit=='seconds' else amount(max(0.0,target-actual),unit))+' kaldı');left.setStyleSheet('color:#C3CCD8;')
    def paint_goal_tabs(self):
        archive=self.archived_cb.isChecked()
        if self.active_tab.isChecked()==archive:self.active_tab.setChecked(not archive)
        self.active_box.setVisible(not archive);self.fit_pages()
    def refresh_goals_banner(self,today):
        """Hedefler başlığı: şimdiki dönemin tarihleri ve planın kısa özeti."""
        if not hasattr(self,'goals_banner'):return
        challenges=self.repo.list_challenges();spans=[];groups={}
        for c in challenges:
            periods=self.repo.periods(c['id']);p=next((p for p in reversed(periods) if self.to_date(p['start_date'])<=today<=self.to_date(p['end_date'])),None)
            if p:
                spans.append((self.to_date(p['start_date']),self.to_date(p['end_date'])))
                key=self.weekdays_text(p['weekdays']);groups[key]=groups.get(key,0)+1
        short=['OCA','ŞUB','MAR','NİS','MAY','HAZ','TEM','AĞU','EYL','EKİ','KAS','ARA']
        if spans:
            first,last=min(a for a,_ in spans),max(b for _,b in spans)
            self.goals_banner.eyebrow.setText(f"{first.day} {short[first.month-1]} {first.year} – {last.day} {short[last.month-1]} {last.year}")
        self.goals_banner.eyebrow.setVisible(bool(spans))
        parts=[(f'{key.lower()} her gün' if key in ('Hafta içi','Hafta sonu') else key)+f' {count} hedef' for key,count in groups.items()]
        parts=[p[0].upper()+p[1:] for p in parts]
        parts+=[f"Haftada {h['per_week']} gün {h['name']}" for h in self.repo.list_habits()]
        self.goals_banner.sub_label.setText(' · '.join(parts) if parts else 'Her hedefin 30 günü, serisi ve toplamı. Bir güne tıklayıp o günün kaydını açabilirsin.')
    def refresh_challenges(self):
        """Arşivlenen hedefler: geri alma ve yeni dönem."""
        self.refresh_habit_manage()
        self.clear_layout(self.manage_layout)
        archived=[c for c in self.repo.list_challenges(True) if c['archived']] if self.archived_cb.isChecked() else []
        self.archived_title.setVisible(bool(archived))
        if hasattr(self,'active_box'):self.active_box.setVisible(not self.archived_cb.isChecked())
        if self.archived_cb.isChecked() and not archived:self.manage_layout.addWidget(label('Arşivlenmiş hedef yok.','muted'),0,0)
        for i,c in enumerate(archived):
            f,l=panel();l.setContentsMargins(22,18,22,16);l.setSpacing(10)
            head=QHBoxLayout();head.setSpacing(12);head.addWidget(icon_box(goal_icon(c),c['color'],40,22))
            name=label(c['name'],'cardhead');name.setWordWrap(True);head.addWidget(name,1);head.addWidget(label(self.target_text(c['target'],c['unit']),'chip'));head.addWidget(label('Arşivde','chip'));l.addLayout(head)
            ps=self.repo.periods(c['id']); p=ps[-1] if ps else None
            l.addWidget(label(f"Son dönem: {self.to_date(p['start_date']):%d.%m.%Y} – {self.to_date(p['end_date']):%d.%m.%Y}" if p else 'Dönem yok','muted'))
            buttons=QHBoxLayout();buttons.setSpacing(8)
            buttons.addWidget(button('Arşivden Çıkar',lambda checked=False,c=c:self.unarchive_challenge(c),True))
            buttons.addWidget(button('Yeni 30 Gün Başlat',lambda checked=False,c=c:self.restart_challenge(c)))
            buttons.addWidget(button('Düzenle',lambda checked=False,c=c:self.edit_challenge(c)));buttons.addStretch()
            remove=button('Sil',lambda checked=False,c=c:self.delete_challenge(c));remove.setObjectName('danger');buttons.addWidget(remove)
            l.addLayout(buttons);f.setMinimumHeight(l.sizeHint().height());self.manage_layout.addWidget(f,i//2,i%2)
        for column in range(2):self.manage_layout.setColumnStretch(column,1)
        self.fit_pages()
    def delete_challenge(self,c):
        """Hedefi kalıcı olarak siler: ne gideceğini sayar, onay ister ve önce yedek alır."""
        try:info_counts=self.repo.challenge_footprint(c['id'])
        except Exception as exc:info(self,'Silinemedi',str(exc));return
        parts=[]
        if info_counts['sessions']:parts.append(f"{info_counts['sessions']} zamanlayıcı oturumu ({hours_text(info_counts['seconds'])})")
        if info_counts['entries']:parts.append(f"{info_counts['entries']} elle eklenen kayıt")
        if info_counts['notes']:parts.append(f"{info_counts['notes']} not")
        records=', '.join(parts) if parts else 'Bu hedefe ait kayıt yok'
        text=(f"{c['name']} kalıcı olarak silinsin mi?\n\nSilinecekler: {records}.\n"
              "Hedef istatistiklerden, Hesap'tan ve dağdan da çıkar.\n\n"
              "Silmeden önce bütün verilerin bir yedeği yedek klasörüne kaydedilir; yanlışlıkla silersen Ayarlar → Yedekten Geri Yükle ile geri getirebilirsin.")
        if not confirm(self,'Hedefi Sil',text):return
        try:
            if self.timer.challenge_id==c['id'] and self.timer.state!='idle':self.timer.stop()
            self.pool.waitForDone()
            safe=''.join(ch if ch.isalnum() else '-' for ch in c['name'])[:30].strip('-') or 'hedef'
            backup=self.backups.manual_backup(self.backups.directory/f'silme-oncesi-{safe}-{datetime.now():%Y%m%d-%H%M%S}.sqlite3')
            self.repo.delete_challenge(c['id'])
            if self.timer.challenge_id==c['id']:self.timer=TimerEngine(self.repo);self.timer.recover()
            self._signatures={};self.refresh()
        except Exception as exc:
            LOGGER.exception('Hedef silinemedi');self.refresh();info(self,'Silinemedi',str(exc));return
        info(self,'Hedef Silindi',f"{c['name']} silindi. Silmeden önceki yedek:\n{backup}")
    def unarchive_challenge(self,c):
        """Arşivlenen hedefi, dönemini değiştirmeden geri getirir."""
        try:self.repo.unarchive_challenge(c['id']);self.refresh()
        except Exception as exc:info(self,'Arşivden Çıkarılamadı',str(exc))
    def add_challenge(self):
        if ChallengeDialog(self.repo,self).exec():self.refresh()
    def edit_challenge(self,c):
        if self.timer.challenge_id==c['id']:self.timer.pause()
        if ChallengeDialog(self.repo,self,c).exec():self.refresh()
    def restart_challenge(self,c):
        if self.timer.challenge_id==c['id']:self.timer.stop()
        if ChallengeDialog(self.repo,self,c,True).exec():self.refresh()
    def archive_challenge(self,c):
        if confirm(self,'Hedefi Arşivle',f"{c['name']} arşivlensin mi? Geçmiş kayıtlar korunacak."):
            if self.timer.challenge_id==c['id']:self.timer.stop()
            self.repo.archive_challenge(c['id']); self.refresh()
    def open_day(self,c,d):
        if self.timer.state=='running':self.timer.tick()
        dialog=DayDialog(self.repo,c,d,self,self.workday.logical_day(datetime.now())); dialog.exec()
        if dialog.changed:self.refresh()

    def build_stats(self):
        _,outer=self.page(); self.heading(outer,'İstatistikler','Seçtiğin aralıkta ne kadar çalıştın ve hedeflerinin ne kadarını tamamladın.')
        filters=QHBoxLayout();filters.setSpacing(10); self.range_combo=QComboBox(); self.range_combo.addItems(['Günlük','Haftalık','Aylık','Yıllık','Özel Aralık']);self.range_combo.setCurrentIndex(2); filters.addWidget(self.range_combo)
        self.from_date=QDateEdit(qdate(date.today())); self.to_date_edit=QDateEdit(qdate(date.today()))
        for control in (self.from_date,self.to_date_edit):control.setCalendarPopup(True); control.setDisplayFormat('dd.MM.yyyy'); filters.addWidget(control)
        filters.addWidget(button('Yenile',lambda checked=False:self.refresh_stats()));self.range_note=label('','muted');filters.addWidget(self.range_note); filters.addStretch(); filters.addWidget(button('CSV Dışa Aktar',self.export_csv)); outer.addLayout(filters)
        # Aralık ya da tarih değişince rapor kendiliğinden yenilenir; ayrı bir düğmeye basmak gerekmez.
        self._stats_timer=QTimer(self);self._stats_timer.setSingleShot(True);self._stats_timer.setInterval(250);self._stats_timer.timeout.connect(lambda:self.refresh_stats(True))
        self.range_combo.currentIndexChanged.connect(self.range_changed)
        for control in (self.from_date,self.to_date_edit):control.dateChanged.connect(self.dates_changed)
        row=QHBoxLayout();row.setSpacing(14); self.report_metrics=[];self.report_hints=[]
        for name in ['Gerçek çalışma','Tamamlama','Tam / eksik gün','Önceki döneme göre']:
            f,l=panel();l.setContentsMargins(18,14,18,14);l.setSpacing(3); l.addWidget(label(name,'muted')); v=label('—','metric'); l.addWidget(v);hint=label('','rowhint');l.addWidget(hint); row.addWidget(f,1); self.report_metrics.append(v);self.report_hints.append(hint)
        self.report_metrics[3].setStyleSheet('color:#F2C063;')
        outer.addLayout(row)
        pg.setConfigOptions(antialias=True)
        charts=QHBoxLayout();charts.setSpacing(14)
        chart,l=panel();l.setContentsMargins(18,14,18,12); l.addWidget(label('Günlük tamamlama','subtitle'))
        self.plot=QuietPlot(background='#0D131C',axisItems={'left':PercentageAxis(orientation='left')});self.plot.setFixedHeight(255);self.plot.showGrid(x=False,y=True,alpha=.16);self.plot.setMenuEnabled(False)
        self.plot.setLabel('left','Tamamlama');self.plot.setLabel('bottom','Çalışma günü')
        # Calendar ticks are dates, not measurements that can use SI prefixes.
        self.plot.getAxis('bottom').enableAutoSIPrefix(False)
        self.plot.getAxis('left').setTicks([[(v,percentage(v)) for v in (0,25,50,75,100)]])
        self.plot.getAxis('left').setStyle(hideOverlappingLabels=False)
        self.plot.getAxis('left').setWidth(74)
        self.plot.getAxis('bottom').setStyle(hideOverlappingLabels=False)
        self.plot.getPlotItem().layout.setContentsMargins(0,14,0,0)
        self.plot.getPlotItem().hideButtons()
        self.plot.getViewBox().setMouseEnabled(x=False,y=False)
        self.plot.getViewBox().setLimits(yMin=0,yMax=100,minYRange=100,maxYRange=100)
        self.plot.getViewBox().enableAutoRange(axis=pg.ViewBox.YAxis,enable=False)
        self.plot.setYRange(0,100,padding=0)
        self.plot.getAxis('left').setTextPen('#94a6b9'); self.plot.getAxis('bottom').setTextPen('#94a6b9'); l.addWidget(self.plot)
        self.chart_hover=label('Bir günün üzerine gel: o günün tamamlaması ve süresi burada görünür.','rowhint');l.addWidget(self.chart_hover)
        self.plot.scene().sigMouseMoved.connect(self.chart_mouse); self.plot.scene().sigMouseClicked.connect(self.chart_click);chart.setMinimumHeight(352); charts.addWidget(chart,3)
        goals,l=panel();l.setContentsMargins(18,14,18,14);l.setSpacing(10);l.addWidget(label('Hedeflere göre süre','subtitle'))
        self.goal_bars=QVBoxLayout();self.goal_bars.setSpacing(6);l.addLayout(self.goal_bars);l.addStretch()
        self.most_label=label('','rowhint');self.most_label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);l.addWidget(self.most_label);charts.addWidget(goals,2)
        outer.addLayout(charts)
        week,l=panel();l.setContentsMargins(18,14,18,10);whead=QHBoxLayout();whead.setSpacing(10);whead.addWidget(label('Haftanın günleri','subtitle'));self.weekday_caption=label('','muted');whead.addWidget(self.weekday_caption);whead.addStretch();l.addLayout(whead)
        self.weekday_bars=ColumnBars(170);l.addWidget(self.weekday_bars);outer.addWidget(week)
        heat,l=panel();l.setContentsMargins(18,14,18,14); l.addWidget(label('Çalışma takvimi','subtitle'));l.addWidget(label('Bir güne tıklayıp o günün kaydını açabilirsin.','rowhint')); self.heat_layout=QGridLayout();self.heat_layout.setSpacing(5);self.heat_layout.setAlignment(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignTop); l.addLayout(self.heat_layout); outer.addWidget(heat)
        table,l=panel();l.setContentsMargins(18,14,18,14);l.addWidget(label('Hedef dökümü','subtitle'))
        self.report_table=QTableWidget(0,6);self.report_table.setHorizontalHeaderLabels(['Hedef','Gerçek Süre','İlerleme','Tamamlama','Tam Gün','Hedef Üstü']);self.setup_table(self.report_table);self.report_table.setMinimumHeight(110);l.addWidget(self.report_table)
        self.weekday_label=label('','rowhint');l.addWidget(self.weekday_label);outer.addWidget(table);outer.addSpacing(8); outer.addStretch(); self.set_range()
    def set_range(self):
        today=self.workday.logical_day(datetime.now()); index=self.range_combo.currentIndex()
        starts=[today,today-timedelta(days=today.weekday()),today.replace(day=1),today.replace(month=1,day=1)]
        if index<4:
            # Hazır aralıklar ilk kayıt gününden önce başlamaz: kullanılmayan günler ortalamayı düşürmesin.
            first=self.stats.first_day();start=starts[index] if first is None else max(starts[index],min(first,today))
            self.from_date.setDate(qdate(start)); self.to_date_edit.setDate(qdate(today))
            self.range_note.setText(f'İlk kaydın {first:%d.%m.%Y}; aralık o günden başlıyor.' if first is not None and start>starts[index] else '')
        else:self.range_note.setText('')
        self.from_date.setEnabled(index==4); self.to_date_edit.setEnabled(index==4)
    def range_changed(self):
        self.set_range()
        if self.stack.currentIndex()==2:self.refresh_stats(True)
    def dates_changed(self):
        if self.range_combo.currentIndex()==4 and self.stack.currentIndex()==2:self._stats_timer.start()
    def chart_mouse(self,pos):
        if not hasattr(self,'current_report'):return
        point=self.plot.getViewBox().mapSceneToView(pos); idx=round(point.x()); rows=self.current_report['daily']
        if 0<=idx<len(rows):
            d=rows[idx];value=d.get('completion');self.chart_hover.setText(f"{self.to_date(d['date']):%d.%m.%Y} · {'Uygun hedef yok' if value is None else percentage(value)} · Gerçek süre {duration(d.get('actual_seconds',0))}")
    def chart_click(self,event):
        if event.double():self.reset_chart_range()
    def reset_chart_range(self):
        count=len(self.current_report['daily']) if hasattr(self,'current_report') else 1
        self.plot.setXRange(-.35,max(.35,count-1+.35),padding=0)
        self.plot.setYRange(0,100,padding=0)
    def heat_columns(self):
        return max(7,min(28,(self.stack.width()-100)//31))
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'confetti'):self.confetti.setGeometry(self.centralWidget().rect())
        if not hasattr(self,'heat_layout'):return
        widgets=[]
        while self.heat_layout.count():widgets.append(self.heat_layout.takeAt(0).widget())
        columns=self.heat_columns()
        for i,widget in enumerate(widgets):self.heat_layout.addWidget(widget,i//columns,i%columns)
        self.fit_pages()
    def refresh_stats(self,quiet=False):
        """Seçili aralığın raporunu arka planda hazırlar. ``quiet``: tarih yazılırken uyarı penceresi açmaz."""
        self._stats_timer.stop()
        if self.range_combo.currentIndex()<4:self.set_range()
        start,end=pydate(self.from_date.date()),pydate(self.to_date_edit.date())
        problem='Başlangıç tarihi bitiş tarihinden sonra olamaz.' if start>end else ('Tek raporda en fazla 10 yıl seçebilirsiniz.' if (end-start).days>3660 else '')
        if problem:
            if quiet:self.chart_hover.setText(problem)
            else:info(self,'Geçersiz Aralık',problem)
            return
        self._report_generation+=1
        task=ReportTask(self.repo,start,end,self._report_generation,self.stats.now); self._report_tasks.append(task)
        self.chart_hover.setText('Rapor hazırlanıyor… Zamanlayıcın çalışmaya devam ediyor.')
        def done(generation,result,error):
            if task in self._report_tasks:self._report_tasks.remove(task)
            if generation!=self._report_generation or self._quitting:return
            if error:info(self,'Rapor Hazırlanamadı',error); return
            self.apply_report(result)
        task.signals.done.connect(done); self.pool.start(task)
    def apply_report(self,r):
        self.current_report=r;self.chart_hover.setText('Bir günün üzerine gel: o günün tamamlaması ve süresi burada görünür.')
        self.report_metrics[0].setText(duration(r['total_seconds']));self.report_metrics[1].setText(shown_percent(r['completion']))
        self.report_metrics[2].setText(f"{r['completed_days']} / {r['missed_days']}")
        change=r.get('change_percent');self.report_metrics[3].setText('Kayıt yok' if change is None else f"{change:+.1f}%".replace('.',','))
        tracked=r.get('tracked_days',sum(1 for d in r['daily'] if not d.get('future')));eligible=r.get('completion_days',sum(1 for d in r['daily'] if d['completion'] is not None))
        self.report_hints[0].setText(f"günde ortalama {hours_text(r['total_seconds']/tracked)}" if tracked else 'henüz gün yok')
        self.report_hints[1].setText((f'{eligible} günün ortalaması'+(' · bugün sürüyor' if r.get('open_day_excluded') else '')) if eligible else 'hedefli gün yok')
        self.report_hints[2].setText('tam gün / eksik gün')
        self.report_hints[3].setText('önceki eş döneme göre' if change is not None else 'önceki dönem boş')
        self.plot.clear(); values=[float('nan') if d['completion'] is None else d['completion'] for d in r['daily']]
        if any(d['completion'] is not None for d in r['daily']):
            self.plot.plot(list(range(len(values))),values,pen=pg.mkPen('#5FE0C2',width=2.5),symbol='o' if len(values)<40 else None,symbolSize=6,symbolBrush='#5FE0C2',connect='finite')
        step=max(1,(len(values)+7)//8);self.plot.getAxis('bottom').setTicks([[(i,self.to_date(r['daily'][i]['date']).strftime('%d.%m.%Y')) for i in range(0,len(values),step)]])
        self.reset_chart_range();self.clear_layout(self.heat_layout)
        # A scrollable calendar carries the full selected date range, including every yearly day.
        columns=self.heat_columns()
        for i,d in enumerate(r['daily']):
            comp=d['completion']; color='#1A2330' if comp is None else ('#2C8F7C' if is_complete(comp) else ('#8A6B34' if comp>0 else '#3A4658'))
            b=QPushButton(self.to_date(d['date']).strftime('%d')); b.setFixedSize(25,25); b.setStyleSheet(f'background:{color}; border:none;border-radius:5px;padding:0;font-size:10px;')
            b.setToolTip(f"{self.to_date(d['date']):%d.%m.%Y} · {'İlk kayıttan önce' if d.get('before_start') else ('Uygun hedef yok' if comp is None else percentage(comp))} · {duration(d.get('actual_seconds',0))}")
            b.clicked.connect(lambda checked=False,day=self.to_date(d['date']):self.inspect_report_day(day));self.heat_layout.addWidget(b,i//columns,i%columns)
        known={c['id']:c for c in self.repo.list_challenges(True)}
        self.report_table.setRowCount(len(r['challenges']))
        self.report_table.setFixedHeight(min(420,max(110,44+34*len(r['challenges']))))
        for i,c in enumerate(r['challenges']):
            progress=' · '.join(amount(value,unit) for unit,value in c.get('actual_by_unit',{}).items() if value>0) or '—'
            self.set_cells(self.report_table,i,[c.get('name',''),duration(c.get('total_seconds',0)),progress,shown_percent(c.get('completion')),str(c.get('completed_days',0)),duration(c.get('extra_seconds',0))])
            owner=known.get(c.get('challenge_id'))
            if owner:self.report_table.item(i,0).setIcon(dot_icon(owner['color']))
        # Hedeflere göre süre: en çok çalışılan hedef tam çubuk, diğerleri ona oranla.
        self.clear_layout(self.goal_bars);top=max((c.get('total_seconds',0) for c in r['challenges']),default=0)
        if not r['challenges']:self.goal_bars.addWidget(label('Bu aralıkta hedef yok.','muted'))
        for c in r['challenges'][:8]:
            owner=known.get(c.get('challenge_id'));color=owner['color'] if owner else '#5FE0C2';seconds=c.get('total_seconds',0)
            line=QHBoxLayout();line.setSpacing(8);dot=label('');dot.setFixedSize(9,9);dot.setStyleSheet(f'background:{color};border-radius:4px;');line.addWidget(dot)
            name=label(c.get('name',''),'rowtitle');name.setToolTip(c.get('name',''));name.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);line.addWidget(name,1)
            other=' · '.join(amount(value,unit) for unit,value in c.get('actual_by_unit',{}).items() if value>0 and unit!='seconds')
            line.addWidget(label(hours_text(seconds) if seconds>0 or not other else other,'muted'));self.goal_bars.addLayout(line)
            self.goal_bars.addWidget(Bar(seconds/top if top>0 else 0,color));self.goal_bars.addSpacing(4)
        most=r.get('most_worked'); most_name=most.get('name','Henüz kayıt yok') if most else 'Henüz kayıt yok'
        self.most_label.setText(f'En çok çalışılan hedef: {most_name}')
        weekdays=r.get('weekday',[]);best=max(weekdays,key=lambda w:w.get('average_seconds',0),default=None);peak=best.get('average_seconds',0) if best else 0
        self.weekday_bars.set_items([{'name':SHORT_DAYS[w['weekday']],'value':short_hours(w.get('average_seconds',0)),'fraction':w.get('average_seconds',0)/peak if peak>0 else 0,'strong':peak>0 and w is best} for w in weekdays])
        self.weekday_caption.setText('günlük ortalama çalışma'+(f" · en verimli gün {WEEKDAYS[best['weekday']]}" if peak>0 else ' · henüz kayıt yok'))
        self.weekday_label.setText(f"Hedef üstü süre: {duration(r['extra_seconds'])} · Dinlenme günü: {r.get('rest_days',0)}")
        self.fit_pages()
    def inspect_report_day(self,day):
        challenges=self.repo.list_challenges(True)
        if not challenges:return
        dialog=QDialog(self); dialog.setWindowTitle(f'{day:%d.%m.%Y} · Hedef seç');dialog.setMinimumWidth(340); l=QVBoxLayout(dialog);l.setContentsMargins(24,22,24,20);l.setSpacing(10)
        l.addWidget(label(f'{day:%d.%m.%Y}','dialogtitle'));l.addWidget(label('Hangi hedefin kaydını açmak istersin?','rowhint'))
        for c in challenges:l.addWidget(button(c['name'],lambda checked=False,c=c:(dialog.accept(),self.open_day(c,day))))
        dialog.exec()

    def build_history(self):
        _,outer=self.page()
        back=button('‹  Ayarlar',lambda checked=False:self.show_page(4));back.setObjectName('ghost');back.setToolTip('Ayarlar sayfasına dön')
        top=QHBoxLayout();top.addWidget(back);top.addStretch();outer.addLayout(top)
        self.heading(outer,'Geçmiş','Kaydedilen oturumlar. Yaptığın düzeltmeler bütün raporlara yansır.')
        today=self.workday.logical_day(datetime.now())
        row=QHBoxLayout();row.setSpacing(8);self.history_chips=[]
        for title,days in (('Bugün',1),('Son 7 gün',7),('Son 30 gün',30)):
            chip=button(title,lambda checked=False,d=days:self.history_quick(d));chip.setObjectName('seg');chip.setCheckable(True);self.history_chips.append((chip,days));row.addWidget(chip)
        row.addSpacing(10)
        self.history_start=QDateEdit(qdate(today-timedelta(days=29)));self.history_end=QDateEdit(qdate(today))
        # Hazır aralık (Bugün / Son 7 / Son 30 gün) seçiliyken liste her yeni günde kendiliğinden ilerler.
        self._history_preset=30;self._history_syncing=False
        for c in (self.history_start,self.history_end):c.setCalendarPopup(True); c.setDisplayFormat('dd.MM.yyyy');c.dateChanged.connect(self.history_dates_edited);row.addWidget(c)
        row.addWidget(button('Filtrele',lambda checked=False:self.refresh_history())); row.addStretch(); row.addWidget(button('+ Manuel Kayıt',self.manual_current,True)); outer.addLayout(row)
        self.history_status=label('','muted');outer.addWidget(self.history_status)
        f,l=panel();l.setContentsMargins(14,12,14,12);self.history_table=QTableWidget(0,5);self.history_table.setHorizontalHeaderLabels(['Hedef','Başlangıç','Bitiş','Gerçek Süre','Not']);self.setup_table(self.history_table);self.history_table.setFixedHeight(260);l.addWidget(self.history_table);outer.addWidget(f)
        row=QHBoxLayout();row.setSpacing(8); row.addWidget(button('Seçili Oturumu Düzenle',self.correct_session)); delete=button('Seçili Oturumu Sil',self.delete_session);delete.setObjectName('danger');row.addWidget(delete); row.addStretch(); outer.addLayout(row)
        outer.addWidget(label('Manuel ilerlemeyi Hedefler sayfasındaki gün kutusundan düzenleyebilirsin.','rowhint')); outer.addStretch();self.sync_history_chips()
    def history_quick(self,days):
        """Hazır aralık: bugün, son 7 gün veya son 30 gün."""
        self._history_preset=days;self.refresh_history()
    def history_dates_edited(self):
        if not self._history_syncing:self._history_preset=None
    def sync_history_chips(self):
        today=self.workday.logical_day(datetime.now());start,end=pydate(self.history_start.date()),pydate(self.history_end.date())
        for chip,days in self.history_chips:
            match=end==today and start==today-timedelta(days=days-1);chip.setChecked(match)
            if match:self._history_preset=days
    def refresh_history(self):
        if self._history_preset:
            today=self.workday.logical_day(datetime.now());self._history_syncing=True
            try:self.history_start.setDate(qdate(today-timedelta(days=self._history_preset-1)));self.history_end.setDate(qdate(today))
            finally:self._history_syncing=False
        start,end=pydate(self.history_start.date()),pydate(self.history_end.date());self.sync_history_chips()
        if start>end:
            self._history_generation+=1;self.history_table.setEnabled(False)
            self.history_status.setText('Geçerli bir tarih aralığı seçip Filtrele düğmesini kullanın.')
            info(self,'Geçersiz Aralık','Başlangıç tarihi bitişten sonra olamaz.');return
        self._history_generation+=1; task=HistoryTask(self.repo,start,end,self._history_generation); self._history_tasks.append(task)
        self.history_table.setEnabled(False)
        def done(generation,rows,error):
            if task in self._history_tasks:self._history_tasks.remove(task)
            if generation!=self._history_generation or self._quitting:return
            if error:
                self.history_status.setText('Geçmiş yüklenemedi. Filtrele ile tekrar deneyin.')
                info(self,'Geçmiş Yüklenemedi',error);return
            self.history_table.setEnabled(True)
            self.apply_history(rows)
        task.signals.done.connect(done); self.pool.start(task)
    def apply_history(self,rows):
        self.history_rows=rows; self.history_table.setRowCount(len(self.history_rows))
        self.history_table.setFixedHeight(min(560,max(260,44+34*len(rows))))
        self.history_status.setText(f"{len(rows)} oturum · Toplam {duration(sum(r['seconds'] for r in rows))}" if rows else 'Bu tarih aralığında çalışma oturumu yok. Bir odak oturumu başlatarak kayıt oluşturabilirsin.')
        known={c['id']:c for c in self.repo.list_challenges(True)}
        for i,row in enumerate(self.history_rows):
            owner=known.get(row['challenge_id'])
            self.set_cells(self.history_table,i,[owner['name'] if owner else 'Hedef',self.timestamp(row['start']),self.timestamp(row['end']),duration(row['seconds']),row.get('note','')])
            if owner:self.history_table.item(i,0).setIcon(dot_icon(owner['color']))
        self.fit_pages()
    def selected_session(self):
        if not self.history_table.isEnabled():return None
        row=self.history_table.currentRow(); return self.history_rows[row] if 0<=row<len(self.history_rows) else None
    def unlock_session_days(self,s):
        """Kapatılmış bir güne ait oturumu düzeltmeden önce günü yeniden açmayı önerir."""
        closed=sorted(set(self.repo.session_days(s['ids']))&self.repo.closed_days())
        if not closed:return True
        names=', '.join(f'{day:%d.%m.%Y}' for day in closed)
        if not confirm(self,'Gün Kapalı',f'Bu oturum kapatılmış bir güne ait ({names}).\nDüzeltme için gün yeniden açılsın mı? Tırmanış ve istatistikler yeni kayda göre yeniden hesaplanır.'):return False
        with self.repo.transaction():
            for day in closed:self.repo.reopen_day(day)
        return True
    def correct_session(self):
        s=self.selected_session()
        if not s:
            if self.history_table.isEnabled():info(self,'Oturum Seç','Önce listeden bir oturum seç.')
            return
        try:
            if not self.unlock_session_days(s):return
        except Exception as exc:info(self,'Düzeltilemedi',str(exc));return
        dlg=QDialog(self); dlg.setWindowTitle('Oturumu Düzelt');dlg.setMinimumWidth(420); l=QVBoxLayout(dlg);l.setContentsMargins(24,22,24,20);l.setSpacing(12)
        l.addWidget(label('Oturumu Düzelt','dialogtitle'));l.addWidget(label('Gerçek süreyi (dakika) ve notu düzeltebilirsin.','rowhint'))
        val=CompactNumberBox();val.setDecimals(8);val.setRange(0 if s['seconds']==0 else .00000001,max(100000,s['seconds']/60*2));val.setSuffix(' dk');val.setValue(s['seconds']/60);initial_value=val.value();l.addWidget(val)
        if s['seconds']==0:
            l.addWidget(label('Eski sıfır süreli kaydın notunu düzenleyebilirsiniz. Çok parçalı kayıtlara süre eklemek için takvimden manuel ilerleme girin.','muted'))
        note=QLineEdit(s.get('note','')); l.addWidget(note)
        def save():
            try:
                # Preserve all source segments; scale durations proportionately inside one transaction.
                unchanged=val.value()==initial_value
                if s['seconds']==0 and not unchanged and len(s['ids'])>1:raise ValueError('Sıfır süreli çok parçalı kayda zaman eklemek için takvimden manuel ilerleme girin.')
                sources={r['id']:r for r in self.repo.list_sessions(pydate(self.history_start.date()),pydate(self.history_end.date()))};ratio=1.0 if unchanged or s['seconds']==0 else val.value()*60/s['seconds']
                # Arka plan bakımı parçaları birleştirmiş olabilir; toplam aynıysa kalan kayıtlar düzeltilir.
                present=[ident for ident in s['ids'] if ident in sources]
                if not present or not math.isclose(sum(sources[ident]['seconds'] for ident in present),s['seconds'],rel_tol=1e-9,abs_tol=1e-9):
                    self.refresh_history();raise ValueError('Bu kayıt az önce güncellendi. Liste yenilendi; oturumu yeniden seçip tekrar deneyin.')
                with self.repo.transaction():
                    for ident in present:self.repo.update_session(ident,val.value()*60 if s['seconds']==0 and not unchanged else sources[ident]['seconds']*ratio,note.text())
                dlg.accept(); self.refresh()
            except Exception as exc:info(dlg,'Düzeltilemedi',str(exc))
        row=QHBoxLayout();row.setSpacing(8);row.addStretch();row.addWidget(button('Vazgeç',dlg.reject));row.addWidget(button('Kaydet',save,True));l.addLayout(row); dlg.exec()
    def delete_session(self):
        s=self.selected_session()
        if not s:
            if self.history_table.isEnabled():info(self,'Oturum Seç','Önce listeden bir oturum seç.')
            return
        if confirm(self,'Oturumu Sil',f"Seçili çalışma oturumu ({duration(s['seconds'])}) kalıcı olarak silinsin mi?"):
            try:
                if not self.unlock_session_days(s):return
                with self.repo.transaction():
                    for ident in s['ids']:self.repo.delete_session(ident)
                self.refresh()
            except Exception as exc:info(self,'Silinemedi',str(exc))

    def setting_row(self,layout,title,hint,control,first=False):
        """Ayar satırı: solda başlık ve açıklama, sağda anahtar ya da alan."""
        frame=QFrame();frame.setObjectName('rowfirst' if first else 'row');frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
        row=QHBoxLayout(frame);row.setContentsMargins(0,12,0,12);row.setSpacing(16)
        texts=QVBoxLayout();texts.setSpacing(3);name=label(title,'setname');name.setStyleSheet('font-size:16px;font-weight:600;');texts.addWidget(name);note=label(hint,'rowhint');note.setWordWrap(True);texts.addWidget(note)
        row.addLayout(texts,1);row.addWidget(control,0,Qt.AlignmentFlag.AlignVCenter);layout.addWidget(frame)
    def settings_card(self,column,title,icon,color):
        """Ayarlar kartı: renkli ikon kutusu ve başlık; altına satırlar eklenir."""
        frame,layout=panel();layout.setContentsMargins(22,18,22,14);layout.setSpacing(0)
        head=QHBoxLayout();head.setSpacing(14);head.addWidget(icon_box(icon,color,46,24));title_label=label(title,'cardhead');title_label.setStyleSheet('font-size:21px;font-weight:800;')
        head.addWidget(title_label,1);layout.addLayout(head);layout.addSpacing(10);column.addWidget(frame)
        return frame,layout
    def build_settings(self):
        _,outer=self.page();outer.setSpacing(16);outer.setContentsMargins(24,18,24,24)
        self.heading(outer,'Ayarlar','Çalışma saatlerini, bildirimleri ve yedeklerini yönet.')
        self._settings_loading=True
        self._settings_timer=QTimer(self);self._settings_timer.setSingleShot(True);self._settings_timer.setInterval(700);self._settings_timer.timeout.connect(self.autosave)
        columns=QHBoxLayout();columns.setSpacing(18);left=QVBoxLayout();left.setSpacing(18);right=QVBoxLayout();right.setSpacing(18)
        self._responsive_rows=getattr(self,'_responsive_rows',[])+[(columns,1000)]
        # Çalışma düzeni
        f,l=self.settings_card(left,'Çalışma düzeni','stopwatch','#5FE0C2')
        self.cutoff=QTimeEdit(QTime.fromString(self.repo.get_setting('cutoff','04:00'),'HH:mm'));self.cutoff.setFixedWidth(110); self.cutoff.setDisplayFormat('HH:mm');self.cutoff.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setting_row(l,'Gün bitiş saati','Bu saatten önceki çalışma bir önceki güne yazılır.',self.cutoff,True)
        times=QWidget();tl=QHBoxLayout(times);tl.setContentsMargins(0,0,0,0);tl.setSpacing(8)
        self.break_work=CompactNumberBox();self.break_rest=CompactNumberBox()
        for box,low,high,key,default,tip in ((self.break_work,5,240,'break_work_minutes',50,'Aralıksız çalışma süresi'),(self.break_rest,1,120,'break_rest_minutes',10,'Mola süresi')):
            box.setDecimals(0);box.setRange(low,high);box.setSuffix(' dk');box.setFixedWidth(92);box.setAlignment(Qt.AlignmentFlag.AlignCenter);box.setToolTip(tip);box.setValue(self.stored_minutes(key,default,low,high));tl.addWidget(box)
        self.setting_row(l,'Çalışma ve mola süresi','Önce aralıksız çalışma, sonra mola süresi (dakika).',times)
        self.mini_cb=Toggle('Pencere tepsideyken mini zamanlayıcıyı göster'); self._mini_enabled=bool(self.repo.get_setting('mini_timer',True)); self.mini_cb.setChecked(self._mini_enabled)
        self.setting_row(l,'Mini zamanlayıcı','Pencere '+('menü çubuğundayken' if IS_MAC else 'tepsideyken')+' köşede küçük bir sayaç gösterir.',self.mini_cb)
        self.autostart=Toggle(startup_title()); self.autostart.setChecked(self.repo.get_setting('startup',False))
        self.setting_row(l,startup_title(),'Bilgisayar açılınca '+('menü çubuğunda' if IS_MAC else 'tepside')+' hazır bekler.',self.autostart)
        l.addSpacing(6);self.settings_status=label('Değişiklikler kendiliğinden kaydedilir.','rowhint');l.addWidget(self.settings_status)
        # Bildirimler
        f,l=self.settings_card(left,'Bildirimler','bell','#B49BFA')
        self.target_notify=Toggle('Günlük hedef tamamlandığında bildir'); self.target_notify.setChecked(self.repo.get_setting('target_notifications',True))
        self.setting_row(l,'Hedef tamamlandığında','Bir hedefin günlük miktarına ulaştığında.',self.target_notify,True)
        self.end_notify=Toggle('Çalışma günü bitmeden 15 dakika önce bildir'); self.end_notify.setChecked(self.repo.get_setting('end_notifications',True))
        self.setting_row(l,'Gün sonu hatırlatması','Çalışma günü bitmeden 15 dakika önce; son kayıtları gözden geçirebilmen için.',self.end_notify)
        self.break_notify=Toggle('Aralıksız çalışınca mola hatırlat');self.break_notify.setChecked(bool(self.repo.get_setting('break_reminders',True)))
        self.setting_row(l,'Mola hatırlatması','Zamanlayıcı aralıksız çalışınca mola vermeni, mola dolunca devam etmeni hatırlatır.',self.break_notify)
        notices=button('Göster',self.show_notices);notices.setObjectName('outline');notices.setMinimumWidth(92)
        self.setting_row(l,'Son bildirimler','Üst menüdeki zil de aynı listeyi açar.',notices)
        self.load_break_settings()
        # Senkronizasyon ve yedekleme
        f,l=self.settings_card(right,'Senkronizasyon ve yedekleme','cloud','#78A9FF')
        self.build_sync_panel(l)
        note=QFrame();note.setObjectName('note');note.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True);nl=QVBoxLayout(note);nl.setContentsMargins(14,10,14,10)
        self.backup_status=label('','soft'); self.backup_status.setWordWrap(True);self.backup_status.setStyleSheet('font-size:13px;');nl.addWidget(self.backup_status)
        backup_now=with_icon(button('Şimdi yedekle',self.manual_backup),'refresh','#5FE0C2',16);backup_now.setObjectName('outline')
        holder=QWidget();hl=QVBoxLayout(holder);hl.setContentsMargins(0,0,0,0);hl.setSpacing(0);hl.addWidget(backup_now)
        self.setting_row(l,'Otomatik yedekleme','Otomatik yedek günde bir kez alınır ve son 30 gün saklanır. Sonraki çalışmaların için Şimdi yedekle\'yi kullan.',holder)
        l.addWidget(note);l.addSpacing(8)
        self.backup_dir=QLineEdit(str(self.backups.directory));self.backup_dir.setToolTip(str(self.backups.directory))
        dirrow=QHBoxLayout();dirrow.setSpacing(8);dirrow.addWidget(label('Yedek klasörü','rowhint'));dirrow.addWidget(self.backup_dir,1);l.addLayout(dirrow);l.addSpacing(10);l.addWidget(line())
        links=QHBoxLayout();links.setSpacing(0);links.setContentsMargins(0,6,0,2)
        for index,(title,name,callback) in enumerate((('Klasör seç','folder',self.select_backup_directory),('Yedekten geri yükle','history',self.restore_backup),('CSV dışa aktar','download',self.export_csv))):
            if index:links.addWidget(line(True,26))
            item=with_icon(button(title,callback),name,'#EEF2F6',18);item.setObjectName('ghost');item.setStyleSheet('QPushButton#ghost {color:#EEF2F6;font-size:14px;}');links.addWidget(item,1)
        l.addLayout(links)
        # Uygulama
        f,l=self.settings_card(right,'Uygulama','sliders','#F2C063')
        self.build_update_panel(l)
        history=with_icon(button('Aç',lambda checked=False:self.show_page(3)),'chevron-right','#EEF2F6',18);history.setObjectName('ghost');history.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setting_row(l,'Geçmiş oturumlar','Kaydedilen bütün çalışma oturumlarını gör, düzelt, sil ya da elle kayıt ekle.',history)
        version=label(__version__,'setname')
        self.setting_row(l,'Sürüm',f'Challenge 30 · veriler bu bilgisayarda saklanır: {self.repo.path}',version)
        exit_label=label('Kırmızı düğme pencereyi kapatır; uygulama menü çubuğunda çalışmaya devam eder. Tamamen kapatmak için menü çubuğundaki simgeden Tamamen Kapat\'ı seç.' if IS_MAC else 'X düğmesi uygulamayı sistem tepsisine küçültür. Tamamen kapatmak için tepsi simgesine sağ tıkla.','rowhint')
        exit_label.setWordWrap(True);l.addSpacing(4);l.addWidget(exit_label);l.addSpacing(6)
        # Verileri sıfırla
        f,l=panel();l.setContentsMargins(22,16,22,16);row=QHBoxLayout();row.setSpacing(14);row.addWidget(icon_box('shield','#FF8FA3',46,24))
        texts=QVBoxLayout();texts.setSpacing(2);t=label('Verileri sıfırla','cardhead');t.setStyleSheet('font-size:21px;font-weight:800;');texts.addWidget(t)
        reset_note=label('Bütün hedefleri, çalışma kayıtlarını ve günleri siler; uygulama boş açılır. Silmeden önce eski verilerin bir yedeği yedek klasörüne kaydedilir.','rowhint');reset_note.setWordWrap(True);texts.addWidget(reset_note)
        row.addLayout(texts,1);erase=with_icon(button('Sıfırla',self.reset_everything),'trash','#FF9FB0',17);erase.setObjectName('dangerline');erase.setMinimumHeight(42);row.addWidget(erase,0,Qt.AlignmentFlag.AlignVCenter)
        l.addLayout(row);right.addWidget(f)
        left.addStretch();right.addStretch();columns.addLayout(left,1);columns.addLayout(right,1);outer.addLayout(columns);outer.addStretch()
        # Ayarlar ayrı bir düğme olmadan, değiştirildikten kısa süre sonra kendiliğinden kaydedilir.
        for toggle in (self.autostart,self.mini_cb,self.target_notify,self.end_notify,self.break_notify):toggle.toggled.connect(self.settings_edited)
        self.cutoff.timeChanged.connect(self.settings_edited);self.break_work.valueChanged.connect(self.settings_edited);self.break_rest.valueChanged.connect(self.settings_edited)
        self.backup_dir.editingFinished.connect(self.settings_edited);self._settings_loading=False
    def settings_edited(self,*_):
        """Kullanıcı Ayarlar sayfasında bir şeyi değiştirdi: kısa bir beklemeden sonra kaydedilir."""
        if self._settings_loading or not self.isVisible() or self.stack.currentIndex()!=4:return
        self.settings_status.setText('Kaydediliyor…');self._settings_timer.start()
    def flush_settings(self):
        """Bekleyen ayar değişikliğini hemen kaydeder (sayfadan çıkarken, kapanırken)."""
        if self._settings_timer.isActive():self._settings_timer.stop();self.autosave()
    def autosave(self):
        self.save_settings(quiet=True)
    def stored_minutes(self,key,default,low,high):
        try:value=int(float(self.repo.get_setting(key,default)))
        except (TypeError,ValueError):value=default
        return max(low,min(high,value))
    def load_break_settings(self):
        """Mola ayarları bellekte tutulur: her saniye veritabanından okunmaz."""
        self._break_enabled=bool(self.repo.get_setting('break_reminders',True))
        self._break_work=self.stored_minutes('break_work_minutes',50,5,240);self._break_rest=self.stored_minutes('break_rest_minutes',10,1,120)
    def build_accounts(self):
        """Hesap: takvime göre hafta, ay ve yıl; ayrıca 30 günlük dönem. Önce durum, sonra ayrıntı, en altta geçmiş."""
        _,outer=self.page();outer.setSpacing(16);outer.setContentsMargins(24,18,24,24)
        self.heading(outer,'Hesap','Ne kadar çalıştın, planına ne kadar yakınsın?','hesap',True)
        row=QHBoxLayout();row.setSpacing(14)
        tabs,self.account_buttons=seg_bar([('week','Bu hafta'),('month','Bu ay'),('period','30 gün'),('year','Bu yıl')],self._account_window,self.set_account_window)
        self.account_group=tabs.group
        for key,b in self.account_buttons.items():b.setToolTip({'week':'Pazartesiden pazara','month':'Ayın 1’inden sonuna','period':'Bu dönem (30 gün): hedefi başlattığın günden itibaren','year':'1 Ocak’tan yıl sonuna'}[key])
        row.addWidget(tabs);row.addStretch()
        chip_frame=QFrame();chip_frame.setObjectName('segbar');chip_frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
        cl=QHBoxLayout(chip_frame);cl.setContentsMargins(14,8,16,8);cl.setSpacing(10);cl.addWidget(icon_label('calendar','#C3CCD8',20))
        self.account_range=label('','setname');cl.addWidget(self.account_range);row.addWidget(chip_frame)
        csv=with_icon(button('CSV indir',self.export_csv),'download','#5FE0C2',18);csv.setObjectName('outline');csv.setMinimumHeight(42);csv.setToolTip('Bütün oturumları ve elle eklenenleri CSV dosyasına aktarır.');row.addWidget(csv)
        outer.addLayout(row)
        self.account_note=label('','rowhint');self.account_note.setWordWrap(True);outer.addWidget(self.account_note)
        # Özet kutuları: çalışılan, bugüne kadar gereken, durum (geride / önde), bugün kalan, bu gidişle sonunda.
        tiles,tl=panel();tl.setContentsMargins(8,14,8,14);strip=QGridLayout();strip.setHorizontalSpacing(0);strip.setVerticalSpacing(18);tl.addLayout(strip)
        self._tile_strip=strip;self._tile_cells=[];self._tile_wide=None
        self.account_metrics=[None]*4;self.account_hints=[None]*4
        layout_order=[(1,'Çalışılan süre','stopwatch','#5FE0C2'),(2,'Bugüne kadar gereken','target-arrow','#EEF2F6'),(0,'Durum','hourglass','#F2C063'),('today','Bugün kalan','calendar','#EEF2F6'),(3,'Bu gidişle sonunda','chart','#78A9FF')]
        for position,(slot,title,name,tint) in enumerate(layout_order):
            divider=line(True,56) if position else None
            holder=QWidget();cell=QHBoxLayout(holder);cell.setContentsMargins(18,0,14,0);cell.setSpacing(14);cell.addWidget(icon_label(name,tint,32),0,Qt.AlignmentFlag.AlignVCenter)
            self._tile_cells.append((divider,holder))
            texts=QVBoxLayout();texts.setSpacing(1);texts.addWidget(label(title,'tilelabel'));value=label('—','tilevalue');texts.addWidget(value);hint=label('','rowhint');hint.setWordWrap(True);hint.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);texts.addWidget(hint)
            cell.addLayout(texts,1)
            if slot=='today':self.account_today,self.account_today_hint=value,hint
            else:self.account_metrics[slot]=value;self.account_hints[slot]=hint
        self.account_metrics[1].setStyleSheet('color:#5FE0C2;')
        self.place_tiles(True);outer.addWidget(tiles)
        head=QHBoxLayout();head.setSpacing(12);head.addWidget(label('Hedeflere göre ilerleme','sectiontitle'))
        legend=label('Halka: seçili hesaba göre yüzde kaç yapıldı · ayrıntı için kartın üzerine gel','muted');legend.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);head.addWidget(legend,1)
        mode,self.account_ring_buttons=seg_bar([('due','Bugüne kadar'),('target','Ay hedefi')],'due',self.set_account_ring)
        self._account_ring='due';head.addWidget(mode);outer.addLayout(head)
        # Genel Bakış'taki gibi halkalı kartlar; sayılar dakikasına kadar tam.
        self.account_layout=QGridLayout();self.account_layout.setSpacing(18);outer.addLayout(self.account_layout)
        self.build_habit_accounts(outer)
        f,l=panel();l.setContentsMargins(22,16,22,14);l.setSpacing(8);head=QHBoxLayout();head.setSpacing(12);head.addWidget(label('Geçen hafta','cardhead'));self.last_week_caption=label('','muted');head.addWidget(self.last_week_caption);head.addStretch();l.addLayout(head)
        self.last_week_layout=QVBoxLayout();self.last_week_layout.setSpacing(8);l.addLayout(self.last_week_layout);outer.addWidget(f)
        # Geçmiş: oturumlar (ayrı sayfa), biten aylar ve biten 30 günler (aşağıda açılır).
        bar,bl=panel();bl.setContentsMargins(20,10,20,10);hist=QHBoxLayout();hist.setSpacing(18)
        hist.addWidget(icon_label('history','#EEF2F6',24));hist.addWidget(label('Geçmiş','cardhead'));hist.addWidget(line(True,30))
        self.history_links={}
        for key,title in (('sessions','Oturumlar'),('months','Geçmiş aylar'),('periods','30 günlük dönemler')):
            link=button(title,lambda checked=False,k=key:self.open_account_history(k));link.setObjectName('textlink');link.setLayoutDirection(Qt.LayoutDirection.RightToLeft);with_icon(link,'arrow-right','#5FE0C2',16)
            link.setCheckable(key!='sessions');self.history_links[key]=link;hist.addWidget(link);hist.addSpacing(24)
        hist.addStretch();bl.addLayout(hist);outer.addWidget(bar)
        self.month_panel,l=panel();l.setContentsMargins(22,16,22,14);l.setSpacing(8);l.addWidget(label('Geçmiş aylar','cardhead'))
        note=label('Biten ayların tam kaydı. Aylık hesap her ayın 1’inde yenilenir; eski bir kaydı düzeltirsen satır da düzelir.','rowhint');note.setWordWrap(True);l.addWidget(note)
        self.month_table=QTableWidget(0,6);self.month_table.setHorizontalHeaderLabels(['Ay','Gereken','Yapılan','Fark','Tam Gün','Hedefler']);self.setup_table(self.month_table)
        self.month_table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.ResizeToContents);self.month_table.horizontalHeader().setSectionResizeMode(5,QHeaderView.ResizeMode.Stretch);l.addWidget(self.month_table);outer.addWidget(self.month_panel)
        self.period_panel,l=panel();l.setContentsMargins(22,16,22,14);l.setSpacing(8);l.addWidget(label('Geçmiş 30 günler','cardhead'))
        note=label('Yeni bir 30 gün başlattığında biten dönem burada bir satır olur. Birikim yeni döneme taşınır, kapanmamış açık taşınmaz.','rowhint');note.setWordWrap(True);l.addWidget(note)
        self.period_table=QTableWidget(0,5);self.period_table.setHorizontalHeaderLabels(['Hedef','Dönem','Gereken','Yapılan','Tam Gün']);self.setup_table(self.period_table);l.addWidget(self.period_table);outer.addWidget(self.period_panel)
        self.month_panel.hide();self.period_panel.hide()
        outer.addStretch()
    def place_tiles(self,wide):
        """Hesap'ın özet kutuları: geniş pencerede tek satır (aralarında çizgi), darda üç sütun."""
        if wide==self._tile_wide:return
        self._tile_wide=wide;strip=self._tile_strip
        for divider,holder in self._tile_cells:
            for item in (divider,holder):
                if item is not None:strip.removeWidget(item)
        for column in range(10):strip.setColumnStretch(column,0)
        for index,(divider,holder) in enumerate(self._tile_cells):
            if wide:
                if divider is not None:strip.addWidget(divider,0,index*2-1,Qt.AlignmentFlag.AlignVCenter);divider.show()
                strip.addWidget(holder,0,index*2);strip.setColumnStretch(index*2,1)
            else:
                if divider is not None:divider.hide()
                strip.addWidget(holder,index//3,index%3);strip.setColumnStretch(index%3,1)
    def open_account_history(self,key):
        """Geçmiş çubuğu: oturumlar ayrı sayfada; aylar ve 30 günler bu sayfanın altında açılıp kapanır."""
        if key=='sessions':self.show_page(3);return
        panel_={'months':self.month_panel,'periods':self.period_panel}[key]
        show=panel_.isHidden();panel_.setVisible(show);self.history_links[key].setChecked(show);self.fit_pages()
        if show:
            scroll=self.stack.widget(5);QTimer.singleShot(0,lambda:scroll.ensureWidgetVisible(panel_,0,40))
    def set_account_ring(self,mode):
        self._account_ring=mode;self.refresh_accounts();self.fit_pages()
    def set_account_window(self,key):
        self._account_window=key;self.refresh_accounts();self.fit_pages()
    @staticmethod
    def difference_text(value,unit):
        """Fark: eksi ise geride, artı ise önde."""
        if abs(value)<1e-9 or (unit=='seconds' and abs(value)<60):return 'Yolunda',ON_TRACK
        return (f'{quantity(value,unit)} önde',AHEAD) if value>0 else (f'{quantity(-value,unit)} geride',BEHIND)
    @staticmethod
    def pace_check(w,unit,key='period'):
        """Günlük tempo gerçekçi mi? Planın kalan günlerdeki kendi miktarının iki katını ya da (süre için) günde 10 saati aşarsa değil."""
        pace=w.get('pace_needed')
        if not pace or not w.get('days_left'):return True,''
        planned=max(0.0,w['target']-w['due'])/w['days_left']
        too_much=(planned>0 and pace>2*planned) or (unit=='seconds' and pace>10*3600)
        if not too_much:return True,''
        # Yeni 30 gün önerisi yalnız 30 günlük dönem görünümünde anlamlı; hafta, ay ve yılda yazılmaz.
        return False,'bu gerçekçi değil.'+(' Açığı kovalamak yerine bugünden temiz bir 30 gün başlatabilirsin.' if key=='period' else '')
    def restart_goal(self,challenge_id):
        c=self.repo.get_challenge(challenge_id)
        if c:self.restart_challenge(c)
    def refresh_accounts(self):
        data=self._accounts or {'goals':[],'totals':{},'last_week':None,'months':[],'periods':[],'today':self.workday.logical_day(datetime.now())}
        key=self._account_window;today=data['today'];totals=data['totals'].get(key)
        for name,b in self.account_buttons.items():b.setChecked(name==key)
        self.account_ring_buttons['target'].setText({'week':'Hafta hedefi','month':'Ay hedefi','period':'Dönem hedefi','year':'Yıl hedefi'}[key])
        for name,b in self.account_ring_buttons.items():b.setChecked(name==self._account_ring)
        pending=[g for g in self._goal_cards.values() if not g['rest'] and g['unit']=='seconds' and not g.get('done')]
        left_today=sum(max(0.0,g['target']-g.get('actual',0.0)) for g in pending)
        self.account_today.setText(hours_text(left_today) if self._goal_cards else '—')
        self.account_today_hint.setText(f"{len(pending)} hedef bitmedi" if pending else ('bugünün hedefleri tamam' if self._goal_cards else ''))
        spans=[g['windows'][key] for g in data['goals'] if g['windows'][key]['target']>0]
        self.account_note.setText({'week':'Pazartesiden pazara bu hafta. Yarıda bırakıp yeniden başlattığın dönemin günleri sayılmaz.','month':'Ayın 1’inden sonuna bu ay. Yarıda bırakıp yeniden başlattığın dönemin günleri sayılmaz.','period':'Hedefi başlattığın günden itibaren 30 gün. Dağ, telafi ve kartlardaki “geride / birikim” etiketi bu hesaba bağlıdır.','year':'1 Ocak’tan bugüne tam kayıt: yarıda bıraktığın dönemlerin günleri de dahil.'}[key])
        projected=[g['windows'][key]['projected_from'] for g in data['goals'] if g['windows'][key].get('projected_from')]
        if projected:
            first=min(projected);self.account_note.setText(self.account_note.text()+f" Dönemin son günü {(first-timedelta(days=1)).day} {MONTHS[(first-timedelta(days=1)).month-1]}; sonrası şimdiki plan aynen sürerse diye sayılır.")
        if spans:
            first,last=min(w['start'] for w in spans),max(w['end'] for w in spans)
            self.account_range.setText(f"{first.day} – {last.day} {MONTHS[last.month-1]} {last.year}" if (first.year,first.month)==(last.year,last.month) else f"{first.day} {MONTHS[first.month-1]} {first.year} – {last.day} {MONTHS[last.month-1]} {last.year}")
            self.account_range.setToolTip(f"{first:%d.%m.%Y} – {last:%d.%m.%Y}")
        else:self.account_range.setText('Hedef yok')
        if totals and totals['goals']:
            text,tone=self.difference_text(totals['difference'],'seconds')
            self.account_metrics[0].setText(text);self.account_metrics[0].setStyleSheet(f'color:{tone};')
            self.account_hints[0].setText(f"{totals['goals']} süre hedefinin toplamı")
            self.account_metrics[1].setText(hours_text(totals['done']));self.account_hints[1].setText(f"hedef {hours_text(totals['target'])}")
            self.account_metrics[2].setText(hours_text(totals['due']));self.account_hints[2].setText(('gerekenin '+whole_percent(min(100,totals['done']/totals['due']*100),totals['done']>=totals['due'])+'’i yapıldı') if totals['due']>0 else 'henüz biten gün yok')
            # Bu gidişle: biten günlerdeki ortalamayla aralığın sonunda varılacak toplam. Az günle yanıltır.
            if totals['forecast'] is not None and totals['target']>0 and totals.get('elapsed_days',0)>=3:
                self.account_metrics[3].setText(hours_text(totals['forecast']));self.account_hints[3].setText('şimdiki ortalamanla · hedefin '+whole_percent(min(100,totals['forecast']/totals['target']*100),totals['forecast']>=totals['target']))
            else:self.account_metrics[3].setText('—');self.account_hints[3].setText('3 gün bitince hesaplanır')
        else:
            for value,hint,text in zip(self.account_metrics,self.account_hints,['—','—','—','—']):value.setText(text);value.setStyleSheet('');hint.setText('')
            self.account_hints[0].setText('Süre hedefi ekleyince burada görünür.')
        self.clear_layout(self.account_layout)
        if not data['goals']:self.account_layout.addWidget(label('Henüz bir hedef yok. Hedefler sayfasından ekleyebilirsin.','muted'))
        columns=max(2,min(4,len(data['goals'])))
        for index,goal in enumerate(data['goals']):
            w=goal['windows'][key];unit=goal['unit']
            card=GlowCard(goal['color']);card.setObjectName('glass');card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True);card.glow_y=96
            box=QVBoxLayout(card);box.setContentsMargins(20,16,16,16);box.setSpacing(6)
            challenge=self.repo.get_challenge(goal['challenge_id']) or {'name':goal['name']}
            top=QHBoxLayout();top.addWidget(icon_label(goal_icon(challenge),goal['color'],28),0,Qt.AlignmentFlag.AlignTop);top.addStretch()
            more=icon_button('more','Hedef işlemleri',None,34,'#C3CCD8');more.clicked.connect(lambda checked=False,c=challenge,b=more:self.card_menu(c,b) if c.get('id') else None);top.addWidget(more,0,Qt.AlignmentFlag.AlignTop)
            box.addLayout(top);box.addSpacing(-30)
            ring=Ring(140)
            base=w['target'] if self._account_ring=='target' else w['due']
            if base>0:
                fraction=w['done']/base;ring.set_state(fraction,whole_percent(min(100,fraction*100),w['done']>=base-1e-9),'YAPILDI',color=goal['color'])
            elif w['target']>0:ring.set_state(0,'%0','BAŞLAMADI',color=goal['color'])
            else:ring.set_state(0,'—','',color=goal['color'])
            box.addWidget(ring,0,Qt.AlignmentFlag.AlignHCenter)
            name=label(goal['name'],'goaltitle');name.setAlignment(Qt.AlignmentFlag.AlignHCenter);name.setWordWrap(True);box.addWidget(name);box.addSpacing(4)
            # Üç ayrı, adıyla yazılmış satır: yapılan · bugüne kadar gereken · aralığın sonuna kadar gereken.
            plan_end=w.get('plan_end')
            if key!='period' and plan_end and plan_end<w['end']:
                end_name=f"{plan_end.day} {month_to(plan_end.month)} kadar"
            else:
                end_name={'week':'Hafta sonuna kadar','month':'Ay sonuna kadar','period':'Dönem sonuna kadar','year':'Yıl sonuna kadar'}[key]
            figures=QGridLayout();figures.setHorizontalSpacing(10);figures.setVerticalSpacing(0)
            for row,(title,value) in enumerate((('Çalışılan',w['done']),('Bugüne kadar gereken',w['due']),(end_name,w['target']))):
                name_cell=label(title,'setname');name_cell.setStyleSheet('color:#C3CCD8;font-weight:600;');value_cell=label(quantity(value,unit),'setname')
                # Dar kartta ad alt satıra kırılır; kart genişleyip sayfayı yana kaydırmaz.
                name_cell.setWordWrap(True);name_cell.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
                value_cell.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                for cell in (name_cell,value_cell):cell.setContentsMargins(0,6,0,6)
                figures.addWidget(name_cell,row*2,0);figures.addWidget(value_cell,row*2,1)
                figures.addWidget(line(),row*2+1,0,1,2)
            figures.setColumnStretch(0,1);box.addLayout(figures);box.addSpacing(4)
            text,tone=self.difference_text(w['difference'],unit) if w['target']>0 or w['done']>0 else ('Hedef yok',ON_TRACK)
            status=label(text,'pill');status.setAlignment(Qt.AlignmentFlag.AlignCenter);status.setFixedHeight(28)
            status.setStyleSheet(f"QLabel {{background:{TINTS[tone]};color:{'#C3CCD8' if tone==ON_TRACK else tone};border-radius:14px;padding:0 14px;font-size:13px;font-weight:800;}}")
            box.addWidget(status,0,Qt.AlignmentFlag.AlignHCenter)
            closing={'week':'Hafta sonuna','month':'Ay sonuna','period':'Dönem sonuna','year':'Yıl sonuna'}[key]
            if key!='period' and plan_end and plan_end<w['end']:
                # Aralık planın bittiği günden uzun (ör. dönem 18 Aralık'ta bitiyor): sonrası için hedef yok.
                closing=f"{plan_end.day} {month_to(plan_end.month)} (dönem sonu)"
            realistic,warning=self.pace_check(w,unit,key)
            if w['target']<=0:sentence=''
            elif w['remaining']<=0:sentence='Bu aralığın hedefi tamamlandı.'
            elif w['pace_needed'] and realistic:sentence=f"{closing} yetişmek için günde {pace_text(w['pace_needed'],unit)}."
            elif w['pace_needed']:sentence=f"{closing} yetişmek için günde {pace_text(w['pace_needed'],unit)} gerekir; {warning}"
            else:sentence=f"Bu aralıkta çalışma günü kalmadı; {quantity(w['remaining'],unit)} eksik kaldı."
            plan=label(sentence or ' ','rowhint');plan.setWordWrap(True);plan.setAlignment(Qt.AlignmentFlag.AlignHCenter|Qt.AlignmentFlag.AlignTop)
            plan.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
            if not realistic and w['pace_needed']:plan.setStyleSheet(f'color:{FAR_BEHIND};font-weight:700;')
            box.addWidget(plan);box.addStretch()
            if not realistic and w['pace_needed'] and key=='period':
                again=button('Yeni 30 gün başlat',lambda checked=False,cid=goal['challenge_id']:self.restart_goal(cid));again.setObjectName('ghost')
                box.addWidget(again,0,Qt.AlignmentFlag.AlignHCenter)
            details=[f"Yapılan: {quantity(w['done'],unit)}",f"Bugüne kadar gereken: {quantity(w['due'],unit)}",
                     f"Aralığın hedefi: {quantity(w['target'],unit)}",f"Kalan: {quantity(w['remaining'],unit)} · kalan çalışma günü: {w['days_left']}"]
            if w['forecast'] is not None and w['average'] and w['elapsed_days']>=3:details.append(f"Şimdiki ortalamanla sonunda: {quantity(w['forecast'],unit)}")
            if w['catch_up'] and unit!='check':details.append(f"Açığı kapatmak için günde +{extra_text(w['catch_up'],unit)}")
            if key=='period' and goal['carried']>0:details.append(f"Önceki dönemden taşınan birikim: {quantity(goal['carried'],unit)}")
            if w.get('projected_from'):details.append(f"{w['projected_from'].day} {MONTHS[w['projected_from'].month-1]} ve sonrası: şimdiki plan aynen sürerse diye sayıldı")
            card.setToolTip('\n'.join(details))
            self.account_layout.addWidget(card,index//columns,index%columns)
        for column in range(4):self.account_layout.setColumnStretch(column,1 if column<columns else 0)
        self.refresh_habit_accounts(key)
        self.clear_layout(self.last_week_layout);last=data['last_week']
        self.last_week_caption.setText(f"{last['start']:%d.%m} – {last['end']:%d.%m.%Y}" if last else '')
        if not last:self.last_week_layout.addWidget(label('Geçen hafta için kayıt yok. İlk haftan bitince özeti burada görürsün.','muted'))
        else:
            best=f" · en iyi gün {WEEKDAYS[last['best_day'].weekday()]} ({hours_text(last['best_seconds'])})" if last['best_day'] else ''
            summary=label(f"Toplam {hours_text(last['total_seconds'])} · {last['full_days']} / {last['goal_days']} tam gün{best}",'soft');summary.setWordWrap(True);self.last_week_layout.addWidget(summary)
            for goal in last['goals']:
                entry=QHBoxLayout();entry.setSpacing(10);dot=label('');dot.setFixedSize(10,10);dot.setStyleSheet(f"background:{goal['color']};border-radius:5px;");entry.addWidget(dot)
                name=label(goal['name'],'rowtitle');name.setMinimumWidth(150);entry.addWidget(name)
                entry.addWidget(Bar(goal['done']/goal['target'] if goal['target']>0 else 1,goal['color'],6),1)
                value=label(f"{quantity(goal['done'],goal['unit'])} / {quantity(goal['target'],goal['unit'])}",'rowhint');value.setMinimumWidth(170);value.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter);entry.addWidget(value)
                self.last_week_layout.addLayout(entry)
        months=data['months'];self.month_table.setRowCount(max(1,len(months)))
        if not months:self.set_cells(self.month_table,0,['Henüz biten ay yok','—','—','—','—',f'{MONTHS[today.month-1]} bitince burada bir satır olur.'])
        for i,month in enumerate(months):
            gap=month['done_seconds']-month['target_seconds'];mark='Yolunda' if abs(gap)<60 else (('+' if gap>0 else '−')+hours_text(abs(gap)))
            parts=' · '.join(f"{g['name']} {quantity(g['done'],g['unit'])} / {quantity(g['target'],g['unit'])}" for g in month['goals'])
            self.set_cells(self.month_table,i,[f"{MONTHS[month['month']-1]} {month['year']}"+(' · sürüyor' if month['current'] else ''),hours_text(month['target_seconds']),hours_text(month['done_seconds']),mark,f"{month['full_days']} / {month['goal_days']}",parts])
            if abs(gap)>=60:self.month_table.item(i,3).setForeground(QColor(AHEAD if gap>0 else BEHIND))
        self.month_table.setFixedHeight(42+34*max(1,len(months)))
        periods=data['periods'];self.period_table.setRowCount(max(1,len(periods)))
        if not periods:self.set_cells(self.period_table,0,['Henüz biten dönem yok','—','—','—','—'])
        for i,period in enumerate(periods):
            self.set_cells(self.period_table,i,[period['name'],f"{period['start']:%d.%m.%Y} – {period['end']:%d.%m.%Y}",quantity(period['target'],period['unit']),quantity(period['done'],period['unit']),f"{period['full_days']} / {period['goal_days']}"+(f" ({period['filled_days']} telafi)" if period['filled_days'] else '')])
            self.period_table.item(i,0).setIcon(dot_icon(period['color']))
        self.period_table.setFixedHeight(42+34*max(1,len(periods)))
    def reset_everything(self):
        """Yedek alır, bütün hedef ve kayıtları siler; tercihler kalır."""
        if not confirm(self,'Her Şeyi Sıfırla','Bütün hedefler, haftalık hedefler, görevler, çalışma kayıtları, notlar ve gün kapanışları silinecek; uygulama boş açılacak.\nSilmeden önce eski verilerin bir yedeği yedek klasörüne kaydedilir.\n\nDevam edilsin mi?'):return
        try:
            if self.timer.state!='idle':self.timer.stop()
            self.pool.waitForDone()
            backup=self.backups.manual_backup(self.backups.directory/f'sifirlama-oncesi-{datetime.now():%Y%m%d-%H%M%S}.sqlite3')
            self.repo.erase_all()
            self.timer=TimerEngine(self.repo);self.timer.recover();self.stats=StatsService(self.repo);self.workday=WorkdayService(self.repo)
            self._timer_fault=None;self._notified.clear();self._end_notified=None;self._celebrated=set();self._signatures={};self.pulse.start();self.refresh()
        except Exception as exc:
            LOGGER.exception('Sıfırlama başarısız');info(self,'Sıfırlanamadı',str(exc));return
        info(self,'Sıfırlandı',f'Uygulama artık boş. Eski verilerin yedeği:\n{backup}\n\nHedefler sayfasından yeni hedeflerini ekleyebilirsin.')
    def reload_preferences(self):
        self._settings_loading=True
        try:self.apply_preferences()
        finally:self._settings_loading=False
    def apply_preferences(self):
        self.backups=BackupService(self.repo)
        self.cutoff.setTime(QTime.fromString(self.repo.get_setting('cutoff','04:00'),'HH:mm'))
        for control,key,default in ((self.autostart,'startup',False),(self.target_notify,'target_notifications',True),(self.end_notify,'end_notifications',True)):
            control.setChecked(self.repo.get_setting(key,default))
        self._mini_enabled=bool(self.repo.get_setting('mini_timer',True));self.mini_cb.setChecked(self._mini_enabled)
        self.load_break_settings();self.break_notify.setChecked(self._break_enabled);self.break_work.setValue(self._break_work);self.break_rest.setValue(self._break_rest)
        self.backup_dir.setText(str(self.backups.directory));self.backup_dir.setToolTip(str(self.backups.directory))
    def select_backup_directory(self):
        directory=QFileDialog.getExistingDirectory(self,'Yedekleme Klasörü',self.backup_dir.text())
        if directory:self.backup_dir.setText(directory);self.backup_dir.setToolTip(directory);self.settings_edited()
    def save_settings(self,quiet=False):
        """Tercihleri kaydeder. ``quiet``: kendiliğinden kayıtta onay penceresi açılmaz, durum satırı güncellenir."""
        self._settings_timer.stop();startup_applied=False;settings_saved=False
        try:
            previous_startup=self.repo.get_setting('startup',False)
            cutoff_changed=self.cutoff.time().toString('HH:mm')!=self.repo.get_setting('cutoff','04:00')
            paused_here=cutoff_changed and self.timer.state=='running'
            if cutoff_changed:self.timer.pause()
            with self.repo.transaction():
                self.repo.set_setting('cutoff',self.cutoff.time().toString('HH:mm')); self.repo.set_setting('startup',self.autostart.isChecked())
                self.repo.set_setting('target_notifications',self.target_notify.isChecked()); self.repo.set_setting('end_notifications',self.end_notify.isChecked()); self.repo.set_setting('backup_directory',self.backup_dir.text().strip()); self.repo.set_setting('mini_timer',self.mini_cb.isChecked())
                self.repo.set_setting('break_reminders',self.break_notify.isChecked());self.repo.set_setting('break_work_minutes',int(self.break_work.value()));self.repo.set_setting('break_rest_minutes',int(self.break_rest.value()))
                set_windows_startup(self.autostart.isChecked());startup_applied=True
            settings_saved=True
            self.reload_preferences(); self.refresh(); self._maintenance_due=True; self.background_backup()
            self.settings_status.setText(f'Kaydedildi · {datetime.now():%H:%M}')
            if not quiet or paused_here:info(self,'Ayarlar Kaydedildi','Tercihler kaydedildi.'+(' Gün bitiş saati değiştiği için zamanlayıcı kaydedilip duraklatıldı; Devam Et ile sürdürebilirsin.' if paused_here else ''))
        except Exception as exc:
            if startup_applied and not settings_saved:
                try:set_windows_startup(previous_startup)
                except Exception as rollback_error:
                    info(self,'Başlangıç Ayarı Kontrol Edilmeli','Ayarlar kaydedilemedi. Windows ile başlatma tercihi geri alınamadı; yeniden kaydetmeyi deneyin.\n'+str(rollback_error))
            self.settings_status.setText('Kaydedilemedi');self.update_timer();info(self,'Kaydedilemedi',str(exc))
    def run_task(self,callback,title,silent=False,after=None):
        task=BackupTask(callback,title); self._tasks.append(task)
        def done(t,result):
            if after:after(t!='İşlem Başarısız')
            self.backup_status.setText(f'{t}: {result}' if result else 'Bugünün otomatik yedeği mevcut. Sonraki çalışmalar için Şimdi Yedekle kullanın.')
            if not silent or t=='İşlem Başarısız':info(self,t,result or 'Tamamlandı.')
            if task in self._tasks:self._tasks.remove(task)
        task.signals.done.connect(done); self.pool.start(task)
    def maintenance(self):
        """Günlük bakım: kayıt parçalarını birleştir, ardından günlük yedeği al."""
        try:self.repo.compact_sessions()
        except Exception:LOGGER.exception('Kayıt birleştirme atlandı')
        return self.backups.ensure_daily()
    def background_backup(self):
        # Yedeğin her dakika yeniden doğrulanması gereksizdi; günde bir kez ve ayar değişince çalışır.
        today=date.today()
        if self._tasks or time.monotonic()<self._maintenance_retry:return
        if self._maintenance_day==today and not self._maintenance_due:return
        self._maintenance_due=False
        def after(ok):
            if ok:self._maintenance_day=today
            else:self._maintenance_retry=time.monotonic()+1800
        self.run_task(self.maintenance,'Otomatik Yedek',True,after)
    def manual_backup(self):
        path,_=QFileDialog.getSaveFileName(self,'Yedeği Kaydet',str(self.backups.directory/f'manuel-{datetime.now():%Y%m%d-%H%M%S}.sqlite3'),'SQLite Yedeği (*.sqlite3)')
        if path:
            try:self.timer.flush();self.refresh();self.run_task(lambda:self.backups.manual_backup(Path(path)),'Yedek Kaydedildi')
            except Exception as exc:info(self,'Yedek Kaydedilemedi',str(exc))
    def restore_backup(self):
        path,_=QFileDialog.getOpenFileName(self,'Yedek Seç',str(self.backups.directory),'SQLite Yedeği (*.sqlite3 *.db)')
        if path and confirm(self,'Yedeği Geri Yükle','Mevcut kayıtlar seçilen yedekle değiştirilecek. Önce mevcut veriler için kurtarma kopyası alınacak. Devam edilsin mi?'):
            try:
                self.timer.stop(); self.pool.waitForDone(); self.backups.restore(Path(path)); self.timer=TimerEngine(self.repo); self.timer.recover(); self.stats=StatsService(self.repo); self.workday=WorkdayService(self.repo)
                self._timer_fault=None;self.pulse.start();self.reload_preferences();self._notified.clear();self._end_notified=None;self.refresh()
            except Exception as exc:info(self,'Geri Yüklenemedi',str(exc))
            else:
                info(self,'Geri Yüklendi','Yedek doğrulandı ve geri yüklendi. Önceki veriler kurtarma kopyasında saklandı.')
                try:set_windows_startup(self.repo.get_setting('startup',False))
                except Exception as exc:info(self,'Başlangıç Ayarı Uygulanamadı','Veriler geri yüklendi; Windows ile başlatma tercihi uygulanamadı. Ayarlar ekranından yeniden kaydedebilirsiniz.\n'+str(exc))
    def export_csv(self):
        path,_=QFileDialog.getSaveFileName(self,'CSV Kaydet','challenge30.csv','CSV Dosyası (*.csv)')
        if path:
            try:
                self.timer.flush();self.refresh()
                start,end=(pydate(self.from_date.date()),pydate(self.to_date_edit.date())) if self.stack.currentIndex()==2 else (None,None)
                self.run_task(lambda:self.backups.export_csv(Path(path),start,end),'CSV Kaydedildi')
            except Exception as exc:info(self,'CSV Kaydedilemedi',str(exc))

    def build_tray(self):
        self.tray=QSystemTrayIcon(tray_icon(self.windowIcon()),self); self.tray.setToolTip('Challenge 30'); menu=QMenu(self)
        for text,callback in [('Uygulamayı Aç',self.show_normal),('Duraklat',self.pause_timer),('Devam Et',self.resume_timer),('Tamamen Kapat',self.quit_app)]:
            action=QAction(text,self); action.triggered.connect(callback); menu.addAction(action)
        self.tray.setContextMenu(menu); self.tray.activated.connect(lambda reason:self.show_normal() if reason==QSystemTrayIcon.ActivationReason.DoubleClick else None)
        if QSystemTrayIcon.isSystemTrayAvailable():self.tray.show()
    def show_normal(self):self._hidden_to_tray=False;self.show(); self.raise_(); self.activateWindow(); self.update_mini()
    def closeEvent(self,event):
        if self._quitting:event.accept();return
        self.flush_settings()
        if QSystemTrayIcon.isSystemTrayAvailable():self.hide(); event.ignore(); self._hidden_to_tray=True; self.tray_hint(); self.update_mini()
        elif self.quit_app():event.accept()
        else:event.ignore()
    def tray_hint(self):
        """İlk küçültmede uygulamanın kapanmadığını bir kez açıkla."""
        try:
            if not self.tray.isVisible() or self.repo.get_setting('tray_hint_shown',False):return
            self.repo.set_setting('tray_hint_shown',True)
            self.notify('Challenge 30 arka planda çalışıyor','Pencere menü çubuğuna küçültüldü; zamanlayıcı devam ediyor. Tam çıkış için menü çubuğundaki simgeden Tamamen Kapat\'ı seçin.' if IS_MAC else 'Pencere sistem tepsisine küçültüldü; zamanlayıcı devam ediyor. Tam çıkış için tepsi simgesine sağ tıklayıp Tamamen Kapat seçin.')
        except Exception:LOGGER.exception('Tepsi bilgilendirmesi gösterilemedi')
    def save_now(self):
        """Kapanma başlarken: ölçülen süre ve bekleyen ayar değişiklikleri hemen diske yazılır."""
        try:
            if self.timer.state=='running' and not self._timer_fault:self.timer.flush()
        except Exception:LOGGER.exception('Kapanış öncesi zamanlayıcı kaydedilemedi')
        try:self.flush_settings()
        except Exception:LOGGER.exception('Kapanış öncesi ayarlar kaydedilemedi')
    def session_ending(self,*_):
        try:self.timer.pause()
        except Exception:LOGGER.exception('Oturum kapanırken zamanlayıcı kaydedilemedi')
        try:self.flush_settings()
        except Exception:LOGGER.exception('Oturum kapanırken ayarlar kaydedilemedi')
        self._quitting=True
    def timer_failed(self,exc):
        self.pulse.stop();self._timer_fault=str(exc)
        try:self.timer.pause()
        except Exception:LOGGER.exception('Zamanlayıcı duraklatılamadı')
        self.update_timer();info(self,'Kayıt Hatası','Çalışma durduruldu. Kaydı Yeniden Dene düğmesiyle kayıt kontrolünü tamamlayın; ardından Devam Et ile çalışmayı başlatabilirsiniz.')
    def quit_app(self):
        try:self.flush_settings()
        except Exception:LOGGER.exception('Kapanırken ayarlar kaydedilemedi')
        try:self.timer.pause()
        except Exception as exc:
            self.pulse.stop();self._timer_fault=str(exc);self.update_timer()
            info(self,'Kapatılamadı','Çalışma kaydı tamamlanamadığı için uygulama açık tutuldu. Kaydı Yeniden Dene düğmesini kullanıp ardından yeniden kapatın.')
            return False
        self.pulse.stop(); self.pool.waitForDone(); self._quitting=True; self.tray.hide()
        if self.mini is not None:self.mini.hide()
        self.close()
        from PySide6.QtWidgets import QApplication
        QApplication.instance().quit()
        return True
    def pause_timer(self):
        if self._timer_fault:self.retry_timer_recording();return
        try:self.timer.pause();self.refresh();self.sync_soon()
        except Exception as exc:
            self.pulse.stop();self._timer_fault=str(exc);self.update_timer()
            info(self,'Kayıt Hatası','Çalışma durduruldu. Kaydı Yeniden Dene düğmesiyle kayıt kontrolünü tamamlayın; ardından Devam Et ile çalışmayı başlatabilirsiniz.')
    def resume_timer(self):
        if self._timer_fault:self.retry_timer_recording();return
        def go():
            try:self.timer.resume();self.pulse.start();self.refresh()
            except Exception as exc:info(self,'Başlatılamadı',str(exc))
        self.guard_start(go)
    def retry_timer_recording(self):
        try:
            self.timer.pause();self._timer_fault=None;self.pulse.start();self.refresh()
        except Exception as exc:
            self.pulse.stop();self._timer_fault=str(exc);self.update_timer();info(self,'Kayıt Hatası','Kayıt hâlâ yapılamıyor. Zamanlayıcı yeniden başlatılmadı. Tekrar deneyin veya uygulamayı yeniden açın.')
    def start_pause(self):
        if self._timer_fault:self.retry_timer_recording();return
        if self.timer.state=='running':return self.start_pause_now()
        # Başka bilgisayarda zamanlayıcı çalışıyorsa önce onu durdurmak gerekir.
        self.guard_start(self.start_pause_now)
    def start_pause_now(self):
        try:
            if self.timer.state=='running':self.timer.pause()
            elif self.timer.state=='paused' and self.timer.challenge_id==self.timer_combo.currentData():self.timer.resume()
            else:
                ident=self.timer_combo.currentData()
                if ident is None:raise ValueError('Zamanlayıcı için süre tabanlı bir hedef ekleyin.')
                self.timer.start(ident,self.timer_note.text().strip())
            self.pulse.start();self.refresh()
            if self.timer.state!='running':self.sync_soon()
        except Exception as exc:info(self,'Zamanlayıcı',str(exc))
    def stop_timer(self):
        if self._timer_fault:self.retry_timer_recording();return
        try:self.timer.stop()
        except Exception as exc:LOGGER.exception('Zamanlayıcı durdurulamadı');self.timer_failed(exc);return
        self._chosen_goal=None;self.refresh();self.sync_soon()
    def switch_timer(self):
        if self._timer_fault:return
        if self.timer.state=='running' and self.timer_combo.currentData() is not None:
            try:self.timer.start(self.timer_combo.currentData(),self.timer_note.text().strip());self.refresh()
            except Exception as exc:info(self,'Geçiş Yapılamadı',str(exc))
        elif hasattr(self,'tray'):self.update_timer()
    def show_menu(self,menu,anchor):
        """… menülerini düğmenin altında açar (testler bunu yakalayıp menüdeki işi seçer)."""
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))
    def manual_current(self):
        ident=self.timer_combo.currentData(); c=self.repo.get_challenge(ident) if ident else next(iter(self.repo.list_challenges()),None)
        if c:self.open_day(c,self.workday.logical_day(datetime.now()))
        else:info(self,'Hedef Yok','Önce bir hedef ekleyin.')
    def finish_day(self):
        now=datetime.now();day=self.workday.logical_day(now)
        if day>self.workday.natural_day(now):
            # Gün erken bitirildiyse sıradaki günü, takvimde o gün başlamadan kapatmak bir günü boşa harcar.
            ended=self.workday.natural_day(now)
            if not confirm(self,'Bugün Zaten Bitirildi',f'{ended:%d.%m.%Y} gününü zaten bitirdin; uygulama {day:%d.%m.%Y} gününe geçti ve şimdi yaptığın çalışma o güne yazılıyor.\n{day:%d.%m.%Y} günü ancak takvimde başladıktan sonra bitirilebilir.\n\nGünü yanlışlıkla bitirdiysen geri açabilirsin. {ended:%d.%m.%Y} günü geri açılsın mı?'):return
            try:
                if self.timer.state!='idle':self.timer.stop()
                self.workday.undo_close(datetime.now());self.refresh()
                info(self,'Gün Geri Açıldı',f'{ended:%d.%m.%Y} yeniden bugünün çalışma günü. Kayıtların yerinde duruyor.')
            except Exception as exc:self.refresh();info(self,'Gün Geri Açılamadı',str(exc))
            return
        try:
            self.timer.flush();result=self.stats.day(day)
        except Exception as exc:LOGGER.exception('Gün özeti hazırlanamadı');info(self,'Gün Kapatılamadı',str(exc));return
        pending=[d['name'] for d in result['details'] if d.get('eligible') and not is_complete(d.get('completion'))]
        text=f'{day:%d.%m.%Y} çalışma günü kapatılsın mı?'
        if pending:text+=f"\n\nHenüz tamamlanmayan {len(pending)} hedef var: {', '.join(pending)}.\nGünü şimdi bitirirsen bugün tam gün sayılmaz."
        text+=f"\n\nZamanlayıcı kaydedilip durdurulur ve uygulama {day+timedelta(days=1):%d.%m.%Y} gününe geçer; sonraki çalışman o güne yazılır."
        if not confirm(self,'Günü Erken Kapat',text):return
        try:
            if self.workday.logical_day(datetime.now())!=day:
                self.refresh();info(self,'Çalışma Günü Değişti','Onay sırasında çalışma günü değişti. Hiçbir gün kapatılmadı. Güncel tarihi kontrol edip yeniden deneyin.');return
            # Oturum kapanır: yeni günde sayaç dünün süresini göstermeden sıfırdan başlar.
            self.timer.stop()
            result=self.stats.day(day);self.workday.close_day(datetime.now(),expected_day=day);self.refresh()
            completion_text='Uygun hedef yok' if result['completion'] is None else shown_percent(result['completion'])
            lines=[f"{'✓' if is_complete(d.get('completion')) else '–'} {d['name']}: {amount(d['actual'],d['unit'])}"+('' if d['unit']=='check' else f" / {amount(d['target'],d['unit'])}") for d in result['details'] if d.get('eligible')]
            step=next((e for e in (self._climb or {}).get('days',[]) if e['date']==day),None)
            moved={'up':'Dağda 1 adım yukarı çıktın.','filled':'Dağda 1 adım yukarı çıktın.','partial':f"Dağda {steps_text(step['delta'])} adım çıktın.",'stay':'Dağda yerinde kaldın.','rest':'Dinlenme günü: dağda yerinde kaldın.'}.get(step['outcome'],'Dağda 1 adım geri indin.' if step['delta']<0 else 'Başlangıçta kaldın.') if step else ''
            info(self,'Gün Tamamlandı',f"{day:%d.%m.%Y}\n"+('\n'.join(lines)+'\n\n' if lines else '')+f"Günlük tamamlama: {completion_text}\nGerçek çalışma: {duration(result['actual_seconds'])}\nHedef üstü: {duration(result['extra_seconds'])}"+(f"\n{moved}" if moved else '')+f"\n\nUygulama {self.workday.logical_day(datetime.now()):%d.%m.%Y} gününe geçti.")
        except Exception as exc:self.refresh();info(self,'Gün Kapatılamadı',str(exc))
    def tick(self):
        if self._timer_fault:return
        try:
            event=self.timer.tick(); self._tick_count+=1
        except Exception as exc:
            LOGGER.exception('Zamanlayıcı kaydı başarısız');self.timer_failed(exc);return
        # Ölçüm yukarıda tamamlandı. Aşağıdaki ekran yenilemesindeki bir sorun
        # günlüğe yazılır ama çalışan zamanlayıcıyı durdurmaz.
        try:
            self.update_timer()
            if event and event.get('event')=='paused':
                message={'unit_change':'Yeni çalışma gününde hedefin ölçü birimi değişti. Süre zamanlayıcısı duraklatıldı.',
                         'recording_error':'Kayıt sırasında bir sorun oluştu. Ölçülen süre kaydedildi ve zamanlayıcı duraklatıldı.'}.get(
                             event.get('reason'),'Uyku veya saat değişikliği algılandı. Belirsiz süre eklenmedi. Devam Et ile sürdürebilirsin.')
                self.notify('Zamanlayıcı Duraklatıldı',message);self.refresh()
            if self.workday.logical_day(datetime.now())!=self._last_workday:self.refresh()
            streaks=None
            if self._tick_count%5==0:streaks=self.refresh_dashboard_metrics();self.check_notifications()
            self.check_break()
            if self._week_notice and self.isVisible() and not self._hidden_to_tray:
                # Yeni haftanın ilk açılışında bir kez: geçen haftanın özeti hazır.
                self.repo.set_setting('week_summary_seen',self._week_notice);self._week_notice=None
                if not self.toast.isVisible():self.toast.announce('Geçen haftanın özeti Hesap sayfasında hazır.')
            if self._tick_count%30==0:self.load_accounts(self.workday.logical_day(datetime.now()));self.refresh_cards(streaks); self.refresh_recent(); self.refresh_goals(); self.refresh_climb(); self.refresh_badges(streaks)
            if self._tick_count%30==0:self.refresh_upcoming()
            if self._tick_count%60==0:self.background_backup();self.check_task_reminders()
        except Exception:
            LOGGER.exception('Ekran yenilenemedi')
    def notify(self,title,message):
        self.remember_notice(title,message)
        if QSystemTrayIcon.isSystemTrayAvailable():self.tray.showMessage(title,message,QSystemTrayIcon.MessageIcon.Information,7000)
    def check_notifications(self):
        day=self.workday.logical_day(datetime.now()); result=self.stats.day(day)
        if self.repo.get_setting('target_notifications',True):
            for d in result['details']:
                key=(day,d['challenge_id'])
                if d.get('eligible') and is_complete(d.get('completion')) and key not in self._notified:self._notified.add(key); self.notify('Günlük Hedef Tamamlandı',f"{d['name']} · Bugünün hedefine ulaştın.")
        cutoff=datetime.combine(datetime.now().date(),datetime.strptime(self.repo.get_setting('cutoff','04:00'),'%H:%M').time())
        if cutoff<=datetime.now():cutoff+=timedelta(days=1)
        if self.repo.get_setting('end_notifications',True) and day==self.workday.natural_day(datetime.now()) and 0<(cutoff-datetime.now()).total_seconds()<=900 and self._end_notified!=cutoff.date():
            self._end_notified=cutoff.date(); self.notify('Çalışma Günü Sona Yaklaşıyor','Gün bitimine 15 dakika kaldı. Son kayıtlarını gözden geçirebilirsin.')
    def check_break(self):
        """Mola hatırlatıcısı: aralıksız çalışma süresi dolunca mola, mola dolunca devam bildirimi."""
        if not self._break_enabled:
            self._focus_since=self._break_until=None;self._break_pending=False;return
        now=datetime.now()
        if self.timer.state=='running' and not self._timer_fault:
            self._break_until=None
            if self._focus_since is None or now<self._focus_since:self._focus_since=now;self._break_pending=False
            if (now-self._focus_since).total_seconds()>=self._break_work*60:
                self._focus_since=now;self._break_pending=True
                text=f'{self._break_work} dakikadır aralıksız çalışıyorsun. {self._break_rest} dakika mola ver.'
                self.notify('Mola Zamanı',text)
                if self.isVisible() and not self._hidden_to_tray:self.toast.announce(f'Mola zamanı · {self._break_rest} dakika dinlen')
        else:
            if self._focus_since is not None:
                # Çalışma durdu: mola hatırlatıldıysa mola süresi şimdi başlar.
                self._break_until=now+timedelta(minutes=self._break_rest) if self._break_pending else None
                self._focus_since=None;self._break_pending=False
            if self._break_until is not None and now>=self._break_until:
                self._break_until=None;self.notify('Mola Bitti','Mola süren doldu. Hazırsan kaldığın yerden devam et.')
    def settle_timer(self,today):
        """Yeni çalışma gününe eski oturumun sayacı taşınmaz.

        Duraklatılmış oturum kapanır (süresi zaten kayıtlıdır); çalışan oturum kaydedilir ve
        sayaç yeni gün için sıfırdan saymaya devam eder. Böylece kartta dünün süresi durmaz.
        """
        if self._timer_fault or self.timer.state=='idle':return
        began=self.timer.session_day
        if began is None or began>=today:return
        try:
            if self.timer.state=='running':self.timer.restart_session()
            if self.timer.state=='paused':self.timer.stop()
        except Exception:LOGGER.exception('Zamanlayıcı yeni güne taşınamadı')
    def refresh(self):
        today=self.workday.logical_day(datetime.now())
        self.settle_timer(today)
        selected=self.timer.challenge_id or self.timer_combo.currentData(); self.timer_combo.blockSignals(True); self.timer_combo.clear()
        if getattr(self,'_last_workday',today)!=today:self._chosen_goal=None
        self._last_workday=today
        for c in self.repo.list_challenges():
            goal=self.repo.day_goal(c['id'],today)
            if (goal['unit'] if goal else c['unit'])=='seconds':self.timer_combo.addItem(c['name'],c['id'])
        index=self.timer_combo.findData(selected)
        if index>=0:self.timer_combo.setCurrentIndex(index)
        elif selected is not None and self.timer.state!='idle':
            self.timer_combo.setCurrentIndex(-1);self.timer_combo.setPlaceholderText('Yeni bir süre hedefi seçin')
        self.timer_combo.blockSignals(False);streaks=self.stats.streaks(as_of=today);self.load_accounts(today);self.refresh_dashboard_metrics(streaks);self.refresh_cards(streaks);self.refresh_goals_banner(today);self.refresh_challenges(); self.refresh_recent(); self.refresh_goals(); self.pick_next(); self.refresh_climb(); self.refresh_badges(streaks); self.update_timer()
        if self.stack.currentIndex()==2:self.refresh_stats()
        if self.stack.currentIndex()==3:self.refresh_history()
        if self.stack.currentIndex()==5:self.refresh_accounts()
        self.refresh_habit_manage();self.refresh_upcoming()
        if self.stack.currentIndex()==6:self.refresh_tasks()
        self.fit_pages()
    def load_accounts(self,today):
        """Hedef hesabı ve telafi dağılımı: kartlar, Hedefler ve Hesap sayfası aynı sonucu kullanır."""
        try:
            self._accounts=self.stats.accounts(as_of=today);self._credits=self.stats.credit_map()
        except Exception:
            LOGGER.exception('Hedef hesabı hazırlanamadı');self._accounts=None;self._credits={}
            return
        last=self._accounts.get('last_week')
        if last and self.repo.get_setting('week_summary_seen','')!=last['end'].isoformat():self._week_notice=last['end'].isoformat()
    @staticmethod
    def greeting(hour):
        """Saate göre selam; gece yarısından sabaha kadar da gecedir."""
        if hour<5 or hour>=23:return 'İyi geceler'
        return 'Günaydın' if hour<12 else ('İyi günler' if hour<18 else 'İyi akşamlar')
    def refresh_dashboard_metrics(self,streaks=None):
        today=self.workday.logical_day(datetime.now()); d=self.stats.day(today);streaks=self.stats.streaks(as_of=today) if streaks is None else streaks;s=streaks[None]
        greeting=self.greeting(datetime.now().hour)
        self.today_label.setText(f"{today.day} {MONTHS[today.month-1]} {today.year} · {WEEKDAYS[today.weekday()]} · {greeting}")
        self.motto.setText('“'+MOTTOS[today.toordinal()%len(MOTTOS)]+'”')
        self.side_day.setText(today.strftime('%d.%m.%Y'));self.paint_dated_eyebrows(today);self.streak_label.setText(f"{s['current']} günlük seri");self.week_caption.setText(f"{s['current']} gündür üst üste bütün hedefler tamam." if s['current'] else 'Bugün bütün hedefleri bitirirsen seri başlar.')
        active=[detail for detail in d['details'] if not detail.get('inactive') and not detail.get('future')]
        self.eligible_label.setText(f"{d['completed']} / {d['eligible']} günlük hedef tamamlandı" if d['eligible'] else ('Bugün dinlenme zamanı' if active and all(detail['rest'] for detail in active) else 'Bugün aktif hedef yok'))
        for v,text in zip(self.metrics,[shown_percent(d['completion']),duration(d['actual_seconds']),duration(d['extra_seconds']),f"{s['longest']} gün"]):v.setText(text)
        cutoff=self.repo.get_setting('cutoff','04:00');self.day_end_label.setText('Çalışma günü bitişi · '+cutoff)
        try:self._cutoff=datetime.strptime(cutoff,'%H:%M').time()
        except (TypeError,ValueError):self._cutoff=None
        return streaks
    def update_timer(self):
        self.timer_combo.setEnabled(not self._timer_fault)
        for action in self.tray.contextMenu().actions():
            if action.text()=='Devam Et':action.setEnabled(not self._timer_fault)
        if self._timer_fault:
            self.timer_clock.setText(duration(int(self.timer.elapsed)));self.timer_status.setText('Kayıt durdu · Yeniden deneme gerekiyor');self.start_button.setText('Kaydı Yeniden Dene');self.stop_button.setEnabled(False);self.update_today();self.update_mini();return
        self.timer_clock.setText(duration(int(self.timer.elapsed))); self.timer_status.setText({'idle':'Başlamaya hazır','running':'Odak oturumu devam ediyor','paused':'Duraklatıldı · Kayıtlar güvende'}[self.timer.state])
        remote=getattr(self,'_remote_timer',None)
        if remote and self.timer.state!='running' and not getattr(self,'_takeover',None):
            self.timer_status.setText(f"Zamanlayıcı {remote.get('name') or 'diğer bilgisayar'}'da çalışıyor · {remote.get('challenge') or ''}".rstrip(' ·'))
        if self.timer.state=='paused':
            why={'system_suspend':'Bilgisayar uykuya geçti','sampling_gap':'Uzun bir kesinti algılandı','clock_change':'Sistem saati değişti','interrupted':'Önceki oturum kurtarıldı','unit_change':'Hedefin birimi değişti','recording_error':'Kayıt sorunu yaşandı'}.get(self.timer.last_reason)
            if why:self.timer_status.setText(why+' · Devam Et ile sürdür')
        tip='Challenge 30'+(' · '+self.timer_combo.currentText()+' · '+duration(int(self.timer.elapsed)) if self.timer.state=='running' and self.timer_combo.currentData()==self.timer.challenge_id else (' · Duraklatıldı' if self.timer.state=='paused' else ''))
        if tip!=self._tray_tip:self._tray_tip=tip;self.tray.setToolTip(tip)
        name=self.timer_combo.currentText() if self.timer_combo.currentIndex()>=0 else '';name=name if len(name)<=18 else name[:17]+'…'
        self.start_button.setText({'idle':'Başlat · '+name if name else 'Odaklanmaya Başla','running':'Duraklat','paused':'Devam et · '+name if name else 'Devam Et'}[self.timer.state]); self.stop_button.setEnabled(self.timer.state!='idle')
        if self.timer.state=='paused' and self.timer.challenge_id!=self.timer_combo.currentData():
            previous=self.repo.get_challenge(self.timer.challenge_id)
            self.timer_status.setText((previous['name']+' · ' if previous else '')+'Önceki oturum duraklatıldı')
            self.start_button.setText('Yeni Hedefle Başla')
        ident=self.timer_combo.currentData(); day=self.workday.logical_day(datetime.now()); goal=self.repo.day_goal(ident,day) if ident else None
        if goal:
            actual=self.repo.progress(ident,day)
            if self.timer.state=='running' and self.timer.challenge_id==ident:
                # Henüz kaydedilmemiş saniyeleri de göster: sayaç ve kart her saniye ilerler.
                actual+=self.timer.unsaved_seconds;live=self._card_live.get(ident);self.paint_goal(ident,actual)
                if live and live[3]=='seconds':
                    live[0].setText(amount(actual,'seconds')+' / '+amount(live[2],'seconds'));live[1].setValue(int(completion_percent(actual,live[2])));self.paint_card_left(ident,actual)
            remaining=0 if is_complete(completion_percent(actual,goal['target'])) else max(0,goal['target']-actual)
            self.remaining.setText('Dinlenme günü · Çalışma isteğe bağlı' if goal['rest'] else ('Günlük hedef tamamlandı · +'+amount(actual-goal['target'],'seconds')+' ekstra' if remaining==0 else 'Günlük hedefe kalan · '+amount(remaining,'seconds')))
        else:self.remaining.setText('Bu gün aktif hedef dönemi dışında. Çalışma süren kaydedilir.')
        self.paint_timer_icons();self.update_today();self.update_mini()
    def paint_timer_icons(self):
        """Zamanlayıcı çubuğundaki ikonlar: seçili hedefin ikonu, durum işareti, düğmedeki oynat/duraklat."""
        ident=self.timer_combo.currentData();card=self._goal_cards.get(ident) if ident is not None else None
        challenge=None if card else (self.repo.get_challenge(ident) if ident else None)
        name=card['icon'] if card else (goal_icon(challenge) if challenge else 'target')
        color=card['color'] if card else (challenge['color'] if challenge else '#5FE0C2')
        state=self.timer.state if not self._timer_fault else 'fault'
        key=(name,color,state)
        if getattr(self,'_timer_icon_key',None)==key:return
        self._timer_icon_key=key
        self.timer_icon.setPixmap(icon_pixmap(name,color,30,2.0))
        marks={'running':('play','#5FE0C2'),'paused':('pause','#F2C063'),'fault':('info','#FF9FB0')}
        if state in marks:self.timer_state_icon.setPixmap(icon_pixmap(marks[state][0],marks[state][1],26,2.0))
        else:self.timer_state_icon.clear()
        glyph='pause' if state=='running' else ('refresh' if state=='fault' else 'play')
        with_icon(self.start_button,glyph,'#06231D',18)
    def refresh_recent(self):
        rows=self.repo.recent_sessions(3); self.recent.setRowCount(max(1,len(rows))); names={c['id']:c['name'] for c in self.repo.list_challenges(True)}
        if not rows:self.set_cells(self.recent,0,['Henüz çalışma kaydı yok','—','—','İlk odak oturumunu başlat.'])
        else:
            for i,r in enumerate(rows):self.set_cells(self.recent,i,[names.get(r['challenge_id'],'Hedef'),self.timestamp(r['start']),duration(r['seconds']),r.get('note','')])
    def show_page(self,index):
        if self.stack.currentIndex()==4 and index!=4:self.flush_settings()
        self.stack.setCurrentIndex(index)
        owner=self.nav_group.button(NAV_OWNER.get(index,index))
        if owner:owner.setChecked(True)
        if index==2:self.set_range(); self.refresh_stats()
        elif index==3:self.refresh_history()
        elif index==1:self.refresh_challenges()
        elif index==5:self.refresh_accounts()
        elif index==6:self.refresh_tasks()
        self.fit_pages()
    @staticmethod
    def to_date(value):return date.fromisoformat(value) if isinstance(value,str) else value
    @staticmethod
    def timestamp(value):
        try:return datetime.fromisoformat(value).strftime('%d.%m.%Y %H:%M:%S')
        except (ValueError,TypeError):return str(value)
    @staticmethod
    def set_cells(table,row,values):
        for col,value in enumerate(values):
            item=QTableWidgetItem(str(value));item.setToolTip(str(value));title=table.horizontalHeaderItem(col).text()
            alignment=Qt.AlignmentFlag.AlignRight if title in NUMERIC_COLUMNS else Qt.AlignmentFlag.AlignLeft
            item.setTextAlignment(alignment|Qt.AlignmentFlag.AlignVCenter);table.setItem(row,col,item)
