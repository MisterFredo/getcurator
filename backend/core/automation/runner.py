"""Finite durable rounds; one blocked profile never aborts another profile."""
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone

from core.automation import calendar, editorial_monday, store

log = logging.getLogger(__name__)
ITEM_TERMINAL = {'DONE', 'SKIPPED', 'BLOCKED'}
MAX_TECHNICAL_FAILURES = 3


def launch(kind, period=None):
    period = period or calendar.latest_due(kind)[0]
    calendar.validate_period(kind, period)
    return store.public(store.create(kind, period))


def initialize(job):
    from core.automation.adapters import active_profiles, preflight_days
    if job['initialized']:
        # Migrate existing weekly-review lots without regenerating historical days.
        if job['kind'] == 'weekly_review' and job['status'] != 'COMPLETE':
            days = preflight_days(job['kind'], job['period'])
            job['preflight'] = {day: job['preflight'].get(day, {'status': 'PENDING'}) for day in days}
        return
    if job['kind'] in {'digests', 'monthly'}:
        profiles = active_profiles()
        job['items'] = [{**profile, 'language': 'fr' if str(profile.get('language') or 'en').strip().lower() == 'fr' else 'en',
                         'status': 'PENDING', 'attempts': 0} for profile in profiles]
    elif job['kind'] in {'web', 'brightdata'}:
        job['items'] = [{'id': 'collection', 'name': 'Collecte', 'status': 'PENDING', 'attempts': 0}]
    elif job['kind'] == 'weekly_review':
        job['items'] = [{'id': 'weekly_review', 'name': 'Opportunités d’analyse',
                         'status': 'PENDING', 'attempts': 0}]
    elif job['kind'] == editorial_monday.KIND:
        job['items'] = [{'id': editorial_monday.KIND, 'name': 'File éditoriale du lundi',
                         'status': 'PENDING', 'attempts': 0}]
    job['preflight'] = {} if job['kind'] == editorial_monday.KIND else {
        day: {'status': 'PENDING'} for day in preflight_days(job['kind'], job['period'])
    }
    job['initialized'] = True


def schedule_due(at=None):
    if os.getenv('AUTOMATION_ENABLED', 'false').lower() != 'true':
        return
    at = at or calendar.current_time()
    activation = store.read('schedule.json')
    if not activation:
        # Only a short grace window on first deployment; no surprise historical mass generation.
        activation = {'activated_at': (at - timedelta(minutes=15)).isoformat(), 'cursors': {}}
        store.write('schedule.json', activation, create=True)
    for kind in calendar.KINDS:
        default_enabled = 'false' if kind in {'weekly_review', editorial_monday.KIND} else 'true'
        if os.getenv('AUTOMATION_' + kind.upper() + '_ENABLED', default_enabled).lower() != 'true':
            continue
        previous_cursor = activation['cursors'].get(kind)
        if kind == editorial_monday.KIND and not previous_cursor:
            cursor = at - timedelta(minutes=15)
        else:
            cursor = datetime.fromisoformat(previous_cursor or activation['activated_at'])
        if at < cursor:
            continue
        if kind == editorial_monday.KIND:
            period, scheduled = calendar.latest_due(kind, at)
            slots = [(period, scheduled)] if cursor < scheduled <= at else []
        else:
            slots = list(calendar.slots_between(kind, cursor, at))
        if kind in {'web', 'brightdata'} and len(slots) > 1:
            # These providers collect current feeds, not historical snapshots.
            # Do not pay for repeated identical collections after downtime.
            log.warning("Collecte %s : %d échéances regroupées dans la plus récente.", kind, len(slots))
            slots = slots[-1:]
        for period, scheduled in slots:
            calendar.validate_period(kind, period, at)
            store.create(kind, period, origin='cron')
            activation['cursors'][kind] = scheduled.isoformat()
            store.write('schedule.json', activation)
        activation['cursors'][kind] = at.isoformat()
        store.write('schedule.json', activation)


