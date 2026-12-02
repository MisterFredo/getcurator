"""GCS-backed state and renewable cross-process leases, scoped by BQ dataset."""
import hashlib
import json
import logging
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from google.api_core.exceptions import NotFound, PreconditionFailed
from config import BQ_PROJECT, BQ_DATASET
from utils.gcs import bucket
from core.library.company_watch_library import document_lock

log = logging.getLogger(__name__)
BASE = f"{BQ_PROJECT}.{BQ_DATASET}"
ROOT = "automation-v1/" + hashlib.sha256(BASE.encode()).hexdigest()
TERMINAL = {"COMPLETE", "PARTIAL", "NEEDS_ATTENTION"}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def read(path, default=None):
    for _ in range(4):
        blob = bucket.blob(ROOT + "/" + path)
        try:
            blob.reload()
            generation = int(blob.generation)
            return json.loads(bucket.blob(blob.name, generation=generation).download_as_text(if_generation_match=generation))
        except NotFound:
            return default
        except PreconditionFailed:
            continue
    raise RuntimeError("Lecture du suivi en concurrence ; réessayer.")


def write(path, value, *, create=False):
    blob = bucket.blob(ROOT + "/" + path)
    blob.cache_control = "private, no-store, max-age=0"
    options = {"if_generation_match": 0} if create else {}
    blob.upload_from_string(json.dumps(value, ensure_ascii=False, allow_nan=False), content_type="application/json", **options)


def identifier(kind, period):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"getcurator:automation:{BASE}:{kind}:{period}"))


def _index(job):
    with document_lock("automation-index-" + hashlib.sha256(BASE.encode()).hexdigest()):
        rows = read("index.json", [])
        row = {key: job.get(key) for key in ("id", "kind", "period", "status", "created_at", "updated_at")}
        rows = [row] + [old for old in rows if old["id"] != job["id"]]
        # Never evict unfinished work. Keep 100 terminal occurrences for the UI.
        unfinished = [old for old in rows if old["status"] not in TERMINAL]
        finished = [old for old in rows if old["status"] in TERMINAL][:100]
        write("index.json", sorted(unfinished + finished, key=lambda x: x["created_at"], reverse=True))


def save(job, lease):
    lease.check()
    job["updated_at"] = stamp()
    write("jobs/" + job["id"] + ".json", job)
    _index(job)


def get(job_id):
    job_id = str(uuid.UUID(job_id))
    result = read("jobs/" + job_id + ".json")
    if result is None:
        raise LookupError("Traitement introuvable.")
    return result


def create(kind, period, origin="manual"):
    job_id = identifier(kind, period)
    path = "jobs/" + job_id + ".json"
    job = {"id": job_id, "kind": kind, "period": period, "origin": origin,
           "status": "QUEUED", "created_at": stamp(), "updated_at": stamp(),
           "items": [], "initialized": False, "preflight": {}, "resume_seen": None}
    try:
        write(path, job, create=True)
    except PreconditionFailed:
        job = get(job_id)
    _index(job)
    return job


def resume(job_id):
    job = get(job_id)
    # Separate control object: API never overwrites the runner's state.
    write("resume/" + job["id"] + ".json", {"token": str(uuid.uuid4()), "at": stamp()})
    _index({**job, "status": "QUEUED"})
    return job


def jobs():
    return read("index.json", [])


def public(job):
    counts = {}
    for item in job["items"]:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    return {**job, "counts": counts}


class Busy(RuntimeError):
    pass


class Lease:
    def __init__(self, key):
        self.key = key
        self.path = ROOT + "/leases/" + hashlib.sha256(key.encode()).hexdigest() + ".json"
        self.generation = None
        self.owner = str(uuid.uuid4())
        self.expiry = None
        self.stop = threading.Event()
        self.lost = False
        self.thread = None

    def _save(self, expected):
        expiry = datetime.now(timezone.utc) + timedelta(minutes=5)
        blob = bucket.blob(self.path)
        blob.upload_from_string(json.dumps({"owner": self.owner, "expires": expiry.isoformat()}),
                                content_type="application/json", if_generation_match=expected)
        self.generation, self.expiry = int(blob.generation), expiry

    def _renew(self):
        while not self.stop.wait(30):
            try:
                self._save(self.generation)
            except Exception:
                self.lost = True
                log.exception("Automation lease lost: %s", self.key)
                return

    def check(self):
        if self.lost or self.generation is None or datetime.now(timezone.utc) >= self.expiry:
            raise Busy("Bail de traitement perdu ; reprise au prochain passage.")

    def __enter__(self):
        blob = bucket.blob(self.path)
        expected = 0
        try:
            blob.reload()
            expected = int(blob.generation)
            value = json.loads(bucket.blob(blob.name, generation=expected).download_as_text(if_generation_match=expected))
            if datetime.fromisoformat(value["expires"]) > datetime.now(timezone.utc):
                raise Busy("Traitement déjà pris en charge.")
        except NotFound:
            pass
        except PreconditionFailed as exc:
            raise Busy("Traitement déjà pris en charge.") from exc
        try:
            self._save(expected)
        except PreconditionFailed as exc:
            raise Busy("Traitement déjà pris en charge.") from exc
        self.thread = threading.Thread(target=self._renew, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=3)
        if self.generation is not None:
            try:
                bucket.blob(self.path).delete(if_generation_match=self.generation)
            except (NotFound, PreconditionFailed):
                pass


@contextmanager
def report_execution(production_id):
    """Share four execution slots between API workers and scheduled execution."""
    with Lease("monthly-report/" + production_id) as report:
        slot = None
        for index in range(4):
            candidate = Lease("monthly-slot/" + str(index))
            try:
                candidate.__enter__()
            except Busy:
                continue
            slot = candidate
            break
        if slot is None:
            raise Busy("Les quatre créneaux Monthly sont occupés.")
        try:
            yield report
            report.check()
            slot.check()
        finally:
            slot.__exit__(None, None, None)
