"""Haftada X gün hedefleri ve görevler: kartlar, Görevler sayfası ve pencereler.

MainWindow bu sınıfı karışım (mixin) olarak alır. Haftalık hedefler dağı, günlük tamamlamayı
ve Hesap'ı etkilemez; görevler de ayrı durur.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, QTime, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDialog, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLineEdit, QPushButton, QSizePolicy, QSpinBox, QTimeEdit,
                               QVBoxLayout)

from ..planner import (CATEGORY_COLORS, CATEGORY_NAMES, MONTH_NAMES, due_text, group_tasks, habit_summary,
                       habit_week_text, task_due, task_summary)
from .dialogs import confirm, info
from .theme import COLORS, button, label, panel
from .widgets import GlowCard, Ring

ACCENT, MUTED, AMBER, ROSE = '#5FE0C2', '#9AA8B8', '#F2C063', '#FF9FB0'
TINT = {ACCENT: 'rgba(95,224,194,38)', MUTED: 'rgba(255,255,255,16)', AMBER: 'rgba(242,192,99,40)',
        ROSE: 'rgba(255,159,176,40)'}
GROUP_TITLES = [('overdue', 'Gecikenler'), ('today', 'Bugün'), ('tomorrow', 'Yarın'), ('week', 'Bu hafta'),
                ('later', 'Daha sonra'), ('done', 'Bitenler')]
SHORT = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz']


def pill(text, tone):
    tag = label(text, 'pill')
    tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
    tag.setFixedHeight(28)
    tag.setStyleSheet(f"QLabel {{background:{TINT[tone]};color:{'#C3CCD8' if tone == MUTED else tone};"
                      "border-radius:14px;padding:0 14px;font-size:13px;font-weight:800;}")
    return tag


def chip(text, color):
    tag = label(text, 'chip')
    tag.setStyleSheet(f'color:{color};')
    return tag


def to_qdate(day):
    return QDate(day.year, day.month, day.day)


def from_qdate(value):
    return date(value.year(), value.month(), value.day())


def week_state(summary):
    """Haftalık hedefin kısa durumu ve rengi."""
    week = summary['week']
    if week['done']:
        return 'Hafta tamam', ACCENT
    if week['left'] > week['days_left']:
        return 'Bu hafta yetişmiyor', AMBER
    return f"{week['left']} gün daha", MUTED


class HabitDialog(QDialog):
    """Haftada X gün hedefini düzenler (adı, gün sayısı, başlangıç, renk)."""

    def __init__(self, repo, habit, parent=None):
        super().__init__(parent)
        self.repo, self.habit = repo, habit
        self.setWindowTitle('Haftalık Hedefi Düzenle')
        self.setMinimumWidth(420)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 22, 24, 20)
        outer.setSpacing(14)
        outer.addWidget(label(self.windowTitle(), 'dialogtitle'))
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(12)
        outer.addLayout(form)
        self.name = QLineEdit(habit['name'])
        self.name.setMaxLength(100)
        form.addRow('Hedef adı', self.name)
        self.per_week = QSpinBox()
        self.per_week.setRange(1, 7)
        self.per_week.setValue(int(habit['per_week']))
        self.per_week.setSuffix(' gün')
        form.addRow('Haftada', self.per_week)
        start = date.fromisoformat(habit['start_date'])
        self.start = QDateEdit(to_qdate(start))
        self.start.setCalendarPopup(True)
        self.start.setDisplayFormat('dd.MM.yyyy')
        form.addRow('Başlangıç', self.start)
        self.color = QComboBox()
        for title, value in zip(['Nane Yeşili', 'Mavi', 'Mor', 'Kehribar', 'Pembe'], COLORS):
            self.color.addItem(title, value)
        if self.color.findData(habit['color']) < 0:
            self.color.addItem('Mevcut renk', habit['color'])
        self.color.setCurrentIndex(self.color.findData(habit['color']))
        form.addRow('Vurgu rengi', self.color)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button('Vazgeç', self.reject))
        row.addWidget(button('Kaydet', self.save, True))
        outer.addLayout(row)

    def save(self):
        try:
            self.repo.edit_habit(self.habit['id'], self.name.text(), self.per_week.value(),
                                 self.color.currentData(), from_qdate(self.start.date()))
            self.accept()
        except Exception as exc:
            info(self, 'Kaydedilemedi', str(exc))


class TaskDialog(QDialog):
    """Görev ekler ya da düzenler: başlık, tür, son gün, isteğe bağlı saat ve not."""

    def __init__(self, repo, parent=None, task=None, today=None):
        super().__init__(parent)
        self.repo, self.task = repo, task
        self.setWindowTitle('Görevi Düzenle' if task else 'Görev Ekle')
        self.setMinimumWidth(440)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 22, 24, 20)
        outer.setSpacing(14)
        outer.addWidget(label(self.windowTitle(), 'dialogtitle'))
        hint = label('Görevler dağı ve Hesap\'ı etkilemez. Son gün sabahı, saat verdiysen 1 saat önce de hatırlatılır.', 'rowhint')
        hint.setWordWrap(True)
        outer.addWidget(hint)
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(12)
        outer.addLayout(form)
        self.title = QLineEdit(task['title'] if task else '')
        self.title.setMaxLength(200)
        self.title.setPlaceholderText('Örneğin: Fizik ödevi')
        form.addRow('Görev', self.title)
        self.category = QComboBox()
        for key, name in CATEGORY_NAMES.items():
            self.category.addItem(name, key)
        if task:
            self.category.setCurrentIndex(self.category.findData(task['category']))
        form.addRow('Tür', self.category)
        due = date.fromisoformat(task['due_date']) if task else (today or date.today())
        self.due = QDateEdit(to_qdate(due))
        self.due.setCalendarPopup(True)
        self.due.setDisplayFormat('dd.MM.yyyy')
        form.addRow('Son gün', self.due)
        timed = QHBoxLayout()
        self.has_time = QCheckBox('Saat')
        self.time = QTimeEdit(QTime(18, 0))
        self.time.setDisplayFormat('HH:mm')
        if task and task.get('due_time'):
            hour, minute = (int(x) for x in task['due_time'].split(':'))
            self.time.setTime(QTime(hour, minute))
            self.has_time.setChecked(True)
        self.time.setEnabled(self.has_time.isChecked())
        self.has_time.toggled.connect(self.time.setEnabled)
        timed.addWidget(self.has_time)
        timed.addWidget(self.time)
        timed.addStretch()
        form.addRow('Saat', timed)
        self.note = QLineEdit(task['note'] if task else '')
        self.note.setPlaceholderText('İsteğe bağlı')
        form.addRow('Not', self.note)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(button('Vazgeç', self.reject))
        row.addWidget(button('Kaydet', self.save, True))
        outer.addLayout(row)

    def save(self):
        try:
            due_time = self.time.time().toString('HH:mm') if self.has_time.isChecked() else None
            args = (self.title.text(), self.category.currentData(), from_qdate(self.due.date()), due_time,
                    self.note.text().strip())
            if self.task:
                self.repo.edit_task(self.task['id'], *args)
            else:
                self.repo.add_task(*args)
            self.accept()
        except Exception as exc:
            info(self, 'Kaydedilemedi', str(exc))


class PlannerMixin:
    """MainWindow'a haftalık hedef kartlarını, görev şeridini ve Görevler sayfasını ekler."""

    # ---- ortak -------------------------------------------------------------------------
    def planner_today(self):
        return self.workday.logical_day(datetime.now())

    def habit_period(self):
        """Hedeflerin şimdiki 30 günlük dönemi (dağın dönemi); yoksa None."""
        climb = getattr(self, '_climb', None) or {}
        return (climb['start'], climb['end']) if climb.get('start') and climb.get('end') else None

    def habit_summaries(self, include_archived=False):
        today = self.planner_today()
        period = self.habit_period()
        return [habit_summary(h, self.repo.habit_days(h['id']), today, period) | {'archived': bool(h['archived'])}
                for h in self.repo.list_habits(include_archived)]

    def toggle_habit_today(self, habit_id):
        today = self.planner_today()
        try:
            done = today in self.repo.habit_days(habit_id)
            self.repo.set_habit_day(habit_id, today, not done)
        except Exception as exc:
            info(self, 'Kaydedilemedi', str(exc))
            return
        if not done:
            habit = self.repo.get_habit(habit_id)
            summary = habit_summary(habit, self.repo.habit_days(habit_id), today)
            if summary['week']['done'] and summary['week']['count'] == summary['per_week'] and hasattr(self, 'toast'):
                self.toast.announce(f"{habit['name']}: bu haftanın hedefi tamam!")
        self.refresh_planner()

    # ---- Hesap: haftada X gün hedefleri ------------------------------------------------
    def build_habit_accounts(self, outer):
        """Hesap'ta süre kartlarının altında: seçili aralıkta kaç gün yapıldı."""
        frame, box = panel()
        box.setContentsMargins(20, 16, 20, 10)
        box.setSpacing(0)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(label('Haftada X gün hedefleri', 'subtitle'))
        head.addWidget(label('Kaç gün yaptığın · dağı ve süre hesabını etkilemez', 'muted'))
        head.addStretch()
        box.addLayout(head)
        box.addSpacing(12)
        self.habit_account_layout = QGridLayout()
        self.habit_account_layout.setSpacing(14)
        box.addLayout(self.habit_account_layout)
        box.addSpacing(6)
        self.habit_account_panel = frame
        outer.addWidget(frame)

    def refresh_habit_accounts(self, key):
        layout = getattr(self, 'habit_account_layout', None)
        if layout is None:
            return
        self.clear_layout(layout)
        summaries = self.habit_summaries()
        self.habit_account_panel.setVisible(bool(summaries))
        columns = max(2, min(4, len(summaries)))
        closing = {'week': 'Hafta sonuna kadar', 'month': 'Ay sonuna kadar', 'period': 'Dönem sonuna kadar',
                   'year': 'Yıl sonuna kadar'}[key]
        caption = {'week': 'BU HAFTA', 'month': 'BU AY', 'period': 'BU DÖNEM', 'year': 'BU YIL'}[key]
        for index, summary in enumerate(summaries):
            w = summary['windows'][key]
            card = GlowCard(summary['color'])
            card.setObjectName('glass')
            card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            box = QVBoxLayout(card)
            box.setContentsMargins(16, 16, 16, 14)
            box.setSpacing(7)
            ring = Ring(112)
            if w['target'] > 0:
                ring.set_state(w['done'] / w['target'], f"{w['done']}/{w['target']}", caption + ' · GÜN',
                               color=summary['color'])
            else:
                ring.set_state(0, '—', 'BAŞLAMADI', color=summary['color'])
            box.addWidget(ring, 0, Qt.AlignmentFlag.AlignHCenter)
            name = label(summary['name'], 'goalname')
            name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            name.setWordWrap(True)
            box.addWidget(name)
            box.addWidget(self.centered(label(f"Haftada {summary['per_week']} gün", 'rowhint')))
            rows = [('Yapılan', f"{w['done']} gün"), ('Bugüne kadar gereken', f"{w['due']} gün"),
                    (closing, f"{w['target']} gün")]
            rows.append(('Hedefi tutan hafta', f"{w['weeks_hit']} / {w['weeks']}"))
            figures = QGridLayout()
            figures.setHorizontalSpacing(10)
            figures.setVerticalSpacing(3)
            for row, (title, value) in enumerate(rows):
                name_cell = label(title, 'rowhint')
                value_cell = label(value, 'soft' if row else 'rowtitle')
                name_cell.setWordWrap(True)
                name_cell.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
                value_cell.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                figures.addWidget(name_cell, row, 0)
                figures.addWidget(value_cell, row, 1)
            figures.setColumnStretch(0, 1)
            box.addLayout(figures)
            gap = w['done'] - w['due']
            if not w['active']:
                text, tone = 'Henüz başlamadı', MUTED
            elif gap == 0:
                text, tone = 'Yolunda', MUTED
            else:
                text, tone = (f'{gap} gün önde', ACCENT) if gap > 0 else (f'{-gap} gün geride', AMBER)
            box.addWidget(pill(text, tone), 0, Qt.AlignmentFlag.AlignHCenter)
            if key == 'week':
                sentence = habit_week_text(summary)
            elif not w['active']:
                sentence = f"{summary['start']:%d.%m.%Y} günü başlıyor."
            elif w['remaining'] <= 0:
                sentence = 'Bu aralığın hedefi tamam.'
            else:
                sentence = f"{closing.replace(' kadar', '')} {w['remaining']} gün daha."
            if key == 'period':
                sentence = f"Dönem {w['start']:%d.%m} – {w['end']:%d.%m.%Y}. " + sentence
            if key == 'year':
                # Yılda ay ay kaç gün yapıldı: "Ay ay: Aralık 2 gün · Kasım 6 gün".
                past = [f"{MONTH_NAMES[m['month'] - 1]} {m['count']} gün" for m in summary['months']
                        if m['year'] == w['end'].year][:4]
                if past:
                    sentence += '\nAy ay: ' + ' · '.join(past)
            plan = label(sentence, 'rowhint')
            plan.setWordWrap(True)
            plan.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            plan.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            box.addWidget(plan)
            box.addStretch()
            card.setToolTip('\n'.join(f'{title}: {value}' for title, value in rows))
            layout.addWidget(card, index // columns, index % columns)
        for column in range(4):
            layout.setColumnStretch(column, 1 if column < columns else 0)

    @staticmethod
    def centered(widget):
        widget.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        return widget

    def refresh_planner(self):
        """Haftalık hedef kartları ve görevler; zamanlayıcıya dokunmadan yenilenir."""
        self.paint_habit_cards()
        self.refresh_habit_manage()
        if self.stack.currentIndex() == 5:
            self.refresh_habit_accounts(self._account_window)
        self.refresh_upcoming()
        if self.stack.currentIndex() == 6:
            self.refresh_tasks()
        self.fit_pages()

    # ---- Genel Bakış: haftalık hedef kartları -------------------------------------------
    def build_habit_cards(self, start, columns):
        """Hedef kartlarının arkasına haftalık hedef kartlarını ekler (aynı ızgara)."""
        self._habit_cards = {}
        for offset, summary in enumerate(self.habit_summaries()):
            index = start + offset
            card = GlowCard(summary['color'])
            card.setObjectName('glass')
            card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            v = QVBoxLayout(card)
            v.setContentsMargins(18, 18, 18, 16)
            v.setSpacing(8)
            ring = Ring(124)
            v.addWidget(ring, 0, Qt.AlignmentFlag.AlignHCenter)
            name = label(summary['name'], 'goalname')
            name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            name.setWordWrap(True)
            v.addWidget(name)
            amount = label('', 'muted')
            amount.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            amount.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            v.addWidget(amount)
            state = label('', 'pill')
            state.setAlignment(Qt.AlignmentFlag.AlignCenter)
            state.setFixedHeight(28)
            v.addSpacing(2)
            v.addWidget(state, 0, Qt.AlignmentFlag.AlignHCenter)
            advice = label(' ', 'rowhint')
            advice.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
            advice.setWordWrap(True)
            advice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            v.addWidget(advice)
            v.addStretch()
            action = button('Bugün yaptım', lambda checked=False, h=summary['id']: self.toggle_habit_today(h), True)
            action.setMinimumHeight(40)
            v.addWidget(action)
            self._habit_cards[summary['id']] = {'card': card, 'ring': ring, 'amount': amount, 'state': state,
                                                'advice': advice, 'button': action}
            self.goal_grid.addWidget(card, index // columns, index % columns)
        self.paint_habit_cards()

    def paint_habit_cards(self):
        for summary in self.habit_summaries():
            card = getattr(self, '_habit_cards', {}).get(summary['id'])
            if not card:
                continue
            week = summary['week']
            card['ring'].set_state(week['count'] / week['target'], f"{week['count']}/{week['target']}", 'BU HAFTA',
                                   week['done'], summary['color'])
            card['amount'].setText(f"Haftada {summary['per_week']} gün · {summary['month']['name']}: {summary['month']['count']} kez")
            text, tone = week_state(summary)
            card['state'].setText(text)
            card['state'].setStyleSheet(f"QLabel {{background:{TINT[tone]};color:{'#C3CCD8' if tone == MUTED else tone};"
                                        "border-radius:14px;padding:0 14px;font-size:13px;font-weight:800;}")
            streak = summary['streak']
            remaining = 7 - self.planner_today().weekday()          # bugün dahil haftada kalan gün
            card['advice'].setText(f'{streak} haftadır üst üste hedef tuttu' if streak >= 2 else
                                   ('Bugün haftanın son günü' if remaining == 1 else f'Haftanın bitmesine {remaining} gün (bugün dahil)'))
            done = summary['today_done']
            card['button'].setText('Bugün yapıldı' if done else 'Bugün yaptım')
            card['button'].setObjectName('' if done else 'primary')
            card['button'].setToolTip('Yanlışlıkla bastıysan geri almak için tekrar tıkla.' if done else
                                      'Bugünü yapıldı olarak işaretler.')
            card['button'].style().unpolish(card['button'])
            card['button'].style().polish(card['button'])

    # ---- Genel Bakış: yaklaşan görevler -------------------------------------------------
    def build_upcoming(self, body):
        frame, layout = panel()
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(label('Görevler', 'subtitle'))
        self.upcoming_caption = label('', 'muted')
        head.addWidget(self.upcoming_caption)
        head.addStretch()
        add = button('+ Görev', self.add_task)
        add.setObjectName('ghost')
        head.addWidget(add)
        all_tasks = button('Tümü', lambda: self.show_page(6))
        all_tasks.setObjectName('ghost')
        head.addWidget(all_tasks)
        layout.addLayout(head)
        self.upcoming_layout = QVBoxLayout()
        self.upcoming_layout.setSpacing(4)
        layout.addLayout(self.upcoming_layout)
        body.addWidget(frame)

    def refresh_upcoming(self):
        if not hasattr(self, 'upcoming_layout'):
            return
        now, today = datetime.now(), self.planner_today()
        groups = group_tasks(self.repo.list_tasks(), now, today)
        soon = today + timedelta(days=3)
        shown = groups['overdue'] + groups['today'] + groups['tomorrow'] + \
            [t for t in groups['week'] + groups['later'] if date.fromisoformat(t['due_date']) <= soon]
        signature = repr([(t['id'], t['title'], t['due_date'], t['due_time'], t['category']) for t in shown]) + \
            today.isoformat() + str(now.hour)
        if signature == self._signatures.get('upcoming') and self.upcoming_layout.count():
            return
        self._signatures['upcoming'] = signature
        self.clear_layout(self.upcoming_layout)
        late = len(groups['overdue'])
        self.upcoming_caption.setText(('geciken ve önümüzdeki 3 gün' + (f' · {late} geciken' if late else ''))
                                      if shown else '')
        if not shown:
            self.upcoming_layout.addWidget(label('Yaklaşan görev yok. + Görev ile ders ya da iş teslimlerini ekleyebilirsin.', 'muted'))
        for task in shown[:6]:
            self.upcoming_layout.addLayout(self.task_row(task, now, today, compact=True))
        if len(shown) > 6:
            self.upcoming_layout.addWidget(label(f'+{len(shown) - 6} görev daha · Tümü\'ne bak', 'muted'))

    # ---- Görev satırı ve işlemler --------------------------------------------------------
    def task_row(self, task, now, today, compact=False):
        row = QHBoxLayout()
        row.setSpacing(10)
        box = QCheckBox()
        box.setChecked(bool(task.get('done_at')))
        box.setToolTip('Bitti olarak işaretle')
        box.toggled.connect(lambda checked, t=task['id']: self.set_task_done(t, checked))
        row.addWidget(box)
        title = label(task['title'], 'rowtitle')
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        if task.get('done_at'):
            title.setStyleSheet('color:#6B7889;text-decoration:line-through;')
        if task.get('note'):
            title.setToolTip(task['note'])
        row.addWidget(title, 1)
        row.addWidget(chip(CATEGORY_NAMES.get(task['category'], task['category']),
                           CATEGORY_COLORS.get(task['category'], '#D5DDEA')))
        when = label(due_text(task, now, today), 'rowhint')
        late = not task.get('done_at') and task_due(task) < now
        when.setStyleSheet(f'color:{ROSE};font-weight:700;' if late else '')
        when.setMinimumWidth(110 if compact else 150)
        when.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(when)
        if not compact:
            edit = button('Düzenle', lambda checked=False, t=task: self.edit_task(t))
            edit.setObjectName('ghost')
            row.addWidget(edit)
            remove = button('Sil', lambda checked=False, t=task: self.delete_task(t))
            remove.setObjectName('ghost')
            row.addWidget(remove)
        return row

    def add_task(self):
        if TaskDialog(self.repo, self, today=self.planner_today()).exec():
            self.refresh_planner()

    def edit_task(self, task):
        if TaskDialog(self.repo, self, task).exec():
            self.refresh_planner()

    def delete_task(self, task):
        if confirm(self, 'Görevi Sil', f"\"{task['title']}\" silinsin mi?"):
            self.repo.delete_task(task['id'])
            self.refresh_planner()

    def set_task_done(self, task_id, done):
        self.repo.set_task_done(task_id, done)
        # Satır işaret kutusunun kendi sinyalinde silinmesin: yenileme olay döngüsüne bırakılır.
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self.refresh_planner)

    # ---- Görevler sayfası ----------------------------------------------------------------
    def build_tasks(self):
        _, outer = self.page()
        self.heading(outer, 'Görevler', 'Ders, iş ve kişisel işlerin son tarihleri. Dağı ve Hesap\'ı etkilemez.')
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(button('+ Görev Ekle', self.add_task, True))
        self.task_summary_label = label('', 'soft')
        self.task_summary_label.setWordWrap(True)
        self.task_summary_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        row.addWidget(self.task_summary_label, 1)
        outer.addLayout(row)
        self.task_groups = QVBoxLayout()
        self.task_groups.setSpacing(14)
        outer.addLayout(self.task_groups)
        outer.addStretch()

    def refresh_tasks(self):
        now, today = datetime.now(), self.planner_today()
        tasks = self.repo.list_tasks()
        summary = task_summary(tasks, today)
        month, year = summary['month'], summary['year_stats']
        parts = [f"{summary['month_name']}: {month['done']} görev bitti"
                 + (f", {month['on_time']} tanesi zamanında" if month['done'] else ''),
                 f"{summary['year']}: {year['done']} görev"]
        if summary['open']:
            parts.append(f"{summary['open']} açık görev" + (f" ({summary['overdue']} geciken)" if summary['overdue'] else ''))
        self.task_summary_label.setText(' · '.join(parts))
        self.clear_layout(self.task_groups)
        groups = group_tasks(tasks, now, today)
        if not tasks:
            self.task_groups.addWidget(label('Henüz görev yok. + Görev Ekle ile ödev, teslim ya da toplantı ekleyebilirsin.', 'muted'))
            return
        for key, title in GROUP_TITLES:
            items = groups[key]
            if not items:
                continue
            frame, layout = panel()
            layout.setContentsMargins(20, 14, 20, 14)
            layout.setSpacing(6)
            head = QHBoxLayout()
            head.addWidget(label(title, 'subtitle'))
            count = label(str(len(items)), 'chip')
            if key == 'overdue':
                count.setStyleSheet(f'color:{ROSE};')
            head.addWidget(count)
            head.addStretch()
            layout.addLayout(head)
            for task in items[:20] if key == 'done' else items:
                layout.addLayout(self.task_row(task, now, today))
            if key == 'done' and len(items) > 20:
                layout.addWidget(label(f'… ve {len(items) - 20} eski görev', 'muted'))
            self.task_groups.addWidget(frame)

    def check_task_reminders(self):
        """Son gün sabahı (08:00'den sonra ilk fırsatta) ve saatli görevlerde 1 saat önce bildirim."""
        now = datetime.now()
        today = now.date()
        sent = self.repo.get_setting('task_reminders') or {}
        if not isinstance(sent, dict) or sent.get('date') != today.isoformat():
            sent = {'date': today.isoformat(), 'keys': []}
        keys = set(sent.get('keys', []))
        before = set(keys)
        for task in self.repo.list_tasks():
            if task.get('done_at'):
                continue
            due_day = date.fromisoformat(task['due_date'])
            if due_day == today and now.hour >= 8 and f"{task['id']}:gun" not in keys:
                keys.add(f"{task['id']}:gun")
                self.notify('Bugün son gün', task['title'] + (f" · {task['due_time']}" if task.get('due_time') else ''))
            if task.get('due_time') and timedelta(0) <= task_due(task) - now <= timedelta(hours=1) \
                    and f"{task['id']}:saat" not in keys:
                keys.add(f"{task['id']}:saat")
                self.notify('1 saat kaldı', task['title'])
        if keys != before:
            self.repo.set_setting('task_reminders', {'date': today.isoformat(), 'keys': sorted(keys)})

    # ---- Hedefler: haftalık hedefler ----------------------------------------------------
    def build_habit_manage(self, outer):
        self.habit_title = label('Haftalık hedefler', 'subtitle')
        self.habit_title.hide()
        outer.addWidget(self.habit_title)
        self.habit_layout = QGridLayout()
        self.habit_layout.setSpacing(14)
        outer.addLayout(self.habit_layout)

    def refresh_habit_manage(self):
        if not hasattr(self, 'habit_layout'):
            return
        archived = self.archived_cb.isChecked() if hasattr(self, 'archived_cb') else False
        summaries = [s for s in self.habit_summaries(True) if archived or not s['archived']]
        today = self.planner_today()
        signature = repr([(s['id'], s['name'], s['color'], s['per_week'], s['archived'], s['total'],
                           sorted(s['week']['days'])) for s in summaries]) + today.isoformat()
        if signature == self._signatures.get('habits') and (self.habit_layout.count() or not summaries):
            return
        self._signatures['habits'] = signature
        self.clear_layout(self.habit_layout)
        self.habit_title.setVisible(bool(summaries))
        for index, summary in enumerate(summaries):
            self.habit_layout.addWidget(self.habit_panel(summary, today), index // 2, index % 2)
        for column in range(2):
            self.habit_layout.setColumnStretch(column, 1)

    def habit_panel(self, s, today):
        frame, layout = panel()
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(8)
        dot = label('')
        dot.setFixedSize(10, 10)
        dot.setStyleSheet(f"background:{s['color']};border-radius:5px;")
        head.addWidget(dot)
        name = label(s['name'], 'cardtitle')
        name.setWordWrap(True)
        head.addWidget(name, 1)
        head.addWidget(chip(f"Haftada {s['per_week']} gün", s['color']))
        if s['archived']:
            head.addWidget(label('Arşivde', 'chip'))
        layout.addLayout(head)
        layout.addWidget(label(f"{s['start']:%d.%m.%Y} başladı · son 5 hafta (güne tıklayıp düzeltebilirsin)", 'muted'))
        # Son 5 hafta: pazartesi–pazar; yapılan günler hedefin renginde.
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(5)
        for column, name_text in enumerate(SHORT):
            head_label = label(name_text, 'rowhint')
            head_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(head_label, 0, column)
        days = self.repo.habit_days(s['id'])
        first = today - timedelta(days=today.weekday()) - timedelta(weeks=4)
        for week in range(5):
            monday = first + timedelta(weeks=week)
            count = 0
            for column in range(7):
                day = monday + timedelta(days=column)
                cell = QPushButton('')
                cell.setFixedSize(26, 26)
                active = s['start'] <= day <= today and not s['archived']
                is_done = day in days
                count += is_done
                color = s['color'] if is_done else ('#3A4658' if s['start'] <= day <= today else '#1A2330')
                edge = '#FFFFFF' if day == today else '#2A3644'
                cell.setStyleSheet(f'QPushButton {{background:{color};border:1px solid {edge};border-radius:6px;padding:0;}}')
                cell.setToolTip(f"{day:%d.%m.%Y} · " + ('yapıldı' if is_done else ('yapılmadı' if active else 'kayıt yok')))
                cell.setAccessibleName(f"{s['name']} {day:%d.%m.%Y} {'yapıldı' if is_done else 'yapılmadı'}")
                cell.setEnabled(active)
                if active:
                    cell.setCursor(Qt.CursorShape.PointingHandCursor)
                    cell.clicked.connect(lambda checked=False, h=s['id'], d=day, v=not is_done: self.mark_habit_day(h, d, v))
                grid.addWidget(cell, week + 1, column)
            mark = label(f"{count}/{s['per_week']}" + (' tamam' if count >= s['per_week'] else ''), 'rowhint')
            if count >= s['per_week']:
                mark.setStyleSheet(f'color:{ACCENT};font-weight:800;')
            grid.addWidget(mark, week + 1, 7)
        grid.setColumnStretch(8, 1)
        layout.addLayout(grid)
        stats = QHBoxLayout()
        stats.setSpacing(18)
        text, tone = week_state(s)
        stats.addLayout(self.stat_box('Bu hafta', f"{s['week']['count']} / {s['per_week']}", tone if tone != MUTED else None))
        stats.addLayout(self.stat_box(f"Bu ay ({s['month']['name']})", f"{s['month']['count']} kez"))
        stats.addLayout(self.stat_box(f"Bu yıl ({s['year']['year']})", f"{s['year']['count']} kez"))
        stats.addLayout(self.stat_box('Seri', f"{s['streak']} hafta"))
        if s['month']['weeks']:
            stats.addLayout(self.stat_box('Bu ay tutan hafta', f"{s['month']['weeks_hit']} / {s['month']['weeks']}"))
        stats.addStretch()
        layout.addLayout(stats)
        history = [f"{m['name']}: {m['count']} kez" + (f" ({m['weeks_hit']}/{m['weeks']} hafta)" if m['weeks'] else '')
                   for m in s['months'][:6]]
        if history:
            past = label(' · '.join(history), 'rowhint')
            past.setWordWrap(True)
            past.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            layout.addWidget(past)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        if s['archived']:
            buttons.addWidget(button('Arşivden Çıkar', lambda checked=False, h=s['id']: self.archive_habit(h, False), True))
        else:
            buttons.addWidget(button('Düzenle', lambda checked=False, h=s['id']: self.edit_habit(h)))
        buttons.addStretch()
        if not s['archived']:
            archive = button('Arşivle', lambda checked=False, h=s['id']: self.archive_habit(h, True))
            archive.setObjectName('ghost')
            buttons.addWidget(archive)
        remove = button('Sil', lambda checked=False, h=s['id']: self.delete_habit(h))
        remove.setObjectName('ghost' if not s['archived'] else 'danger')
        buttons.addWidget(remove)
        layout.addLayout(buttons)
        return frame

    def mark_habit_day(self, habit_id, day, done):
        try:
            self.repo.set_habit_day(habit_id, day, done)
        except Exception as exc:
            info(self, 'Kaydedilemedi', str(exc))
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self.refresh_planner)

    def edit_habit(self, habit_id):
        habit = self.repo.get_habit(habit_id)
        if habit and HabitDialog(self.repo, habit, self).exec():
            self._signatures.pop('goals', None)
            self.refresh()

    def archive_habit(self, habit_id, archived):
        habit = self.repo.get_habit(habit_id)
        if habit and (not archived or confirm(self, 'Hedefi Arşivle', f"{habit['name']} arşivlensin mi? Kayıtları korunur.")):
            self.repo.set_habit_archived(habit_id, archived)
            self._signatures.pop('goals', None)
            self.refresh()

    def delete_habit(self, habit_id):
        habit = self.repo.get_habit(habit_id)
        if not habit:
            return
        count = len(self.repo.habit_days(habit_id))
        if not confirm(self, 'Hedefi Sil', f"{habit['name']} ve {count} günlük kaydı kalıcı olarak silinsin mi?\n\n"
                       "Silmeden önce bütün verilerin bir yedeği yedek klasörüne kaydedilir."):
            return
        try:
            safe = ''.join(ch if ch.isalnum() else '-' for ch in habit['name'])[:30].strip('-') or 'hedef'
            self.backups.manual_backup(self.backups.directory / f"silme-oncesi-{safe}-{datetime.now():%Y%m%d-%H%M%S}.sqlite3")
            self.repo.delete_habit(habit_id)
        except Exception as exc:
            info(self, 'Silinemedi', str(exc))
        self._signatures.pop('goals', None)
        self.refresh()
