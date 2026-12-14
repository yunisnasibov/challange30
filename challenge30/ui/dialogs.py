from datetime import date, datetime
import math
from PySide6.QtCore import QDate
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,QComboBox,
    QDateEdit,QDoubleSpinBox,QSpinBox,QCheckBox,QTextEdit,QMessageBox,QTableWidget,QTableWidgetItem,QHeaderView)
from .theme import label,button,amount,COLORS,CompactNumberBox

UNITS = [('Süre (dakika)','seconds'),('Sayfa','pages'),('Adet','items'),('Tamamlama kutusu','check')]
WEEKDAYS=['Pazartesi','Salı','Çarşamba','Perşembe','Cuma','Cumartesi','Pazar']
SHORT_WEEKDAYS=['Pzt','Sal','Çar','Per','Cum','Cmt','Paz']

def qdate(day): return QDate(day.year,day.month,day.day)
def pydate(value): return date(value.year(),value.month(),value.day())

def confirm(parent,title,text):
    box=QMessageBox(parent); box.setWindowTitle(title); box.setText(text)
    yes=box.addButton('Onayla',QMessageBox.ButtonRole.AcceptRole)
    box.addButton('Vazgeç',QMessageBox.ButtonRole.RejectRole); box.exec()
    return box.clickedButton()==yes

def info(parent,title,text):
    box=QMessageBox(parent); box.setWindowTitle(title); box.setText(text)
    box.addButton('Tamam',QMessageBox.ButtonRole.AcceptRole); box.exec()

