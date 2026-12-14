"""Qt offscreen integration checks for the Turkish desktop workflows.

These tests exercise actual widgets and SQLite services. Native Windows tray
availability is simulated; tray callbacks and close behavior are still executed.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QTime, QTimer, Qt, QPoint, QRect
from PySide6.QtWidgets import QApplication, QDialog, QDoubleSpinBox, QLineEdit, QPushButton, QSystemTrayIcon

from challenge30.database import Repository
from challenge30.domain import WorkdayService
from challenge30.reports import StatsService
from challenge30.timer import TimerEngine
from challenge30.ui import dialogs, main_window
from challenge30.ui.dialogs import ChallengeDialog, DayDialog, pydate, qdate
from challenge30.ui.theme import percentage, duration, amount


class Clocks:
    def __init__(self):
        self.wall = datetime.now().replace(hour=12, minute=0, second=0, microsecond=0)
        self.mono = 100.0

    def advance(self, seconds):
        self.wall += timedelta(seconds=seconds)
        self.mono += seconds


@pytest.fixture(scope="session")
def qt_app():
    from PySide6.QtGui import QFontDatabase, QFont
    from PySide6.QtCore import QLocale
    from challenge30.integrations import asset_path
    app = QApplication.instance() or QApplication([])
    QFontDatabase.addApplicationFont(str(asset_path('Manrope.ttf')))
    QLocale.setDefault(QLocale(QLocale.Language.Turkish, QLocale.Country.Turkey))
    app.setFont(QFont('Manrope',10));app.setStyle('Fusion')
    app.setQuitOnLastWindowClosed(False)
    yield app


@pytest.fixture
def desktop(qt_app, tmp_path, monkeypatch):
    notices = []
    # The session-wide Qt loop stays usable after exercising full-quit callbacks.
    # Actual process exit is covered by the native Windows smoke test.
    monkeypatch.setattr(qt_app,'quit',lambda:None)
    monkeypatch.setattr(dialogs, "info", lambda parent, title, text: notices.append((title, text)))
    monkeypatch.setattr(main_window, "info", lambda parent, title, text: notices.append((title, text)))
    monkeypatch.setattr(dialogs, "confirm", lambda *args: True)
    monkeypatch.setattr(main_window, "confirm", lambda *args: True)
    monkeypatch.setattr(main_window, "set_windows_startup", lambda enabled: None)
    monkeypatch.setattr(main_window.MainWindow, "background_backup", lambda self: None)
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False))
    clocks = Clocks()

    class AnyDatetime(type):
        # Yerine konan sınıf, kodun isinstance(..., datetime) denetimlerinde gerçek datetime gibi davranır.
        def __instancecheck__(cls, value):
            return isinstance(value, datetime)

    class LocalDatetime(datetime, metaclass=AnyDatetime):
        @classmethod
        def now(cls, tz=None):
            return clocks.wall

    monkeypatch.setattr(main_window, "datetime", LocalDatetime)
    from challenge30.ui import planner_ui
    monkeypatch.setattr(planner_ui, "datetime", LocalDatetime)
    monkeypatch.setattr(planner_ui, "info", lambda parent, title, text: notices.append((title, text)))
    monkeypatch.setattr(planner_ui, "confirm", lambda *args: True)
    # Veri katmanı ve pencereler de aynı saati görür: testler gece yarısı ile gün bitişi (04:00)
    # arasında çalıştırıldığında da "bugün" her yerde aynı gündür.
    from challenge30 import database
    monkeypatch.setattr(database, "datetime", LocalDatetime)
    monkeypatch.setattr(dialogs, "datetime", LocalDatetime)
    repo = Repository(tmp_path / "desktop.sqlite3")
    window = main_window.MainWindow(repo)
    window.pulse.stop()
    window.timer = TimerEngine(repo, lambda: clocks.wall, lambda: clocks.mono)
    window.timer.recover()
    window.stats = StatsService(repo, now=lambda: clocks.wall)
    window.refresh()
    yield window, repo, clocks, notices
    window.pulse.stop()
    window.timer.pause()
    window._quitting = True
    window.pool.waitForDone(10000)
    window.tray.hide()
    qt_app.removeNativeEventFilter(window.power_filter)
    window.close()
    window.deleteLater()
    qt_app.processEvents()
    repo.close()


def sample(window, clocks, seconds):
    for _ in range(int(seconds)):
        clocks.advance(1)
        window.tick()


    fraction = seconds - int(seconds)
    if fraction:
        clocks.advance(fraction)
        window.tick()


def complete_reports(window):
    assert window.pool.waitForDone(10000)
    QApplication.processEvents()


def test_transient_checkpoint_failure_requires_retry_before_resuming_samples(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    real_record=repo.record_session;calls=0
    def fail_once(*args,**kwargs):
        nonlocal calls
        calls+=1
        if calls==1:raise OSError('Tek seferlik kayıt hatası')
        return real_record(*args,**kwargs)
    monkeypatch.setattr(repo,'record_session',fail_once)
    window.start_pause();sample(window,clocks,5)
    assert window._timer_fault and not window.pulse.isActive()
    assert window.timer.state=='paused'
    assert sum(r['seconds'] for r in repo.list_sessions())==5
    assert window.start_button.text()=='Kaydı Yeniden Dene'
    assert not window.timer_combo.isEnabled()
    clocks.advance(20)
    window.start_button.click()
    assert window.timer.state=='paused' and window.pulse.isActive()
    assert window._timer_fault is None
    window.start_button.click();sample(window,clocks,20);window.pause_timer()
    assert sum(r['seconds'] for r in repo.list_sessions())==25


def test_persistent_recording_error_blocks_switch_and_tray_resume_until_saved(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    real_record=repo.record_session
    monkeypatch.setattr(repo,'record_session',lambda *a,**k: (_ for _ in ()).throw(OSError('Kayıt yapılamıyor')))
    first=window.timer_combo.currentData();window.start_pause();sample(window,clocks,5)
    window.timer_combo.setCurrentIndex(1);window.resume_timer()
    assert window._timer_fault and not window.pulse.isActive()
    assert window.timer.challenge_id==first
    assert not next(a for a in window.tray.contextMenu().actions() if a.text()=='Devam Et').isEnabled()
    assert repo.list_sessions()==[]
    clocks.advance(30);monkeypatch.setattr(repo,'record_session',real_record)
    window.start_pause()
    assert window._timer_fault is None and window.timer.state=='paused'
    assert sum(r['seconds'] for r in repo.list_sessions())==5


def test_tray_pause_write_failure_exposes_safe_retry_without_double_count(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    window.start_pause();sample(window,clocks,2)
    real_record=repo.record_session
    monkeypatch.setattr(repo,'record_session',lambda *a,**k: (_ for _ in ()).throw(OSError('Duraklatma kaydı yazılamadı')))
    pause_action=next(action for action in window.tray.contextMenu().actions() if action.text()=='Duraklat')
    pause_action.trigger()
    assert window._timer_fault and not window.pulse.isActive()
    assert window.start_button.text()=='Kaydı Yeniden Dene'
    assert window.timer.elapsed==2 and repo.list_sessions()==[]
    assert notices[-1][0]=='Kayıt Hatası'
    clocks.advance(30);monkeypatch.setattr(repo,'record_session',real_record)
    pause_action.trigger()
    assert window._timer_fault is None and window.pulse.isActive()
    assert window.timer.state=='paused'
    assert sum(row['seconds'] for row in repo.list_sessions())==2
    pause_action.trigger()
    assert sum(row['seconds'] for row in repo.list_sessions())==2
    window.start_button.click();sample(window,clocks,1);pause_action.trigger()
    assert sum(row['seconds'] for row in repo.list_sessions())==3


def test_finish_confirmation_crossing_cutoff_closes_neither_wrong_day(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    clocks.wall=clocks.wall.replace(hour=3,minute=59,second=59)
    expected=window.workday.logical_day(clocks.wall)
    def approve_after_boundary(*args):clocks.advance(2);return True
    monkeypatch.setattr(main_window,'confirm',approve_after_boundary)
    window.finish_day()
    assert repo.closed_days()==set()
    assert repo.conn.execute('SELECT COUNT(*) FROM closure_events').fetchone()[0]==0
    assert window.workday.logical_day(clocks.wall)==expected+timedelta(days=1)
    assert notices[-1][0]=='Çalışma Günü Değişti'


@pytest.mark.parametrize('mode',[0,1,2,3])
def test_preset_report_button_and_rollover_refresh_dates(desktop,mode):
    window,repo,clocks,notices=desktop
    clocks.wall=datetime(2026,1,1,3,59,59)
    window.range_combo.setCurrentIndex(mode);window.show_page(2);complete_reports(window)
    assert pydate(window.to_date_edit.date())==datetime(2025,12,31).date()
    clocks.advance(2);window.tick();complete_reports(window)
    assert pydate(window.to_date_edit.date())==datetime(2026,1,1).date()
    # Hazır aralıklar ilk kayıt gününden önce başlamaz; burada ilk dönem henüz başlamadığı için tek gün kalır.
    assert pydate(window.from_date.date())==datetime(2026,1,1).date()
    assert window.current_report['end']==datetime(2026,1,1).date()
    clocks.advance(86400);window.refresh_stats();complete_reports(window)
    assert pydate(window.to_date_edit.date())==datetime(2026,1,2).date()
    assert notices==[]


def test_custom_range_stays_selected_when_logical_day_changes(desktop):
    window,repo,clocks,notices=desktop
    day=clocks.wall.date();window.range_combo.setCurrentIndex(4)
    window.from_date.setDate(qdate(day-timedelta(days=3)));window.to_date_edit.setDate(qdate(day))
    window.show_page(2);complete_reports(window)
    clocks.advance(86400);window.tick();complete_reports(window)
    assert pydate(window.from_date.date())==day-timedelta(days=3)
    assert pydate(window.to_date_edit.date())==day


def test_early_restart_card_uses_actual_end_without_new_period_cells(desktop,monkeypatch):
    from PySide6.QtWidgets import QLabel
    window,repo,clocks,notices=desktop
    c=repo.list_challenges()[0];start=clocks.wall.date()
    repo.restart_challenge(c['id'],start+timedelta(days=10))
    calls=[];real=window.stats.streaks
    def all_streaks(*a,**k):calls.append(1);return real(*a,**k)
    monkeypatch.setattr(window.stats,'streaks',all_streaks)
    monkeypatch.setattr(window.stats,'streak',lambda *a,**k:pytest.fail('Repeated individual calculation'))
    window.refresh()
    assert len(calls)==1
    card=window.challenge_layout.itemAt(0).widget()
    cells=[b for b in card.findChildren(QPushButton) if b.accessibleName().startswith(c['name']+' ')]
    assert len(cells)==10
    assert max(datetime.strptime(b.toolTip().split(' · ')[0],'%d.%m.%Y').date() for b in cells)==start+timedelta(days=9)
    end=start+timedelta(days=9);months=['Oca','Şub','Mar','Nis','May','Haz','Tem','Ağu','Eyl','Eki','Kas','Ara']
    texts=[l.text() for l in card.findChildren(QLabel)]
    assert any('/ 10' in text for text in texts) and f"{end.day} {months[end.month-1]} {end.year}" in texts   # dönemin gerçek sonu


def test_decimal_completion_and_real_shortfall_have_distinct_ui_states(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    day=clocks.wall.date()
    for c in repo.list_challenges():repo.archive_challenge(c['id'],day)
    cid=repo.add_challenge('Ondalık okuma','pages',.9,day)
    for _ in range(3):repo.add_entry(cid,day,.3)
    window.refresh();window.apply_report(window.stats.report(day,day))
    assert window.metrics[0].text()==window.report_metrics[1].text()=='%100'
    cell=next(b for b in window.challenge_layout.itemAt(0).widget().findChildren(QPushButton) if day.strftime('%d.%m.%Y') in b.toolTip())
    assert 'Tamamlandı' in cell.toolTip()
    repo.archive_challenge(cid,day);timer_id=repo.add_challenge('Eksik saniye','seconds',3600,day)
    repo.add_entry(timer_id,day,3599);window.refresh()
    assert window.metrics[0].text()=='%99,9'
    assert 'kalan' in window.remaining.text() and '1 sn' in window.remaining.text()
    assert percentage(99.999999)=='%99,9'


def test_unit_rollover_pauses_and_removes_ineligible_timer_selection(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    day=clocks.wall.date();cid=repo.list_challenges()[0]['id']
    repo.edit_challenge(cid,unit='pages',target=5,effective_date=day+timedelta(days=1))
    clocks.wall=clocks.wall.replace(hour=3,minute=59,second=55)+timedelta(days=1)
    window.refresh();window.start_pause();sample(window,clocks,10)
    # Birim değişince duraklayan oturum önceki güne aittir; yeni günde sayaç boş açılır.
    assert window.timer.state=='idle' and window.timer.elapsed==0
    assert sum(row['seconds'] for row in repo.list_sessions())==5
    assert window.timer_combo.findData(cid)==-1
    # Zamanlayıcı boşta: sıradaki süre hedefi seçili gelir ve yeni bir oturum başlatılabilir.
    assert window.timer_combo.currentIndex()==0 and window.timer_combo.currentData()!=cid
    assert window.start_button.text()=='Başlat · '+window.timer_combo.currentText()
    assert repo.progress(cid,day)==5 and repo.progress(cid,day+timedelta(days=1))==0


def test_daily_backup_status_describes_snapshot_without_claiming_latest_work(desktop):
    window,repo,clocks,notices=desktop
    window.run_task(lambda:None,'Otomatik Yedek',True);complete_reports(window)
    assert 'güncel' not in window.backup_status.text()
    assert 'Sonraki çalışmalar' in window.backup_status.text()


@pytest.mark.parametrize('state', ['empty', 'zero', 'complete', 'future'])
def test_percentage_chart_keeps_full_scale_during_range_and_zoom_changes(desktop, state):
    window, repo, clocks, notices = desktop
    day = WorkdayService(repo).logical_day(clocks.wall)
    if state == 'empty':
        for c in repo.list_challenges():repo.archive_challenge(c['id'], day)
    elif state == 'complete':
        for c in repo.list_challenges():repo.add_entry(c['id'], day, c['target'] * 2)
    elif state == 'future':day += timedelta(days=1)
    report = window.stats.report(day, day)
    window.apply_report(report)
    view = window.plot.getViewBox()
    assert view.viewRange()[1] == pytest.approx([0, 100])
    assert window.plot.getAxis('left').tickStrings([-25, 0, 25, 50, 75, 100, 125], 1, 25) == [
        '', '%0', '%25', '%50', '%75', '%100', '']
    assert window.plot.getAxis('bottom')._tickLevels[0][0][1] == day.strftime('%d.%m.%Y')
    view.scaleBy((.4, .3))
    view.translateBy(y=500)
    assert view.viewRange()[1] == pytest.approx([0, 100])
    window.chart_click(type('DoubleClick', (), {'double': lambda self: True})())
    assert view.viewRange()[1] == pytest.approx([0, 100])
    assert view.viewRange()[0] == pytest.approx([-.35, .35])
    if state in ('empty', 'future'):assert report['completion'] is None
    if state == 'complete':assert report['completion'] == 100
    assert notices == []


def test_dashboard_chart_and_report_show_the_same_persisted_completion(desktop):
    window, repo, clocks, notices = desktop
    day = WorkdayService(repo).logical_day(clocks.wall)
    first = repo.list_challenges()[0]
    repo.add_entry(first['id'], day, first['target'] * .5)
    window.refresh()
    report = window.stats.report(day, day)
    window.apply_report(report)
    assert window.metrics[0].text() == window.report_metrics[1].text() == '%12,5'
    assert window.eligible_label.text() == '0 / 4 günlük hedef tamamlandı'
    assert window.metrics[1].text() == window.report_metrics[0].text() == '02:00:00'
    assert window.report_table.item(0, 3).text() == '%50'
    assert window.report_table.item(0, 1).textAlignment() & Qt.AlignmentFlag.AlignRight
    assert window.report_table.item(0, 0).textAlignment() & Qt.AlignmentFlag.AlignLeft
    assert '%12,5' in window.heat_layout.itemAt(0).widget().toolTip()
    assert notices == []


def test_percentage_axis_actually_draws_zero_and_hundred_with_grid_enabled(desktop, qt_app):
    from PySide6.QtGui import QPixmap, QPainter
    window, repo, clocks, notices = desktop
    window.show();window.stack.setCurrentIndex(2);qt_app.processEvents()
    window.grab()
    canvas = QPixmap(1500,1000);painter=QPainter(canvas)
    try:
        specs=window.plot.getAxis('left').generateDrawSpecs(painter)
        assert {text for rect, flags, text in specs[2]} == {'%0','%25','%50','%75','%100'}
    finally:painter.end()
    assert notices == []


@pytest.mark.parametrize('bounds',[(-.35,.35),(-.00001,.00001),(0,1e12)])
def test_calendar_axis_never_adds_measurement_scale(desktop,qt_app,bounds):
    window,repo,clocks,notices=desktop
    window.range_combo.setCurrentIndex(0)          # tek günlük rapor: ilk işaret bugündür
    window.show_page(2);complete_reports(window);window.show();qt_app.processEvents()
    window.plot.setXRange(*bounds,padding=0);qt_app.processEvents()
    axis=window.plot.getAxis('bottom')
    assert axis.autoSIPrefixScale==1
    assert axis.label.toPlainText().strip()=='Çalışma günü'
    assert axis._tickLevels[0][0][1]==clocks.wall.strftime('%d.%m.%Y')
    assert notices==[]


def test_rapid_page_switches_keep_current_chart_frame(desktop,qt_app):
    from challenge30.ui.theme import STYLE
    window,repo,clocks,notices=desktop
    window.setStyleSheet(STYLE);window.show();window.show_page(2)
    complete_reports(window);qt_app.processEvents()
    def chart_frame():
        rect=QRect(window.plot.mapTo(window,QPoint(0,0)),window.plot.size())
        return window.grab().toImage().copy(rect)
    baseline=chart_frame()
    for index in (1,2,4,2,0,1,2):window.show_page(index)
    complete_reports(window);qt_app.processEvents()
    assert window.stack.graphicsEffect() is None
    assert window.stack.currentIndex()==2
    assert not window.stack.widget(1).isVisible()
    assert chart_frame()==baseline
    assert notices==[]


def test_history_load_failure_cannot_modify_previous_filter_rows(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    cid=repo.list_challenges()[0]['id']
    sid=repo.record_session(cid,clocks.wall,clocks.wall+timedelta(seconds=60),60)
    window.apply_history(main_window.grouped_sessions(repo.list_sessions()))
    window.history_table.selectRow(0)
    original_run=main_window.HistoryTask.run
    def fail(task):task.signals.done.emit(task.generation,None,'Geçici okuma hatası')
    monkeypatch.setattr(main_window.HistoryTask,'run',fail)
    window.history_start.setDate(qdate(clocks.wall.date()+timedelta(days=1)))
    window.history_end.setDate(qdate(clocks.wall.date()+timedelta(days=1)))
    window.refresh_history();complete_reports(window)
    assert not window.history_table.isEnabled()
    assert window.selected_session() is None
    window.delete_session()
    assert repo.list_sessions()[0]['id']==sid
    assert 'Filtrele' in window.history_status.text()
    monkeypatch.setattr(main_window.HistoryTask,'run',original_run)
    window.refresh_history();complete_reports(window)
    assert window.history_table.isEnabled()
    assert window.history_table.rowCount()==0


def test_invalid_history_filter_cannot_modify_previous_rows(desktop):
    window,repo,clocks,notices=desktop
    cid=repo.list_challenges()[0]['id']
    sid=repo.record_session(cid,clocks.wall,clocks.wall+timedelta(seconds=60),60)
    window.apply_history(main_window.grouped_sessions(repo.list_sessions()))
    window.history_table.selectRow(0)
    window.history_start.setDate(qdate(clocks.wall.date()+timedelta(days=1)))
    window.history_end.setDate(qdate(clocks.wall.date()))
    window.refresh_history();window.delete_session()
    assert window.selected_session() is None and not window.history_table.isEnabled()
    assert repo.list_sessions()[0]['id']==sid
    assert notices[-1][0]=='Geçersiz Aralık'


@pytest.mark.parametrize('unit,target,value',[
    ('pages',.0001,.0001),('items',.0001,.0001),('seconds',.006,.0001),
    ('pages',1000000,1000000),
])
def test_manual_input_can_record_valid_goal_precisely(desktop,unit,target,value):
    window,repo,clocks,notices=desktop
    day=clocks.wall.date();cid=repo.add_challenge('Hassas hedef',unit,target,day)
    dialog=DayDialog(repo,repo.get_challenge(cid),day,window)
    dialog.value.setValue(value);dialog.add_entry()
    assert repo.progress(cid,day)==pytest.approx(target)
    assert window.stats.day(day)['details'][-1]['completion']==100
    assert notices==[]


@pytest.mark.parametrize('action',['accept','reject','close'])
def test_unsaved_day_note_requires_explicit_discard(desktop,monkeypatch,action):
    window,repo,clocks,notices=desktop
    challenge=repo.list_challenges()[0];day=clocks.wall.date()
    dialog=DayDialog(repo,challenge,day,window);dialog.show()
    dialog.notes.setPlainText('Kaybolmaması gereken not')
    monkeypatch.setattr(dialogs,'confirm',lambda *a:False)
    getattr(dialog,action)()
    assert dialog.isVisible()
    assert repo.get_note(challenge['id'],day)==''
    dialog.store_note();getattr(dialog,action)()
    assert not dialog.isVisible()
    assert repo.get_note(challenge['id'],day)=='Kaybolmaması gereken not'


def test_day_note_can_be_discarded_explicitly(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    challenge=repo.list_challenges()[0];day=clocks.wall.date()
    dialog=DayDialog(repo,challenge,day,window);dialog.show()
    dialog.notes.setPlainText('Vazgeçilen taslak')
    approved=[]
    monkeypatch.setattr(dialogs,'confirm',lambda *args:approved.append(args[1]) or True)
    dialog.reject()
    assert not dialog.isVisible() and approved==['Kaydedilmemiş Gün Notu']
    assert repo.get_note(challenge['id'],day)==''


def test_all_pages_and_yearly_heatmap_fit_minimum_width_without_sideways_scroll(desktop, qt_app):
    from challenge30.ui.theme import STYLE
    window, repo, clocks, notices = desktop
    window.setStyleSheet(STYLE);window.resize(1120,740);window.show()
    for index in range(7):
        window.show_page(index)
        if index==2:
            window.range_combo.setCurrentIndex(3);window.set_range();window.refresh_stats()
        complete_reports(window);qt_app.processEvents()
        assert window.stack.currentWidget().horizontalScrollBar().maximum()==0, f'screen {index}'
    assert notices==[]


def test_turkish_formatting_preserves_tiny_nonzero_work_and_full_timestamps():
    assert percentage(None) == '—'
    assert percentage(.01) == '<%0,1'
    assert percentage(37.25) == '%37,2'
    assert percentage(150) == '%100'
    assert duration(.25) == amount(.25, 'seconds') == '<1 sn'
    assert amount(61, 'seconds') == '1 dk 1 sn'
    assert amount(2.5, 'pages') == '2,5 sayfa'
    assert main_window.MainWindow.timestamp('2026-10-08T12:34:56') == '08.10.2026 12:34:56'


def test_goal_dialog_uses_unambiguous_weekdays_and_compact_exact_numbers(desktop):
    window, repo, clocks, notices=desktop
    dialog=ChallengeDialog(repo,window,repo.list_challenges()[0])
    assert [cb.text() for cb in dialog.weekdays]==['Pzt','Sal','Çar','Per','Cum','Cmt','Paz']
    assert dialog.target.text()=='240 dk'
    dialog.target.setValue(2.5)
    assert dialog.target.text()=='2,5 dk'
    dialog.target.setValue(.01666667)
    assert dialog.target.text()=='0,01666667 dk'
    assert dialog.target.value()==pytest.approx(.01666667)


def test_note_only_session_correction_preserves_exact_fractional_duration(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    cid = repo.list_challenges()[0]['id']
    sid = repo.record_session(cid, clocks.wall, clocks.wall + timedelta(seconds=.125), .125)
    window.apply_history(main_window.grouped_sessions(repo.list_sessions()))
    window.history_table.selectRow(0)
    def edit_dialog(dialog):
        dialog.findChild(QLineEdit).setText('Türkçe düzeltilmiş not')
        next(b for b in dialog.findChildren(QPushButton) if b.text() == 'Kaydet').click()
        return dialog.result()
    monkeypatch.setattr(QDialog, 'exec', edit_dialog)
    window.correct_session()
    session = next(r for r in repo.list_sessions() if r['id'] == sid)
    assert session['seconds'] == .125
    assert session['note'] == 'Türkçe düzeltilmiş not'
    assert notices == []


def legacy_sessions(repo, clocks, amounts):
    """Keep legacy rows that current recording deliberately does not create."""
    cid=repo.list_challenges()[0]['id'];day=WorkdayService(repo).logical_day(clocks.wall)
    ids=[]
    with repo.transaction():
        for index,seconds in enumerate(amounts):
            ident=f'legacy-{index}';start=clocks.wall+timedelta(seconds=index)
            repo.conn.execute('INSERT INTO sessions(id,challenge_id,start,end,seconds,note,created_at) VALUES(?,?,?,?,?,?,?)',
                              (ident,cid,start.isoformat(),(start+timedelta(seconds=seconds)).isoformat(),seconds,'Eski not',start.isoformat()))
            repo.conn.execute('INSERT INTO session_allocations(session_id,work_date,amount) VALUES(?,?,?)',(ident,day.isoformat(),seconds))
            ids.append(ident)
    return ids,day


@pytest.mark.parametrize('amounts',[(0,),(0,0),(0,.125)])
def test_legacy_zero_segment_note_edit_preserves_durations_and_allocations(desktop,monkeypatch,amounts):
    window,repo,clocks,notices=desktop
    ids,day=legacy_sessions(repo,clocks,amounts)
    before=[tuple(r) for r in repo.conn.execute('SELECT * FROM session_allocations ORDER BY session_id,work_date')]
    window.apply_history(main_window.grouped_sessions(repo.list_sessions()));window.history_table.selectRow(0)
    def edit_dialog(dialog):
        dialog.findChild(QLineEdit).setText('Eski sıfır kayıt · Türkçe not')
        next(b for b in dialog.findChildren(QPushButton) if b.text()=='Kaydet').click()
        return dialog.result()
    monkeypatch.setattr(QDialog,'exec',edit_dialog);window.correct_session()
    rows={row['id']:row for row in repo.list_sessions()}
    assert [rows[ident]['seconds'] for ident in ids]==list(amounts)
    assert all(rows[ident]['note']=='Eski sıfır kayıt · Türkçe not' for ident in ids)
    assert [tuple(r) for r in repo.conn.execute('SELECT * FROM session_allocations ORDER BY session_id,work_date')]==before
    assert notices==[]


@pytest.mark.parametrize('count',[1,2])
def test_legacy_zero_duration_correction_avoids_ambiguous_group_distribution(desktop,monkeypatch,count):
    window,repo,clocks,notices=desktop
    ids,day=legacy_sessions(repo,clocks,[0]*count)
    window.apply_history(main_window.grouped_sessions(repo.list_sessions()));window.history_table.selectRow(0)
    def edit_dialog(dialog):
        dialog.findChild(QDoubleSpinBox).setValue(.5)
        dialog.findChild(QLineEdit).setText('Düzeltilmiş not')
        next(b for b in dialog.findChildren(QPushButton) if b.text()=='Kaydet').click()
        return dialog.result()
    monkeypatch.setattr(QDialog,'exec',edit_dialog);window.correct_session()
    rows={row['id']:row for row in repo.list_sessions()}
    if count==1:
        assert rows[ids[0]]['seconds']==30
        assert rows[ids[0]]['note']=='Düzeltilmiş not'
        assert repo.progress(rows[ids[0]]['challenge_id'],day)==30
        assert notices==[]
    else:
        assert all(rows[ident]['seconds']==0 and rows[ident]['note']=='Eski not' for ident in ids)
        assert notices[-1][0]=='Düzeltilemedi'
        assert 'çok parçalı' in notices[-1][1]


def test_legacy_zero_note_edit_respects_closed_day(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    ids,day=legacy_sessions(repo,clocks,[0,0])
    closed=WorkdayService(repo).close_day(clocks.wall)
    window.apply_history(main_window.grouped_sessions(repo.list_sessions()));window.history_table.selectRow(0)
    def edit_dialog(dialog):
        dialog.findChild(QLineEdit).setText('Kapalı gün değişikliği')
        next(b for b in dialog.findChildren(QPushButton) if b.text()=='Kaydet').click()
        return dialog.result()
    monkeypatch.setattr(QDialog,'exec',edit_dialog)
    asked=[]
    monkeypatch.setattr(main_window,'confirm',lambda parent,title,text:asked.append(title) or False)
    window.correct_session()
    # Kapalı gün: önce yeniden açma sorulur; reddedilirse hiçbir şey değişmez.
    assert all(row['seconds']==0 and row['note']=='Eski not' for row in repo.list_sessions())
    if closed in repo.session_days(ids):
        assert asked==['Gün Kapalı'] and closed in repo.closed_days()
        monkeypatch.setattr(main_window,'confirm',lambda *args:True)
        window.correct_session()
        assert closed not in repo.closed_days()
        assert all(row['note']=='Kapalı gün değişikliği' for row in repo.list_sessions())
    else:
        assert notices[-1][0]=='Düzeltilemedi' and 'kapalı' in notices[-1][1].lower()


def test_restore_updates_all_visible_preferences_and_keeps_rescue_copy(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    saved_dir = str(repo.path.parent / 'Türkçe yedek')
    repo.set_setting('cutoff', '06:15')
    repo.set_setting('target_notifications', False)
    repo.set_setting('end_notifications', False)
    repo.set_setting('backup_directory', saved_dir)
    backup = window.backups.manual_backup(repo.path.parent / 'test-restore.sqlite3')
    repo.set_setting('cutoff', '04:00')
    repo.set_setting('target_notifications', True)
    repo.set_setting('end_notifications', True)
    window.reload_preferences()
    monkeypatch.setattr(main_window.QFileDialog, 'getOpenFileName', lambda *args: (str(backup), ''))
    window.restore_backup()
    assert window.cutoff.time() == QTime(6, 15)
    assert not window.autostart.isChecked()
    assert not window.target_notify.isChecked()
    assert not window.end_notify.isChecked()
    assert window.backup_dir.text() == saved_dir
    assert list(window.backups.directory.glob('kurtarma-*.sqlite3'))
    assert len(repo.list_challenges()) == 4
    assert notices[-1][0] == 'Geri Yüklendi'


@pytest.mark.parametrize('startup',[False,True])
def test_restore_reconciles_windows_startup_preference(desktop,monkeypatch,startup):
    window,repo,clocks,notices=desktop
    repo.set_setting('startup',startup)
    backup=window.backups.manual_backup(repo.path.parent/'restore-startup.sqlite3')
    repo.set_setting('startup',not startup);window.reload_preferences()
    applied=[];monkeypatch.setattr(main_window,'set_windows_startup',applied.append)
    monkeypatch.setattr(main_window.QFileDialog,'getOpenFileName',lambda *args:(str(backup),''))
    window.restore_backup()
    assert window.autostart.isChecked()==startup
    assert repo.get_setting('startup')==startup
    assert applied==[startup]
    assert notices[-1][0]=='Geri Yüklendi'


def test_restore_success_is_distinct_from_windows_startup_failure(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    repo.set_setting('startup',True)
    backup=window.backups.manual_backup(repo.path.parent/'restore-startup-failure.sqlite3')
    repo.set_setting('startup',False)
    def fail(enabled):raise OSError('Windows ayarı yazılamıyor')
    monkeypatch.setattr(main_window,'set_windows_startup',fail)
    monkeypatch.setattr(main_window.QFileDialog,'getOpenFileName',lambda *args:(str(backup),''))
    window.restore_backup()
    assert repo.get_setting('startup') is True
    assert window.autostart.isChecked()
    assert len(repo.list_challenges())==4
    assert [title for title,text in notices]==['Geri Yüklendi','Başlangıç Ayarı Uygulanamadı']
    assert 'Veriler geri yüklendi' in notices[-1][1]


@pytest.mark.parametrize('scenario',['empty','expired','future','archived','rest'])
def test_dashboard_only_describes_active_rest_goals_as_rest_day(desktop,scenario):
    window,repo,clocks,notices=desktop
    day=WorkdayService(repo).logical_day(clocks.wall)
    for challenge in repo.list_challenges():repo.archive_challenge(challenge['id'])
    if scenario=='empty':
        with repo.transaction():
            for table in ('daily_goals','goal_versions','challenge_archives','periods','challenges'):
                repo.conn.execute(f'DELETE FROM {table}')
    elif scenario=='expired':repo.add_challenge('Eski dönem','seconds',60,day-timedelta(days=40))
    elif scenario=='future':repo.add_challenge('Gelecek dönem','seconds',60,day+timedelta(days=3))
    elif scenario=='rest':repo.add_challenge('Dinlenme hedefi','seconds',60,day,weekdays=[(day.weekday()+1)%7])
    window.refresh()
    assert window.eligible_label.text()==('Bugün dinlenme zamanı' if scenario=='rest' else 'Bugün aktif hedef yok')


@pytest.mark.parametrize('action,title',[('manual_backup','Yedek Kaydedilemedi'),('export_csv','CSV Kaydedilemedi')])
def test_backup_and_export_report_timer_save_failure_without_starting_task(desktop,monkeypatch,action,title):
    window,repo,clocks,notices=desktop
    window.start_pause();clocks.advance(4)
    destination=repo.path.parent/'failed-output.sqlite3'
    monkeypatch.setattr(main_window.QFileDialog,'getSaveFileName',lambda *args:(str(destination),''))
    real_record=repo.record_session
    def fail(*args,**kwargs):raise OSError('Çalışma kaydı yazılamıyor')
    monkeypatch.setattr(repo,'record_session',fail)
    getattr(window,action)()
    assert window._tasks==[]
    assert not destination.exists()
    assert notices[-1]==(title,'Çalışma kaydı yazılamıyor')
    monkeypatch.setattr(repo,'record_session',real_record)
    window.timer.pause()
    assert sum(row['seconds'] for row in repo.list_sessions())==4


def test_default_dashboard_and_all_pages_construct_from_persisted_data(desktop):
    window, repo, clocks, notices = desktop
    assert [c["name"] for c in repo.list_challenges()] == [
        "Trading", "Kodlama", "İngilizce", "Kitap Okuma"
    ]
    assert window.stack.count() == 7
    assert window.timer_combo.count() == 4
    assert window.challenge_layout.count() == 4
    cells = [b for b in window.challenge_layout.itemAt(0).widget().findChildren(QPushButton)
             if "Trading " in b.accessibleName()]
    assert len(cells) == 30
    for index in range(7):
        window.show_page(index)
        assert window.stack.currentIndex() == index
        assert window.nav_group.button({2: 5, 3: 4}.get(index, index)).isChecked()
    complete_reports(window)
    assert notices == []


def test_start_pause_resume_switch_and_stop_ui_callbacks(desktop):
    window, repo, clocks, notices = desktop
    first = window.timer_combo.currentData()
    window.timer_note.setText("Odak notu")
    window.start_button.click()
    assert window.timer.state == "running"
    sample(window, clocks, 7)
    window.timer_combo.setCurrentIndex(1)
    second = window.timer_combo.currentData()
    assert second != first and window.timer.challenge_id == second
    day = WorkdayService(repo).logical_day(clocks.wall)
    assert repo.progress(first, day) == 7
    sample(window, clocks, 2.5)
    window.start_button.click()
    assert window.timer.state == "paused"
    assert repo.progress(second, day) == 2.5
    clocks.advance(600)
    window.start_button.click()
    sample(window, clocks, 1)
    window.stop_button.click()
    assert repo.progress(second, day) == 3.5
    assert window.timer.state == "idle"
    assert not window.stop_button.isEnabled()
    assert notices == []


def test_tray_actions_are_turkish_and_control_actual_timer(desktop):
    window, repo, clocks, notices = desktop
    actions = window.tray.contextMenu().actions()
    assert [a.text() for a in actions] == [
        "Uygulamayı Aç", "Duraklat", "Devam Et", "Tamamen Kapat"
    ]
    window.start_pause()
    sample(window, clocks, 3)
    actions[1].trigger()
    assert window.timer.state == "paused"
    clocks.advance(1000)
    actions[2].trigger()
    assert window.timer.state == "running"
    sample(window, clocks, 2)
    actions[0].trigger()
    assert window.isVisible()
    actions[3].trigger()
    assert window._quitting
    assert window.timer.state == "paused"
    assert sum(s["seconds"] for s in repo.list_sessions()) == 5
    assert not window.pulse.isActive()
    assert notices == []


def test_close_button_hides_to_tray_and_keeps_active_timer(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    window.show()
    window.start_pause()
    sample(window, clocks, 2)
    window.close()
    assert not window.isVisible()
    assert window.timer.state == "running"
    assert not window._quitting
    sample(window, clocks, 3)
    assert sum(s["seconds"] for s in repo.list_sessions()) == 5


@pytest.mark.parametrize('action',['close','quit_app'])
def test_failed_final_save_keeps_application_open_until_retry(desktop,monkeypatch,action):
    window,repo,clocks,notices=desktop
    window.show();window.start_pause();sample(window,clocks,2)
    original_record=repo.record_session
    monkeypatch.setattr(repo,'record_session',lambda *a,**k: (_ for _ in ()).throw(OSError('Geçici kayıt hatası')))
    getattr(window,action)()
    assert window.isVisible() and not window._quitting
    assert window._timer_fault and not window.pulse.isActive()
    assert window.timer.elapsed==2 and repo.list_sessions()==[]
    assert notices[-1][0]=='Kapatılamadı'
    monkeypatch.setattr(repo,'record_session',original_record)
    getattr(window,action)()
    assert window._quitting and not window.isVisible()
    assert sum(row['seconds'] for row in repo.list_sessions())==2


def test_tray_start_restores_interrupted_timer_as_paused(desktop, qt_app, monkeypatch):
    window, repo, clocks, notices = desktop
    window.start_pause()
    sample(window, clocks, 5)
    original_id = window.timer.challenge_id
    window.pulse.stop()  # The previous process is no longer sampling after interruption.
    delayed=[]
    monkeypatch.setattr(main_window.QTimer,'singleShot',lambda milliseconds,callback:delayed.append(callback))
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    startup = main_window.MainWindow(repo, tray_start=True)
    startup.pulse.stop()
    try:
        assert not startup.isVisible()
        assert startup.timer.state == "paused"
        assert startup.timer.challenge_id == original_id
        assert startup.timer.elapsed == 5
        assert repo.load_timer_state()["state"] == "paused"
        # Deliver deferred startup notices deterministically, separately from the
        # real timer-loop and native-process checks.
        for callback in delayed:callback()
        assert notices[-1][0] == "Oturum Kurtarıldı"
    finally:
        qt_app.removeNativeEventFilter(startup.power_filter)
        startup._quitting = True
        startup.tray.hide()
        startup.close()
        startup.deleteLater()


def test_new_challenge_dialog_saves_units_schedule_and_selected_start(desktop):
    window, repo, clocks, notices = desktop
    start = clocks.wall.date() - timedelta(days=3)
    dialog = ChallengeDialog(repo, window)
    dialog.name.setText("Türkçe kitap")
    dialog.unit.setCurrentIndex(dialog.unit.findData("pages"))
    dialog.target.setValue(12)
    dialog.start.setDate(qdate(start))
    for i, checkbox in enumerate(dialog.weekdays):
        checkbox.setChecked(i < 5)
    dialog.save()
    assert dialog.result() == QDialog.DialogCode.Accepted
    challenge = next(c for c in repo.list_challenges() if c["name"] == "Türkçe kitap")
    assert challenge["unit"] == "pages" and challenge["target"] == 12
    period = repo.periods(challenge["id"])[0]
    assert period["start_date"] == start.isoformat()
    assert period["weekdays"] == list(range(5))
    assert (datetime.fromisoformat(period["end_date"]).date() - start).days == 29
    window.refresh()
    assert window.challenge_layout.count() == 5
    assert window.timer_combo.count() == 4
    assert notices == []


def test_invalid_empty_challenge_name_is_rejected_with_turkish_message(desktop):
    window, repo, clocks, notices = desktop
    dialog = ChallengeDialog(repo, window)
    dialog.save()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert len(repo.list_challenges()) == 4
    assert notices[-1] == ("Kaydedilemedi", "Lütfen bir hedef adı girin.")


def test_challenge_edit_preserves_full_stored_name_custom_color_and_exact_target(desktop):
    window, repo, clocks, notices = desktop
    day = clocks.wall.date()
    original_name = "Türkçe hedef " + "ğ" * 82
    ident = repo.add_challenge(original_name, "seconds", 1, day, color="#127c99")
    dialog = ChallengeDialog(repo, window, repo.get_challenge(ident))
    dialog.save()
    updated = repo.get_challenge(ident)
    assert updated["name"] == original_name
    assert updated["color"] == "#127c99"
    assert updated["target"] == 1
    assert repo.day_goal(ident, day)["target"] == 1
    assert notices == []


def test_metadata_only_dialog_edit_preserves_date_specific_future_goals(desktop):
    window, repo, clocks, notices = desktop
    day = clocks.wall.date()
    ident = repo.add_challenge("Haftalık okuma", "pages", 10, day, [0, 1, 2, 3, 4])
    repo.edit_challenge(ident, target=20, weekdays=[1, 3], effective_date=day + timedelta(days=7))
    before = [repo.day_goal(ident, day + timedelta(days=n)) for n in range(30)]
    dialog = ChallengeDialog(repo, window, repo.get_challenge(ident))
    dialog.name.setText("Türkçe okuma hedefim")
    dialog.save()
    assert repo.get_challenge(ident)["name"] == "Türkçe okuma hedefim"
    assert [repo.day_goal(ident, day + timedelta(days=n)) for n in range(30)] == before
    assert notices == []


def test_edit_dialog_preserves_large_existing_target(desktop):
    window, repo, clocks, notices = desktop
    day = clocks.wall.date()
    ident = repo.add_challenge("Büyük hedef", "items", 123456.78, day)
    dialog = ChallengeDialog(repo, window, repo.get_challenge(ident))
    dialog.save()
    assert repo.get_challenge(ident)["target"] == 123456.78
    assert notices == []


def test_manual_minutes_notes_and_deletion_use_persisted_records(desktop):
    window, repo, clocks, notices = desktop
    challenge = repo.list_challenges()[0]
    day = WorkdayService(repo).logical_day(clocks.wall)
    dialog = DayDialog(repo, challenge, day, window)
    dialog.value.setValue(2.5)
    dialog.entry_note.setText("Manuel çalışma")
    dialog.add_entry()
    assert dialog.changed and repo.progress(challenge["id"], day) == 150
    assert repo.entries(challenge["id"], day)[0]["note"] == "Manuel çalışma"
    dialog.notes.setPlainText("Türkçe günlük notu: ğüşiöç")
    dialog.store_note()
    assert repo.get_note(challenge["id"], day) == "Türkçe günlük notu: ğüşiöç"
    window.refresh()
    assert window.stats.day(day)["actual_seconds"] == 150
    dialog.table.selectRow(0)
    dialog.delete()
    assert repo.entries(challenge["id"], day) == []
    assert repo.progress(challenge["id"], day) == 0


def test_historical_manual_dialog_uses_day_goal_unit_after_unit_change(desktop):
    window, repo, clocks, notices = desktop
    day = clocks.wall.date()
    ident = repo.add_challenge("Birim değişikliği", "seconds", 60, day)
    repo.edit_challenge(ident, unit="pages", target=10, effective_date=day + timedelta(days=1))
    challenge = repo.get_challenge(ident)
    dialog = DayDialog(repo, challenge, day, window)
    assert dialog.value.suffix() == " dk"
    dialog.value.setValue(2)
    dialog.add_entry()
    assert repo.progress(ident, day) == 120
    assert repo.entries(ident, day)[0]["unit"] == "seconds"


def test_day_dialog_disables_progress_controls_outside_active_period(desktop):
    window, repo, clocks, notices = desktop
    ident = repo.add_challenge("Yeni hedef", "check", 1, clocks.wall.date())
    dialog = DayDialog(repo, repo.get_challenge(ident), clocks.wall.date() - timedelta(days=1), window)
    assert not dialog.add.isEnabled()
    assert not dialog.completed_checkbox.isEnabled()
    assert repo.entries(ident, dialog.day) == []
    assert notices == []


def test_check_day_summary_uses_completion_state_instead_of_repeated_target(desktop):
    window, repo, clocks, notices = desktop
    day = clocks.wall.date()
    ident = repo.add_challenge("Günlük yürüyüş", "check", 1, day)
    dialog = DayDialog(repo, repo.get_challenge(ident), day, window)
    assert dialog.summary.text() == "Bekliyor · Günlük tamamlama hedefi"
    dialog.completed_checkbox.click()
    assert dialog.summary.text() == "Tamamlandı · Günlük tamamlama hedefi"
    assert notices == []


def test_finish_day_pauses_flushes_closes_and_reopen_allows_correction(desktop):
    window, repo, clocks, notices = desktop
    challenge = repo.list_challenges()[0]
    day = WorkdayService(repo).logical_day(clocks.wall)
    window.start_pause()
    sample(window, clocks, 3)
    window.finish_day()
    assert window.timer.state == "idle" and window.timer.elapsed == 0
    assert repo.progress(challenge["id"], day) == 3
    assert day in repo.closed_days()
    assert WorkdayService(repo).logical_day(clocks.wall) == day + timedelta(days=1)
    assert notices[-1][0] == "Gün Tamamlandı"
    detail = DayDialog(repo, challenge, day, window)
    assert not detail.add.isEnabled()
    detail.reopen_day()
    assert day not in repo.closed_days() and detail.add.isEnabled()
    detail.value.setValue(1)
    detail.add_entry()
    assert repo.progress(challenge["id"], day) == 63
    assert WorkdayService(repo).logical_day(clocks.wall) == day + timedelta(days=1)


def test_every_statistics_filter_and_custom_range_query_persisted_data(desktop):
    window, repo, clocks, notices = desktop
    day = WorkdayService(repo).logical_day(clocks.wall)
    challenge = repo.list_challenges()[0]
    repo.add_entry(challenge["id"], day, 90)
    window.show_page(2)
    first = window.stats.first_day()
    assert first is not None and first <= day
    starts = [max(start, first) for start in
              (day, day - timedelta(days=day.weekday()), day.replace(day=1), day.replace(month=1, day=1))]
    for index, start in enumerate(starts):
        window.range_combo.setCurrentIndex(index)
        window.set_range()
        window.refresh_stats()
        complete_reports(window)
        assert pydate(window.from_date.date()) == start
        assert pydate(window.to_date_edit.date()) == day
        assert window.current_report["total_seconds"] == 90
        assert len(window.current_report["daily"]) == (day - start).days + 1
        assert window.heat_layout.count() == (day - start).days + 1
    window.range_combo.setCurrentIndex(4)
    window.from_date.setDate(qdate(day - timedelta(days=3)))
    window.to_date_edit.setDate(qdate(day))
    window.refresh_stats()
    complete_reports(window)
    assert len(window.current_report["daily"]) == 4
    assert window.from_date.isEnabled() and window.to_date_edit.isEnabled()
    assert "{'" not in window.weekday_label.text()
    assert notices == []


def test_invalid_statistics_range_preserves_previous_report(desktop):
    window, repo, clocks, notices = desktop
    window.show_page(2)
    complete_reports(window)
    previous = window.current_report
    day = WorkdayService(repo).logical_day(clocks.wall)
    window.range_combo.setCurrentIndex(4)
    window.from_date.setDate(qdate(day + timedelta(days=1)))
    window.to_date_edit.setDate(qdate(day))
    window.refresh_stats()
    assert notices[-1][0] == "Geçersiz Aralık"
    assert window.current_report is previous


def test_history_groups_checkpoint_segments_and_filters_by_workday(desktop):
    window, repo, clocks, notices = desktop
    day = WorkdayService(repo).logical_day(clocks.wall)
    window.start_pause()
    sample(window, clocks, 12)
    window.stop_timer()
    assert len(repo.list_sessions()) == 3
    window.history_start.setDate(qdate(day))
    window.history_end.setDate(qdate(day))
    window.show_page(3)
    complete_reports(window)
    assert window.history_table.rowCount() == 1
    assert window.history_rows[0]["seconds"] == 12
    window.history_start.setDate(qdate(day - timedelta(days=2)))
    window.history_end.setDate(qdate(day - timedelta(days=1)))
    window.refresh_history()
    complete_reports(window)
    assert window.history_table.rowCount() == 0


def test_empty_dataset_remains_usable_and_does_not_start_timer(desktop):
    window, repo, clocks, notices = desktop
    for challenge in repo.list_challenges():
        repo.archive_challenge(challenge["id"])
    window.refresh()
    assert window.timer_combo.count() == 0
    assert window.challenge_layout.count() == 1
    window.start_pause()
    assert window.timer.state == "idle"
    assert notices[-1][0] == "Zamanlayıcı"
    for index in [1, 2, 3, 4, 0]:
        window.show_page(index)


def test_settings_save_pauses_work_and_persists_preferences(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    startup_values = []
    monkeypatch.setattr(main_window, "set_windows_startup", startup_values.append)
    window.start_pause()
    sample(window, clocks, 2)
    window.cutoff.setTime(QTime(5, 30))
    window.autostart.setChecked(False)
    window.target_notify.setChecked(False)
    window.end_notify.setChecked(False)
    window.backup_dir.setText(str(repo.path.parent / "özel-yedekler"))
    window.save_settings()
    assert window.timer.state == "paused"
    assert sum(s["seconds"] for s in repo.list_sessions()) == 2
    assert repo.get_setting("cutoff") == "05:30"
    assert repo.get_setting("target_notifications") is False
    assert repo.get_setting("end_notifications") is False
    assert repo.get_setting("startup") is False
    assert startup_values == [False]
    assert notices[-1][0] == "Ayarlar Kaydedildi"


def test_settings_write_failure_does_not_apply_windows_preference(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    original_setting=repo.set_setting;applied=[]
    def fail(key,value):
        if key=='target_notifications':raise OSError('Ayar yazılamadı')
        original_setting(key,value)
    monkeypatch.setattr(repo,'set_setting',fail)
    monkeypatch.setattr(main_window,'set_windows_startup',applied.append)
    window.autostart.setChecked(True);window.cutoff.setTime(QTime(5,30));window.save_settings()
    assert applied==[]
    assert repo.get_setting('startup') is False and repo.get_setting('cutoff')=='04:00'
    assert notices[-1][0]=='Kaydedilemedi'


def test_windows_preference_failure_rolls_back_settings(desktop,monkeypatch):
    window,repo,clocks,notices=desktop
    monkeypatch.setattr(main_window,'set_windows_startup',lambda *a: (_ for _ in ()).throw(OSError('Windows ayarı uygulanamadı')))
    window.autostart.setChecked(True);window.cutoff.setTime(QTime(5,30));window.save_settings()
    assert repo.get_setting('startup') is False and repo.get_setting('cutoff')=='04:00'
    assert notices[-1][0]=='Kaydedilemedi'


def test_settings_commit_failure_restores_previous_windows_preference(desktop,monkeypatch):
    from contextlib import contextmanager
    window,repo,clocks,notices=desktop
    original_transaction=repo.transaction;applied=[]
    @contextmanager
    def fail_commit():
        outer=repo._transaction_depth==0
        with original_transaction() as connection:
            yield connection
            if outer:raise OSError('Ayar işlemi tamamlanamadı')
    monkeypatch.setattr(repo,'transaction',fail_commit)
    monkeypatch.setattr(main_window,'set_windows_startup',applied.append)
    window.autostart.setChecked(True);window.cutoff.setTime(QTime(5,30));window.save_settings()
    assert applied==[True,False]
    assert repo.get_setting('startup') is False and repo.get_setting('cutoff')=='04:00'
    assert notices[-1][0]=='Kaydedilemedi'


def test_notifications_respect_preferences_and_do_not_repeat(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    notifications = []
    monkeypatch.setattr(window, "notify", lambda title, text: notifications.append((title, text)))
    day = WorkdayService(repo).logical_day(clocks.wall)
    first, second = repo.list_challenges()[:2]
    repo.add_entry(first["id"], day, first["target"])
    window.check_notifications()
    window.check_notifications()
    assert [n[0] for n in notifications] == ["Günlük Hedef Tamamlandı"]
    repo.set_setting("target_notifications", False)
    repo.add_entry(second["id"], day, second["target"])
    window.check_notifications()
    assert len(notifications) == 1
    clocks.wall = clocks.wall.replace(hour=3, minute=50)
    window.check_notifications()
    window.check_notifications()
    assert notifications[-1][0] == "Çalışma Günü Sona Yaklaşıyor"
    assert len(notifications) == 2
    repo.set_setting("end_notifications", False)
    clocks.wall += timedelta(days=1)
    window.check_notifications()
    assert len(notifications) == 2


def test_archive_confirmation_retains_history_and_flushes_timer(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    challenge = repo.list_challenges()[0]
    window.start_pause()
    sample(window, clocks, 4)
    monkeypatch.setattr(main_window, "confirm", lambda *args: False)
    window.archive_challenge(challenge)
    assert not repo.get_challenge(challenge["id"])["archived"]
    assert window.timer.state == "running"
    monkeypatch.setattr(main_window, "confirm", lambda *args: True)
    window.archive_challenge(challenge)
    assert repo.get_challenge(challenge["id"])["archived"]
    assert window.timer.state == "idle"
    assert sum(s["seconds"] for s in repo.list_sessions()) == 4
    assert window.timer_combo.count() == 3


def test_session_correction_updates_grouped_segments_atomically(desktop):
    window, repo, clocks, notices = desktop
    day = WorkdayService(repo).logical_day(clocks.wall)
    window.start_pause()
    sample(window, clocks, 12)
    window.stop_timer()
    window.history_start.setDate(qdate(day))
    window.history_end.setDate(qdate(day))
    window.show_page(3)
    complete_reports(window)
    window.history_table.selectRow(0)

    def fill_modal():
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, QDialog)
        dialog.findChild(QDoubleSpinBox).setValue(0.4)  # 24 seconds.
        dialog.findChild(QLineEdit).setText("Düzeltilmiş not")
        next(button for button in dialog.findChildren(QPushButton)
             if button.text() == "Kaydet").click()

    QTimer.singleShot(0, fill_modal)
    window.correct_session()
    complete_reports(window)
    assert sum(s["seconds"] for s in repo.list_sessions()) == 24
    assert all(s["note"] == "Düzeltilmiş not" for s in repo.list_sessions())
    assert window.history_rows[0]["seconds"] == 24
    assert notices == []


def test_completion_checkbox_persists_idempotently_confirms_undo_and_locks_closed_day(desktop, monkeypatch):
    window, repo, clocks, notices = desktop
    day = WorkdayService(repo).logical_day(clocks.wall)
    ident = repo.add_challenge("Günlük yürüyüş", "check", 1, day)
    challenge = repo.get_challenge(ident)
    dialog = DayDialog(repo, challenge, day, window)
    assert not dialog.completed_checkbox.isChecked()
    dialog.entry_note.setText("Yürüyüş tamamlandı")
    dialog.completed_checkbox.click()
    dialog.toggle_completion(True)  # A repeated completion event must not add work twice.
    dialog.refresh()
    assert dialog.changed and dialog.completed_checkbox.isChecked()
    assert repo.progress(ident, day) == 1
    assert len(repo.entries(ident, day)) == 1
    assert repo.entries(ident, day)[0]["note"] == "Yürüyüş tamamlandı"

    reopened_dialog = DayDialog(repo, challenge, day, window)
    assert reopened_dialog.completed_checkbox.isChecked()
    monkeypatch.setattr(dialogs, "confirm", lambda *args: False)
    reopened_dialog.completed_checkbox.click()
    assert reopened_dialog.completed_checkbox.isChecked()
    assert repo.progress(ident, day) == 1
    monkeypatch.setattr(dialogs, "confirm", lambda *args: True)
    repo.add_entry(ident, day, 1, "Eski ikinci tamamlama kaydı")
    reopened_dialog.refresh()
    reopened_dialog.completed_checkbox.click()
    assert not reopened_dialog.completed_checkbox.isChecked()
    assert repo.entries(ident, day) == []

    reopened_dialog.completed_checkbox.click()
    WorkdayService(repo).close_day(clocks.wall)
    reopened_dialog.refresh()
    assert reopened_dialog.completed_checkbox.isChecked()
    assert not reopened_dialog.completed_checkbox.isEnabled()
    reopened_dialog.completed_checkbox.click()
    assert repo.progress(ident, day) == 1
    assert len(repo.entries(ident, day)) == 1
    assert notices == []
