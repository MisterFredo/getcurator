"""Resumable media collection shared by the API and scheduled runner."""
from __future__ import annotations
import hashlib
import json
import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from fastapi import HTTPException
from google.api_core.exceptions import NotFound, PreconditionFailed
from config import BQ_PROJECT, BQ_DATASET
from utils.gcs import bucket
from utils.bigquery_utils import query_bq
from core.library.company_watch_library import document_lock
from core.discovery.service import scan_source
from core.discovery.linkedin_brightdata_service import scan as linkedin_scan

log = logging.getLogger(__name__)
BASE = f'{BQ_PROJECT}.{BQ_DATASET}'
ROOT = 'cockpit-media/' + hashlib.sha256(BASE.encode()).hexdigest()
TERMINAL = {'COMPLETE', 'FAILED'}
MANUAL = {'MANUAL', 'PDF_MANUAL', 'NEWSLETTER_MANUAL', 'LINKEDIN_PROFILE'}


def now(): return datetime.now(timezone.utc)
def stamp(): return now().isoformat()


def read(path, default=None):
    for _ in range(3):
        blob = bucket.blob(ROOT + '/' + path)
        try: blob.reload()
        except NotFound: return default
        generation = int(blob.generation)
        try:
            return json.loads(bucket.blob(blob.name, generation=generation).download_as_text(if_generation_match=generation))
        except (NotFound, PreconditionFailed): continue
    raise HTTPException(409, 'Suivi momentanément indisponible')


def write(path, value):
    blob = bucket.blob(ROOT + '/' + path)
    blob.cache_control = 'private, no-store, max-age=0'
    blob.upload_from_string(json.dumps(value, ensure_ascii=False), content_type='application/json')


def lock(): return document_lock('cockpit-media-' + hashlib.sha256(BASE.encode()).hexdigest())


def job_path(job):
    try: uuid.UUID(job)
    except (ValueError, TypeError): raise HTTPException(400, 'Identifiant de collecte invalide')
    return 'jobs/' + job + '.json'


def get_job(job):
    value = read(job_path(job))
    if value is None: raise HTTPException(404, 'Collecte introuvable')
    return value


def scheduled_id(scope, occurrence_key):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f'getcurator:scheduled-media:{BASE}:{scope}:{occurrence_key}'))


def launch(scope, *, occurrence_key=None):
    if scope not in {'ALL', 'WEB', 'LINKEDIN'}: raise HTTPException(400, 'Périmètre invalide')
    with lock():
        index = read('index.json', {'jobs': []})
        # Recover an interruption between index reservation and job persistence.
        reservation = index.pop('reservation', None)
        if reservation:
            reserved_id = reservation['id_job']
            if read(job_path(reserved_id)) is None:
                write(job_path(reserved_id), reservation)
            index['jobs'] = ([reserved_id] + [key for key in index['jobs'] if key != reserved_id])[:30]
            write('index.json', index)
        job_id = scheduled_id(scope, occurrence_key) if occurrence_key else str(uuid.uuid4())
        if occurrence_key:
            old = read(job_path(job_id))
            if old:
                return {**old, 'reused': True}
        for key in index['jobs']:
            old = get_job(key)
            if old['status'] not in {'COMPLETE', 'PARTIAL'}:
                if old['scope'] != scope:
                    raise HTTPException(409, 'Une collecte Médias est déjà active ; reprendre son suivi avant un autre périmètre')
                return {**old, 'reused': True}
        sources = query_bq(f"SELECT SOURCE_ID, NAME, ACQUISITION_MODE FROM `{BASE}.RATECARD_SOURCE` WHERE NULLIF(TRIM(DOMAIN),'') IS NOT NULL")
        unique = {}
        for source in sources:
            mode = (source.get('ACQUISITION_MODE') or '').upper()
            if not mode or mode in MANUAL: continue
            linked = mode == 'LINKEDIN_BRIGHTDATA'
            if (scope == 'WEB' and linked) or (scope == 'LINKEDIN' and not linked): continue
            unique[source['SOURCE_ID']] = {'id_source': source['SOURCE_ID'], 'name': source['NAME'], 'linkedin': linked, 'status': 'PENDING', 'new': 0}
        if not unique: raise HTTPException(400, 'Aucune source automatique dans ce périmètre')
        job = {'id_job': job_id, 'scope': scope, 'status': 'RUNNING', 'created_at': stamp(),
               'updated_at': stamp(), 'sources': list(unique.values())}
        if occurrence_key: job['occurrence_key'] = occurrence_key
        index['reservation'] = job
        write('index.json', index)
        write(job_path(job_id), job)
        index.pop('reservation', None)
        index['jobs'] = ([job_id] + index['jobs'])[:30]
        write('index.json', index)
        return {**job, 'reused': False}


def list_jobs():
    return {'jobs': [get_job(key) for key in read('index.json', {'jobs': []})['jobs'][:1]]}


