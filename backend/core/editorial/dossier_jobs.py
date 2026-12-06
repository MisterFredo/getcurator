import json
import logging
from uuid import uuid4
from core.automation.store import Lease, Busy
from core.editorial import dossiers
from core.editorial.repository import PREFIX, _rows

TABLE = f'{PREFIX}_DOSSIER_JOB'
logger = logging.getLogger(__name__)


def latest():
    rows = _rows(f'SELECT ID_JOB AS id, TO_JSON_STRING(STATE) AS state FROM `{TABLE}` ORDER BY CREATED_AT DESC, ID_JOB DESC LIMIT 1', {})
    return dict(json.loads(rows[0]['state']), id=rows[0]['id']) if rows else None


def save(job):
    _rows(f'UPDATE `{TABLE}` SET STATE=PARSE_JSON(@state), UPDATED_AT=CURRENT_TIMESTAMP() WHERE ID_JOB=@id', {'id':job['id'], 'state':json.dumps(job, ensure_ascii=False)})


def start():
    with Lease('editorial-dossier-backfill-start'):
        job = latest()
        if job and job['status'] != 'COMPLETE':
            return job
        job = {'id':str(uuid4()), 'status':'QUEUED', 'phase':'prepare', 'cursor':0, 'total':0, 'missing':[], 'error':None}
        _rows(f'INSERT INTO `{TABLE}` (ID_JOB,STATE,CREATED_AT,UPDATED_AT) VALUES (@id,PARSE_JSON(@state),CURRENT_TIMESTAMP(),CURRENT_TIMESTAMP())', {'id':job['id'],'state':json.dumps(job)})
        return job


def run(job_id):
    from core.editorial.review_history import read_review
    try:
        with Lease('editorial-dossier-backfill-worker') as lease:
            job = latest()
            if not job or job['id'] != job_id or job['status']=='COMPLETE':
                return
            try:
                job.update(status='RUNNING',error=None)
                save(job)
                if 'tasks' not in job:
                    retained = _rows(f'''SELECT ID_TOPIC AS topic_id,ID_REVIEW AS review_id FROM `{dossiers.DECISIONS}`
                    QUALIFY ROW_NUMBER() OVER(PARTITION BY ID_TOPIC ORDER BY UPDATED_AT DESC,CREATED_AT DESC)=1 AND STATUS='RETAINED' ''', {})
                    reviews = _rows(f'SELECT REVIEW_ID AS id FROM `{dossiers.REVIEWS}` ORDER BY WEEK_END,CREATED_AT,REVIEW_ID', {})
                    job['tasks'] = [dict(r,kind='retain') for r in retained] + [dict(r,kind='review') for r in reviews]
                    job['total'] = len(job['tasks'])
                    save(job)
                cache = {}
                while job['cursor'] < job['total']:
                    lease.check()
                    task = job['tasks'][job['cursor']]
                    job['phase'] = task['kind']
                    rid = task.get('review_id') or task['id']
                    if rid not in cache:
                        cache[rid] = read_review(rid)
                    review = cache[rid]
                    if task['kind']=='retain':
                        topic_id = task['topic_id']
                        with Lease('weekly-topic/'+topic_id):
                            current = _rows(f'''SELECT STATUS AS status FROM `{dossiers.DECISIONS}` WHERE ID_TOPIC=@topic ORDER BY UPDATED_AT DESC,CREATED_AT DESC LIMIT 1''', {'topic':topic_id})
                            if current and current[0]['status']=='RETAINED':
                                topic = next((d for d in (review or {}).get('dossiers',[]) if d['topic_id']==topic_id),None)
                                if topic:
                                    dossiers.retain(review,topic)
                                elif topic_id not in job['missing']:
                                    job['missing'].append(topic_id)
                    elif review:
                        dossiers.sync_review(review)
                    lease.check()
                    job['cursor'] += 1
                    save(job)
                job.update(status='COMPLETE',phase='done')
                save(job)
            except Exception as exc:
                logger.exception('Dossier backfill %s',job_id)
                lease.check()
                job.update(status='WAITING' if isinstance(exc,Busy) else 'FAILED',error=str(exc)[:2000])
                save(job)
    except Busy:
        # Another worker owns the job, or our lease was lost. Never overwrite its state.
        return


def public(job):
    return {k:v for k,v in job.items() if k!='tasks'} if job else None
