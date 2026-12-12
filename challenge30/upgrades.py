"""One-time data upgrades run at start-up. No Qt here, so tests can import it."""
import logging


def apply_plan_rule(repo):
    """1.6: a plan change covers the whole running period. Applied once to older data, after a safety copy."""
    try:
        if repo.get_setting('plan_rule_whole_period'):return 0
        from datetime import datetime
        from .domain import WorkdayService
        today=WorkdayService(repo).logical_day(datetime.now())
        pending=repo.conn.execute(
            "SELECT COUNT(*) FROM periods p WHERE p.start_date<=? AND p.end_date>=? AND "
            "(SELECT COUNT(*) FROM goal_versions v WHERE v.period_id=p.id)>1",(today.isoformat(),today.isoformat())).fetchone()[0]
        if pending:
            from .backups import BackupService
            service=BackupService(repo)
            service.manual_backup(service.directory/f'plan-kurali-oncesi-{datetime.now():%Y%m%d-%H%M%S}.sqlite3')
        changed=repo.apply_plans_to_whole_periods(today)
        repo.set_setting('plan_rule_whole_period',True)
        logging.getLogger(__name__).info('Plan kuralı: %s dönem bütün döneme göre yeniden kuruldu',changed)
        return changed
    except Exception:
        logging.getLogger(__name__).exception('Plan kuralı uygulanamadı')
        return 0