class ChallengeDialog(QDialog):
    def __init__(self,repo,parent=None,challenge=None,restart=False):
        super().__init__(parent); self.repo=repo; self.challenge=challenge; self.restart=restart
        self.setWindowTitle('Yeni Dönem Başlat' if restart else ('Hedefi Düzenle' if challenge else 'Hedef Ekle'))
        self.setMinimumWidth(480)
        outer=QVBoxLayout(self); outer.setContentsMargins(24,22,24,20); outer.setSpacing(14)
        outer.addWidget(label(self.windowTitle(),'dialogtitle'))
        intro=label('Seçtiğin günden itibaren 30 günlük yeni bir dönem başlar. Eski kayıtların silinmez.' if restart else ('Günlük miktar ve çalışma günleri bu 30 günlük dönemin tamamına uygulanır; hafta, ay ve yıl hesabı baştan buna göre yapılır. Ölçü birimini değiştirirsen yeni birim bugünden başlar.' if challenge else 'Günlük miktarı ve çalışacağın günleri seç; 30 günlük dönem başlangıç tarihinde açılır.'),'rowhint');intro.setWordWrap(True);outer.addWidget(intro)
        form=QFormLayout(); form.setHorizontalSpacing(16); form.setVerticalSpacing(12); outer.addLayout(form); self.form=form
        # Yeni hedefte tür seçilir: günlük hedef ya da haftada X gün (süresiz, esnek günler).
        self.kind=QComboBox();self.kind.addItem('Günlük hedef (süre, sayfa, adet ya da yapıldı)','daily');self.kind.addItem('Haftada kaç gün (süresiz, örn. spor)','weekly')
        self.per_week=QSpinBox();self.per_week.setRange(1,7);self.per_week.setValue(3);self.per_week.setSuffix(' gün')
        if not challenge and not restart:form.addRow('Hedef türü',self.kind)
        self.name=QLineEdit(challenge['name'] if challenge else '')
        self.name.setMaxLength(max(100,len(challenge['name']) if challenge else 100)); form.addRow('Hedef adı',self.name)
        self.unit=QComboBox()
        for title,value in UNITS:self.unit.addItem(title,value)
        if challenge:self.unit.setCurrentIndex(self.unit.findData(challenge['unit']))
        form.addRow('Ölçü birimi',self.unit)
        if not challenge and not restart:form.addRow('Haftada',self.per_week)
        self.target=CompactNumberBox(); self.target.setDecimals(8)
        initial_target=(challenge['target']/60 if challenge and challenge['unit']=='seconds' else challenge['target'] if challenge else 60)
        self.target.setRange(.00000001,max(1000000,initial_target*2))
        self.target.setValue((challenge['target']/60 if challenge['unit']=='seconds' else challenge['target']) if challenge else 60)
        form.addRow('Günlük hedef',self.target)
        from ..domain import WorkdayService
        self.start=QDateEdit(qdate(WorkdayService(repo).logical_day(datetime.now()))); self.start.setCalendarPopup(True); self.start.setDisplayFormat('dd.MM.yyyy')
        # Düzenlemede tarih sorulmaz: plan bütün döneme uygulanır (yeni birim bugünden başlar).
        if restart or not challenge:form.addRow('Yeni dönem başlangıcı' if restart else 'Başlangıç tarihi',self.start)
        self.days_title=label('Çalışma günleri','rowtitle');outer.addWidget(self.days_title)
        rest_hint=label('Seçmediğin günler dinlenme günü sayılır; seri ve tırmanış o günlerde bozulmaz.','rowhint');rest_hint.setWordWrap(True);outer.addWidget(rest_hint);self.rest_hint=rest_hint
        self.weekly_hint=label('Haftanın hangi günü yaptığın önemli değil; pazartesiden pazara bu kadar gün yapınca hafta tamam olur. Dağı ve Hesap\'ı etkilemez; ay ve yıl sonunda kaç gün yaptığını Hedefler sayfasında görürsün.','rowhint');self.weekly_hint.setWordWrap(True);outer.addWidget(self.weekly_hint);self.weekly_hint.hide()
        days=QHBoxLayout(); days.setSpacing(10); self.weekdays=[]
        active=list(range(7))
        if challenge:
            periods=repo.periods(challenge['id'])
            if periods: active=periods[-1]['weekdays']
        for i,title in enumerate(WEEKDAYS):
            cb=QCheckBox(SHORT_WEEKDAYS[i]); cb.setToolTip(title); cb.setChecked(i in active); self.weekdays.append(cb); days.addWidget(cb)
        outer.addLayout(days)
        self.color=QComboBox()
        for title,value in zip(['Nane Yeşili','Mavi','Mor','Kehribar','Pembe'],COLORS):self.color.addItem(title,value)
        if challenge:
            if self.color.findData(challenge['color'])<0:self.color.addItem('Mevcut renk',challenge['color'])
            self.color.setCurrentIndex(self.color.findData(challenge['color']))
        form.addRow('Vurgu rengi',self.color)
        # İkon: kartlarda hedefin yanında görünür. Seçilmezse adından tahmin edilir.
        from .icons import GOAL_ICONS,GOAL_ICON_NAMES,guess_icon,icon as make_icon
        from PySide6.QtCore import QSize
        from PySide6.QtWidgets import QButtonGroup,QGridLayout,QToolButton,QWidget
        self.icon_box=QWidget();grid=QGridLayout(self.icon_box);grid.setContentsMargins(0,0,0,0);grid.setSpacing(6)
        self.icon_group=QButtonGroup(self.icon_box);self.icon_group.setExclusive(True);self.icon_buttons={}
        chosen=(challenge or {}).get('icon') or ''
        self._icon_touched=bool(chosen)
        for index,name in enumerate(GOAL_ICONS):
            b=QToolButton();b.setCheckable(True);b.setIcon(make_icon(name,'#EEF2F6',22));b.setIconSize(QSize(22,22));b.setFixedSize(40,40)
            b.setToolTip(GOAL_ICON_NAMES.get(name,name));b.setAccessibleName(GOAL_ICON_NAMES.get(name,name))
            b.setStyleSheet('QToolButton {background:#0B1220;border:1px solid #243041;border-radius:10px;} QToolButton:hover {border-color:#5FE0C2;} QToolButton:checked {background:rgba(95,224,194,40);border:1.5px solid #5FE0C2;}')
            b.clicked.connect(lambda checked=False:setattr(self,'_icon_touched',True))
            self.icon_group.addButton(b);self.icon_buttons[name]=b;grid.addWidget(b,index//8,index%8)
        self.pick_icon(chosen or guess_icon(challenge['name'] if challenge else ''))
        self.name.textChanged.connect(lambda text:None if self._icon_touched else self.pick_icon(guess_icon(text)))
        rows=(len(GOAL_ICONS)+7)//8;self.icon_box.setMinimumHeight(rows*40+(rows-1)*6);self.icon_box.setMinimumWidth(8*40+7*6)
        form.addRow('İkon',self.icon_box)
        self.unit.currentIndexChanged.connect(self.update_unit); self.update_unit()
        self.kind.currentIndexChanged.connect(self.update_kind); self.update_kind()
        self._initial_unit=self.unit.currentData(); self._initial_target_value=self.target.value()
        self._initial_weekdays=[i for i,c in enumerate(self.weekdays) if c.isChecked()]
        if restart:
            self.name.setEnabled(False); self.unit.setEnabled(False); self.target.setEnabled(False); self.color.setEnabled(False); self.icon_box.setEnabled(False)
        row=QHBoxLayout(); row.setSpacing(8); row.addStretch(); row.addWidget(button('Vazgeç',self.reject)); row.addWidget(button('Kaydet',self.save,True)); outer.addSpacing(4); outer.addLayout(row)
    def showEvent(self,event):
        super().showEvent(event)
        # Satır kıran yazılar en küçük boyutta hesaba katılmaz: pencere gerçek içeriğe göre uzatılır.
        layout=self.layout();need=layout.totalHeightForWidth(self.width()) if layout.hasHeightForWidth() else self.sizeHint().height()
        need=max(need,self.sizeHint().height())
        if self.height()<need:self.resize(self.width(),need)
    def pick_icon(self,name):
        b=self.icon_buttons.get(name) or self.icon_buttons.get('target')
        if b:b.setChecked(True)
    def chosen_icon(self):
        return next((name for name,b in self.icon_buttons.items() if b.isChecked()),'target')
    def update_kind(self):
        """Haftada X gün seçilince birim, miktar ve gün kutuları gizlenir."""
        if self.challenge or self.restart:return              # düzenlemede tür değişmez
        weekly=self.kind.currentData()=='weekly'
        for widget in (self.unit,self.target):
            try:self.form.setRowVisible(widget,not weekly)
            except (AttributeError,TypeError):widget.setVisible(not weekly)
        try:self.form.setRowVisible(self.per_week,weekly)
        except (AttributeError,TypeError,RuntimeError):self.per_week.setVisible(weekly)
        for widget in [self.days_title,self.rest_hint,*self.weekdays]:widget.setVisible(not weekly)
        self.weekly_hint.setVisible(weekly)
        self.adjustSize()
    def update_unit(self):
        check=self.unit.currentData()=='check'; self.target.setEnabled(not check)
        if check:self.target.setValue(1)
        self.target.setSuffix(' dk' if self.unit.currentData()=='seconds' else '')
    def save(self):
        try:
            name=self.name.text().strip()
            if not name:raise ValueError('Lütfen bir hedef adı girin.')
            weekdays=[i for i,c in enumerate(self.weekdays) if c.isChecked()]
            target=self.target.value()*(60 if self.unit.currentData()=='seconds' else 1)
            start=pydate(self.start.date())
            if self.restart:
                if not confirm(self,'Dönemi Yeniden Başlat','Seçilen tarihle çakışan mevcut dönem sona erecek. Kayıtlar korunacak. Devam edilsin mi?'):return
                self.repo.restart_challenge(self.challenge['id'],start,weekdays)
            elif self.challenge:
                fields={'name':name,'color':self.color.currentData()}
                if self.unit.currentData()!=self._initial_unit:
                    fields.update(unit=self.unit.currentData(),target=target)
                elif self.target.value()!=self._initial_target_value:fields['target']=target
                if weekdays!=self._initial_weekdays:fields['weekdays']=weekdays
                if 'unit' in fields:fields['effective_date']=start
                if 'target' in fields and 'unit' not in fields and target>self.challenge['target'] and not confirm(self,'Bütün Döneme Uygulanacak','Yeni günlük miktar bu 30 günün tamamına uygulanacak. Daha önce tam sayılan bazı günler eksik görünebilir. Devam edilsin mi?'):return
                self.repo.edit_challenge(self.challenge['id'],**fields)
                if self.chosen_icon()!=(self.challenge.get('icon') or ''):self.repo.set_goal_icon(self.challenge['id'],self.chosen_icon())
            elif self.kind.currentData()=='weekly':self.repo.add_habit(name,self.per_week.value(),start,self.color.currentData())
            else:
                ident=self.repo.add_challenge(name,self.unit.currentData(),target,start,weekdays,self.color.currentData())
                self.repo.set_goal_icon(ident,self.chosen_icon())
            self.accept()
        except Exception as exc:info(self,'Kaydedilemedi',str(exc))

class DayDialog(QDialog):
    def __init__(self,repo,challenge,day,parent=None,today=None):
        super().__init__(parent); self.repo=repo; self.challenge=challenge; self.day=day; self.changed=False
        # Henüz gelmemiş bir güne ilerleme yazılamaz (çağıran bugünkü çalışma gününü verirse).
        self.future=today is not None and day>today
        goal=repo.day_goal(challenge['id'],day,include_archived=True)
        self.unit=goal['unit'] if goal else challenge['unit']
        self.setWindowTitle(f"{challenge['name']} · {day:%d.%m.%Y}"); self.resize(600,640)
        self.outer=QVBoxLayout(self); self.outer.setContentsMargins(24,22,24,20); self.outer.setSpacing(12)
        self.outer.addWidget(label(f"{challenge['name']} · {day:%d.%m.%Y}",'rowhint'))
        self.summary=label('','dialogtitle'); self.outer.addWidget(self.summary)
        self.source=label('','rowhint'); self.source.setWordWrap(True); self.outer.addWidget(self.source)
        self.closed=label(''); self.closed.setWordWrap(True); self.outer.addWidget(self.closed)
        self.reopen=button('Bu Günü Yeniden Aç',self.reopen_day); self.outer.addWidget(self.reopen)
        self.table=QTableWidget(0,3); self.table.setHorizontalHeaderLabels(['Tür','İlerleme','Not'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers); self.table.verticalHeader().hide(); self.table.setMaximumHeight(140); self.outer.addWidget(self.table)
        remove=button('Seçili Manuel Kaydı Sil',self.delete); remove.setObjectName('ghost'); remove_row=QHBoxLayout(); remove_row.addStretch(); remove_row.addWidget(remove); self.outer.addLayout(remove_row)
        form=QFormLayout();self.value=CompactNumberBox();self.value.setDecimals(8)
        target=(goal['target']/60 if self.unit=='seconds' else goal['target']) if goal else 0
        self.value.setRange(.00000001,max(1000000,target))
        # Varsayılan miktar: hedefe kalan kısım (yoksa hedefin kendisi); süre hedefinde tam dakika.
        done=repo.progress(challenge['id'],day)/(60 if self.unit=='seconds' else 1)
        suggestion=target-done if target-done>0 else target
        if self.unit=='seconds':suggestion=float(max(1,math.ceil(suggestion-1e-9)))
        self.value.setValue(suggestion if suggestion>0 else 1)
        self.value.setSuffix(' dk' if self.unit=='seconds' else '')
        if self.unit=='check':self.value.setValue(1); self.value.setEnabled(False)
        form.addRow('Manuel ilerleme',self.value); self.entry_note=QLineEdit(); self.entry_note.setPlaceholderText('Bu kayda ait açıklama (isteğe bağlı)')
        form.addRow('Kayıt notu',self.entry_note); self.outer.addLayout(form)
        self.add=button('İlerleme Ekle',self.add_entry,True); self.outer.addWidget(self.add)
        self.completed_checkbox=QCheckBox('Bugünün hedefini tamamladım'); self.completed_checkbox.setVisible(self.unit=='check')
        self.completed_checkbox.toggled.connect(self.toggle_completion); self.outer.addWidget(self.completed_checkbox)
        if self.unit=='check':form.setRowVisible(self.value,False); self.add.hide()
        self._saved_note=repo.get_note(challenge['id'],day)
        self.notes=QTextEdit(self._saved_note); self.notes.setPlaceholderText('Bu güne ait notlar…'); self.notes.setMaximumHeight(100)
        self.outer.addWidget(self.notes)
        self.save_note=button('Gün Notunu Kaydet',self.store_note)
        closing=QHBoxLayout(); closing.setSpacing(8); closing.addWidget(self.save_note); closing.addStretch(); closing.addWidget(button('Kapat',self.accept)); self.outer.addLayout(closing); self.refresh()
    def refresh(self):
        goal=self.repo.day_goal(self.challenge['id'],self.day,include_archived=True)
        actual=self.repo.progress(self.challenge['id'],self.day)
        if not goal:self.summary.setText('Bu tarih bir hedef dönemine ait değil')
        elif self.unit=='check':self.summary.setText(amount(actual,'check')+' · Günlük tamamlama hedefi')
        else:self.summary.setText(f"{amount(actual,self.unit)} / {amount(goal['target'],goal['unit'])}")
        closed=self.day in self.repo.closed_days()
        self.closed.setText('Gün kapalı. Düzeltmek için önce yeniden açın.' if closed else ('Bu gün henüz gelmedi; ilerleme o gün eklenebilir.' if self.future else ('Dinlenme günü · Çalışma isteğe bağlı' if goal and goal['rest'] else 'Geçmiş kayıtlar değişince istatistikler yeniden hesaplanır.')))
        self.reopen.setVisible(closed); self.add.setEnabled(not closed and goal is not None and not self.future); self.save_note.setEnabled(not closed);self.notes.setReadOnly(closed)
        self.value.setEnabled(not closed and goal is not None and not self.future and self.unit!='check')
        self.completed_checkbox.setEnabled(not closed and goal is not None and not self.future); self.completed_checkbox.blockSignals(True)
        self.completed_checkbox.setChecked(actual>=1); self.completed_checkbox.blockSignals(False)
        self.rows=self.repo.entries(self.challenge['id'],self.day); self.table.setRowCount(len(self.rows))
        manual=sum(entry['amount'] for entry in self.rows if entry.get('unit',self.unit)==self.unit)
        if self.unit=='seconds':self.source.setText(f"Zamanlayıcıdan {amount(max(0,actual-manual),'seconds')} · elle eklenen {amount(manual,'seconds')}. Zamanlayıcı oturumlarını Geçmiş sayfasından düzeltebilirsin; aşağıdaki liste yalnızca elle eklenenleri gösterir.")
        else:self.source.setText('Aşağıdaki liste bu güne elle eklenen kayıtları gösterir.')
        for r,entry in enumerate(self.rows):
            for c,text in enumerate(['Manuel',amount(entry['amount'],entry.get('unit',self.unit)),entry.get('note','')]): self.table.setItem(r,c,QTableWidgetItem(text))
    def reopen_day(self):
        if confirm(self,'Günü Yeniden Aç','Bu tarihi düzeltme için yeniden açmak istiyor musunuz? Diğer günlerin kapanışları korunur.'):
            self.repo.reopen_day(self.day); self.changed=True; self.refresh()
    def add_entry(self):
        try:
            self.repo.add_entry(self.challenge['id'],self.day,self.value.value()*(60 if self.unit=='seconds' else 1),self.entry_note.text().strip())
            self.changed=True; self.entry_note.clear(); self.refresh()
        except Exception as exc:info(self,'Kayıt Eklenemedi',str(exc))
    def delete(self):
        row=self.table.currentRow()
        if row<0:return
        if self.day in self.repo.closed_days():info(self,'Gün Kapalı','Önce günü yeniden açın.'); return
        if confirm(self,'Kaydı Sil','Seçili manuel kayıt silinsin mi?'):
            try:self.repo.delete_entry(self.rows[row]['id']); self.changed=True; self.refresh()
            except Exception as exc:info(self,'Silinemedi',str(exc))
    def store_note(self):
        try:
            self.repo.set_note(self.challenge['id'],self.day,self.notes.toPlainText())
            self._saved_note=self.notes.toPlainText();self.changed=True;info(self,'Kaydedildi','Gün notu kaydedildi.')
        except Exception as exc:info(self,'Kaydedilemedi',str(exc))
    def _can_close(self):
        return self.notes.toPlainText()==self._saved_note or confirm(self,'Kaydedilmemiş Gün Notu','Gün notu henüz kaydedilmedi. Kaydetmeden kapatılsın mı?')
    def accept(self):
        if self._can_close():super().accept()
    def reject(self):
        if self._can_close():super().reject()
    def toggle_completion(self,checked):
        try:
            if checked:
                if self.repo.progress(self.challenge['id'],self.day)<1:self.repo.add_entry(self.challenge['id'],self.day,1,self.entry_note.text().strip())
            else:
                if not confirm(self,'Tamamlamayı Geri Al','Bu günün tamamlama kayıtları silinsin mi?'):self.refresh();return
                with self.repo.transaction():
                    for entry in self.repo.entries(self.challenge['id'],self.day):
                        if entry['unit']=='check':self.repo.delete_entry(entry['id'])
            self.changed=True;self.refresh()
        except Exception as exc:info(self,'Tamamlama Kaydedilemedi',str(exc));self.refresh()