def _next(item, seconds):
    item['next_check_at'] = (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


def _due(item):
    return not item.get('next_check_at') or datetime.fromisoformat(item['next_check_at']) <= datetime.now(timezone.utc)


def _summary(job):
    preflight = list(job['preflight'].values())
    if any(row['status'] == 'BLOCKED' for row in preflight):
        return 'NEEDS_ATTENTION'
    if any(row['status'] != 'DONE' for row in preflight):
        return 'WAITING'
    states = {item['status'] for item in job['items']}
    if states <= {'DONE', 'SKIPPED'}:
        return 'COMPLETE'
    if states <= ITEM_TERMINAL:
        return 'PARTIAL'
    return 'RUNNING' if states & {'RUNNING', 'SUBMITTING'} else 'WAITING'


def _resume(job):
    request = store.read('resume/' + job['id'] + '.json')
    if not request or request['token'] == job.get('resume_seen'):
        return
    job['resume_seen'] = request['token']
    job.pop('next_check_at', None)
    for item in list(job['preflight'].values()) + job['items']:
        if item['status'] == 'BLOCKED':
            item.update(status='PENDING', attempts=0, resume_report_once=True, resume_collection_once=True)
            item.pop('next_check_at', None)
            item.pop('error', None)
    # Resume cannot silently redo an uncertain synchronous paid request.
    # Its uncertain_submission marker remains until a saved result is found.


def turn(job, lease):
    from core.automation import adapters
    _resume(job)
    initialize(job)
    if not _due(job):
        return False
    if job['status'] in store.TERMINAL and not any(item['status'] == 'PENDING' for item in job['items'] + list(job['preflight'].values())):
        store.save(job, lease)  # Repair an index write interrupted after the durable job write.
        return False
    persist = lambda: store.save(job, lease)
    for day, prerequisite in job['preflight'].items():
        if prerequisite['status'] in {'DONE', 'BLOCKED'} or not _due(prerequisite):
            continue
        try:
            adapters.editorial_day(day, prerequisite)
            if prerequisite['status'] != 'DONE': _next(prerequisite, 15)
        except store.Busy as exc:
            prerequisite.update(status='WAITING', error=str(exc)); _next(prerequisite, 15)
        except Exception as exc:
            log.exception('Editorial prerequisite interrupted day=%s', day)
            prerequisite['attempts'] = prerequisite.get('attempts', 0) + 1
            prerequisite.update(status='BLOCKED' if prerequisite['attempts'] >= MAX_TECHNICAL_FAILURES else 'WAITING', error=str(exc))
            _next(prerequisite, 300)
        job['status'] = _summary(job)
        persist()
        return True
    if any(row['status'] != 'DONE' for row in job['preflight'].values()):
        job['status'] = _summary(job); _next(job, 15); persist(); return False
    candidates = [item for item in job['items'] if item['status'] not in ITEM_TERMINAL and _due(item)]
    # Bound inflight Monthly reports in the scheduled lot, in addition to shared execution slots.
    if job['kind'] == 'monthly':
        active_count = sum(item['status'] == 'RUNNING' and bool(item.get('production_id')) for item in job['items'])
        if active_count >= 4:
            candidates = [item for item in candidates if item.get('production_id')]
    if candidates:
        # Oldest turn first prevents a waiting/blocked first recipient monopolising the lot.
        item = min(candidates, key=lambda value: value.get('last_turn_at', ''))
        item['last_turn_at'] = store.stamp()
        previous_status = item['status']
        try:
            if job['kind'] in {'web', 'brightdata'}: adapters.discovery(job, item)
            elif job['kind'] == 'digests': adapters.digest(job, item, persist)
            elif job['kind'] == 'monthly': adapters.monthly(job, item, persist)
            elif job['kind'] == 'weekly_review': adapters.weekly_review(job, item, persist)
            elif job['kind'] == editorial_monday.KIND: editorial_monday.turn(job, item)
            item.pop('error', None)
            item['attempts'] = 0
            _next(item, 10)
        except adapters.Waiting as exc:
            item.update(status='WAITING', error=str(exc)); _next(item, 120)
            if 'Édito' in str(exc):
                for prerequisite in job['preflight'].values(): prerequisite['status'] = 'PENDING'
        except store.Busy as exc:
            item.update(status=previous_status if previous_status == 'RUNNING' else 'WAITING', error=str(exc)); _next(item, 15)
        except adapters.Attention as exc:
            item.update(status='BLOCKED', error=str(exc))
        except Exception as exc:
            log.exception('Scheduled item failed kind=%s profile=%s', job['kind'], item['id'])
            item['attempts'] = item.get('attempts', 0) + 1
            uncertain = item.get('uncertain_submission')
            item.update(status='BLOCKED' if uncertain or item['attempts'] >= MAX_TECHNICAL_FAILURES else 'WAITING', error=str(exc))
            _next(item, 300 * item['attempts'])
        job['status'] = _summary(job)
        persist()
        return True
    job['status'] = _summary(job)
    persist()
    return False


def tick(*, budget_seconds=480, scheduled=True, only_job=None):
    if os.getenv('AUTOMATION_PAUSED', 'false').lower() == 'true':
        return {'status': 'paused', 'steps': 0, 'errors': []}
    deadline = time.monotonic() + min(max(budget_seconds, 1), 600)
    pause = threading.Event()
    processed, infrastructure_errors = 0, []
    new_blockers = set()
    try:
        with store.Lease('runner') as lease:
            if scheduled:
                schedule_due()
                if os.getenv('AUTOMATION_ENABLED', 'false').lower() == 'true':
                    store.write('heartbeat.json', {'at': store.stamp()})
            while time.monotonic() < deadline:
                lease.check()
                rows = [{'id': only_job}] if only_job else store.jobs()
                made_progress = False
                soon = []
                for row in rows:
                    if time.monotonic() >= deadline: break
                    if not only_job and row.get('status') in store.TERMINAL: continue
                    try:
                        job = store.get(row['id'])
                        prior_blocked = {item['id'] for item in job['items'] if item['status'] == 'BLOCKED'}
                        prior_blocked |= {'day:' + day for day, state in job['preflight'].items() if state['status'] == 'BLOCKED'}
                        with store.Lease('occurrence/' + job['id']) as occurrence:
                            progressed = turn(job, occurrence)
                            processed += int(progressed)
                            made_progress |= progressed
                            after_blocked = {item['id'] for item in job['items'] if item['status'] == 'BLOCKED'}
                            after_blocked |= {'day:' + day for day, state in job['preflight'].items() if state['status'] == 'BLOCKED'}
                            new_blockers |= {(job['id'], value) for value in after_blocked - prior_blocked}
                            if job['status'] not in store.TERMINAL:
                                candidates = [item for item in job['items'] if item['status'] in {'RUNNING', 'SUBMITTING'}]
                                candidates += [item for item in job['preflight'].values() if item.get('job_id') and item['status'] == 'WAITING']
                                if candidates:
                                    dates = [item.get('next_check_at') for item in candidates if item.get('next_check_at')]
                                    if job.get('next_check_at'): dates.append(job['next_check_at'])
                                    soon += [max(1, (datetime.fromisoformat(value) - datetime.now(timezone.utc)).total_seconds()) for value in dates]
                    except store.Busy:
                        continue
                    except Exception as exc:
                        log.exception('Scheduled occurrence interrupted id=%s', row['id'])
                        infrastructure_errors.append({'id': row['id'], 'error': str(exc)})
                if not rows:
                    break
                if not made_progress:
                    if soon and min(soon) <= 30:
                        pause.wait(min(min(soon), max(0, deadline-time.monotonic())))
                        continue
                    break
                pause.wait(1)
    except store.Busy:
        return {'status': 'busy', 'steps': processed, 'errors': []}
    return {'status': 'failed' if infrastructure_errors else 'partial' if new_blockers else 'ok',
            'steps': processed, 'new_blockers': len(new_blockers), 'errors': infrastructure_errors}