class Lease:
    def __init__(self):
        self.token = str(uuid.uuid4()); self.generation = None; self.expiry = now()
        self.stop = threading.Event(); self.lost = False; self.thread = None
    @property
    def valid(self): return self.generation is not None and not self.lost and now() < self.expiry
    def save(self, generation):
        self.expiry = now() + timedelta(minutes=5)
        blob = bucket.blob(ROOT + '/lease.json')
        blob.upload_from_string(json.dumps({'owner': self.token, 'expires': self.expiry.isoformat()}), content_type='application/json', if_generation_match=generation)
        self.generation = int(blob.generation)
    def renew(self):
        while not self.stop.wait(30):
            try: self.save(self.generation)
            except Exception:
                self.lost = True; log.exception('Media lease renewal failed'); return
    def __enter__(self):
        blob = bucket.blob(ROOT + '/lease.json'); expected = 0
        try:
            blob.reload(); expected = int(blob.generation)
            value = json.loads(bucket.blob(blob.name, generation=expected).download_as_text(if_generation_match=expected))
            if datetime.fromisoformat(value['expires']) > now(): return self
        except NotFound: pass
        except PreconditionFailed: return self
        try: self.save(expected)
        except PreconditionFailed: return self
        self.thread = threading.Thread(target=self.renew, daemon=True); self.thread.start(); return self
    def __exit__(self, *args):
        self.stop.set()
        if self.thread: self.thread.join(timeout=2)
        if self.generation is not None:
            try: bucket.blob(ROOT + '/lease.json').delete(if_generation_match=self.generation)
            except (NotFound, PreconditionFailed): pass


def step_source(row):
    result = dict(row)
    try:
        if row['linkedin']:
            response = linkedin_scan(row['id_source'], start=row['status'] == 'PENDING',
                                     request_key=row.get('request_key'), request_started_at=row.get('request_started_at'))
            status = response['status']
            if status in {'RUNNING', 'STARTING'}:
                result.update(status='RUNNING', next_poll=(now() + timedelta(seconds=10)).isoformat())
                result.setdefault('started_at', stamp())
                if now() - datetime.fromisoformat(result['started_at']) > timedelta(minutes=30):
                    result.update(status='FAILED', error='Attente fournisseur supérieure à 30 minutes ; reprendre le snapshot existant')
            elif status in {'COMPLETE', 'ok'}:
                if row.get('request_key') and response.get('request_key') and row['request_key'] != response['request_key']:
                    # An older in-flight snapshot was drained first. Only the
                    # next PENDING step may start our distinct requested passage.
                    result.update(status='PENDING', started_at=stamp())
                else:
                    result.update(status='COMPLETE', new=response.get('discovered_urls', 0), warnings=response.get('warnings', []))
            else: result.update(status='FAILED', error=response.get('message') or status)
        else:
            # Recheck the mode so a source reconfigured after launch cannot
            # cause a paid Bright Data trigger from a WEB occurrence.
            from core.discovery.service import get_source_for_scan
            current = get_source_for_scan(row['id_source'])
            mode = (current or {}).get('ACQUISITION_MODE') or ''
            if mode.upper() == 'LINKEDIN_BRIGHTDATA' or mode.upper() in MANUAL or not mode:
                raise ValueError('Le mode de la source a changé ; collecte Web non exécutée.')
            response = scan_source(row['id_source'], allow_linkedin=False)
            result.update(status='COMPLETE', new=response.get('discovered_urls', 0))
    except Exception as exc:
        log.exception('Media collection failed source=%s', row['id_source'])
        result.update(status='FAILED', error=str(exc.detail) if isinstance(exc, HTTPException) else str(exc))
    return result


def tick_job(job_id):
    """One finite step under the same renewable lease as the API drain."""
    with Lease() as lease:
        if not lease.valid: return get_job(job_id)
        job = get_job(job_id)
        if job['status'] != 'RUNNING': return job
        pending = [{**row, 'request_key': row.get('request_key') or f"media:{job_id}:{row['id_source']}",
                    'request_started_at': row.get('request_started_at') or job['created_at']}
                   for row in job['sources'] if row['status'] not in TERMINAL]
        running = [row for row in pending if row['status'] == 'RUNNING']
        due = [row for row in running if not row.get('next_poll') or datetime.fromisoformat(row['next_poll']) <= now()]
        due += [row for row in pending if row['status'] == 'PENDING'][:max(0, 3-len(running))]
        if not due and pending: return job
        # Web insertion uses a read-then-append URL deduplication path. Keep
        # only one Web source per step; LinkedIn polling remains bounded at 3.
        selected = []
        web_selected = False
        for row in due:
            if not row['linkedin']:
                if web_selected: continue
                web_selected = True
            selected.append(row)
            if len(selected) == 3: break
        with ThreadPoolExecutor(max_workers=3) as pool:
            updates = list(pool.map(step_source, selected))
        if not lease.valid: return get_job(job_id)
        with lock():
            latest = get_job(job_id)
            mapped = {row['id_source']: row for row in updates}
            latest['sources'] = [mapped.get(row['id_source'], row) for row in latest['sources']]
            latest['updated_at'] = stamp()
            if all(row['status'] in TERMINAL for row in latest['sources']):
                latest['status'] = 'PARTIAL' if any(row['status'] == 'FAILED' for row in latest['sources']) else 'COMPLETE'
            write(job_path(job_id), latest)
        return latest


def drain():
    """Legacy API worker; the scheduled runner uses finite tick_job calls."""
    pause = threading.Event()
    try:
        while True:
            active = next((job for job in list_jobs()['jobs'] if job['status'] == 'RUNNING'), None)
            if active is None: return
            tick_job(active['id_job'])
            pause.wait(1)
    except Exception:
        log.exception('Media execution interrupted; progress preserved for resume')
