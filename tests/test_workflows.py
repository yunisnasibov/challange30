"""Cross-feature histories remain usable after restart, backup and restore."""
from datetime import date,datetime,timedelta
import random

import pytest

from challenge30.backups import BackupService
from challenge30.database import Repository
from challenge30.domain import WorkdayService
from challenge30.reports import StatsService


@pytest.mark.parametrize('seed',[7,31,2026])
def test_mixed_unit_history_round_trip_after_closures_and_new_periods(tmp_path,seed):
    rng=random.Random(seed)
    start=date(2026,1,5)
    path=tmp_path/'mixed-history.sqlite3'
    repo=Repository(path)
    try:
        for challenge in repo.list_challenges():
            repo.archive_challenge(challenge['id'],effective_date=start)
        ids=[repo.add_challenge(name,unit,target,start,weekdays)
             for name,unit,target,weekdays in (
                 ('Odak','seconds',3.6,list(range(7))),
                 ('Kitap','pages',.9,[0,1,2,3,4]),
                 ('Alıştırma','items',3,list(range(7))),
                 ('Rutin','check',1,list(range(7))))]
        first_entry=None
        first_amount=None
        for offset in range(24):
            day=start+timedelta(days=offset)
            if offset==6:
                repo.edit_challenge(ids[0],unit='pages',target=.9,effective_date=day)
            if offset==14:
                repo.restart_challenge(ids[0],day)
            if offset==20:
                repo.archive_challenge(ids[2],effective_date=day)
            if offset==21:
                repo.restart_challenge(ids[2],day)
            for ident in ids:
                goal=repo.day_goal(ident,day)
                if goal is None or goal['rest']:continue
                target=goal['target']
                cuts=sorted([0,rng.random(),rng.random(),1])
                parts=[target] if goal['unit']=='check' else [target*(b-a) for a,b in zip(cuts,cuts[1:])]
                rng.shuffle(parts)
                for amount in parts:
                    entry=repo.add_entry(ident,day,amount,'Türkçe çalışma: ğışüöç')
                    if first_entry is None:first_entry=entry;first_amount=amount
                # A timed reading session is real duration, independent of pages.
                if goal['unit']=='pages':
                    instant=datetime.combine(day,datetime.min.time()).replace(hour=12)
                    repo.record_session(ident,instant,instant+timedelta(seconds=.6),.6,'Okuma süresi')
            WorkdayService(repo).close_day(datetime.combine(day,datetime.min.time()).replace(hour=18))
        repo.reopen_day(start)
        repo.delete_entry(first_entry)
        repo.add_entry(ids[0],start,first_amount+.3,'Geçmiş düzeltildi')
        repo.set_note(ids[0],start,'Düzeltilmiş gün notu')
        end=start+timedelta(days=23)
        now=datetime.combine(end+timedelta(days=1),datetime.min.time()).replace(hour=12)
        before=StatsService(repo,now=lambda:now).report(start,end)
        entries=repo.conn.execute('SELECT COUNT(*) FROM manual_entries').fetchone()[0]
        assert before['total_seconds']>0
        assert before['completed_days']>0
        assert before['missed_days']==0
        assert before['completion']==100
        summary=next(c for c in before['challenges'] if c['challenge_id']==ids[0])
        assert set(summary['actual_by_unit'])=={'seconds','pages'}
        service=BackupService(repo,tmp_path/'backups')
        backup=service.manual_backup()
        csv=service.export_csv(tmp_path/'history.csv',start,end)
        assert 'Düzeltilmiş gün notu' in csv.read_text(encoding='utf-8-sig')
        repo.close()
        repo=Repository(path)
        assert StatsService(repo,now=lambda:now).report(start,end)==before
        future=end+timedelta(days=1)
        repo.add_entry(ids[0],future,3,'Yedekten sonraki çalışma')
        service=BackupService(repo,tmp_path/'backups')
        service.restore(backup)
        assert repo.conn.execute('SELECT COUNT(*) FROM manual_entries').fetchone()[0]==entries
        assert repo.progress(ids[0],future)==0
        assert StatsService(repo,now=lambda:now).report(start,end)==before
        assert list((tmp_path/'backups').glob('kurtarma-*.sqlite3'))
    finally:repo.close()
