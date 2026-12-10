"""Durable search result, bounded local workers, idempotent client request IDs.

Restarted running jobs become INTERRUPTED after lease expiry; never repeat LLM
work automatically. This is result recovery, not checkpointed batch resumption.
"""
import hashlib
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4, UUID

from config import BQ_PROJECT, BQ_DATASET
from core.touch.search_models import TouchResearchBrief
from core.touch.search_service import search_touch_contents
from utils.bigquery_utils import query_bq

TABLE = f"{BQ_PROJECT}.{BQ_DATASET}.RATECARD_TOUCH_SEARCH_JOB"
logger = logging.getLogger(__name__)
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="touch-search")
_GUARD = threading.Lock()
_PENDING = set()
_INTERNAL_FIELDS = {"content_body", "signal_analytique", "mecanique_expliquee", "enjeu_strategique", "point_de_friction", "chiffres"}


def _read(user_id, job_id):
    rows = query_bq(f"""SELECT JOB_ID, USER_ID, STATUS, ERROR_MESSAGE,
      REQUEST_SHA256, TO_JSON_STRING(REQUEST_JSON) AS REQUEST_TEXT,
      TO_JSON_STRING(RESULT_JSON) AS RESULT_TEXT,
      CREATED_AT, UPDATED_AT,
      STATUS='RUNNING' AND HEARTBEAT_AT < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 10 MINUTE) AS LEASE_EXPIRED
      FROM `{TABLE}` WHERE JOB_ID=@job AND USER_ID=@user LIMIT 2""",
      {"job": str(UUID(job_id)), "user": user_id}) or []
    if len(rows) > 1:
        raise ValueError("Identifiant de recherche dupliqué ; intervention nécessaire.")
    return rows[0] if rows else None


def _public(row):
    result = json.loads(row.get("RESULT_TEXT") or "null")
    if result:
        for candidate in result.get("candidates", []):
            for field in _INTERNAL_FIELDS:
                candidate.pop(field, None)
    return {"job_id": row["JOB_ID"], "status": row["STATUS"],
            "error": row.get("ERROR_MESSAGE"),
            "search": result if row["STATUS"] == "COMPLETED" else None}


def read_search_job(user_id, job_id):
    # Expiry exposes interruption instead of an endless spinner. It never
    # requeues inference. A late worker cannot overwrite this terminal state.
    row = _read(user_id, job_id)
    if not row:
        raise LookupError("Recherche introuvable.")
    if row.get("LEASE_EXPIRED"):
        query_bq(f"""UPDATE `{TABLE}` SET STATUS='INTERRUPTED',
          ERROR_MESSAGE='Traitement interrompu : résultat non enregistré. Une nouvelle recherche explicite est nécessaire.',
          UPDATED_AT=CURRENT_TIMESTAMP()
          WHERE JOB_ID=@job AND USER_ID=@user AND STATUS='RUNNING'
          AND HEARTBEAT_AT < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 10 MINUTE)""",
          {"job": str(UUID(job_id)), "user": user_id})
        row = _read(user_id, job_id)
        if not row:
            raise LookupError("Recherche introuvable.")
    return _public(row)


def start_search_job(user_id, job_id, brief):
    job_id = str(UUID(job_id))
    if not brief.query.strip():
        raise ValueError("La demande de recherche ne peut pas être vide.")
    request = brief.model_dump(mode="json")
    encoded = json.dumps(request, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = hashlib.sha256(encoded.encode()).hexdigest()
    # Local lock prevents concurrent reservations on the current deployment.
    # Claim below is conditional as an additional guard for competing workers.
    with _GUARD:
        query_bq(f"""MERGE `{TABLE}` T
          USING (SELECT @job AS JOB_ID, @user AS USER_ID) S
          ON T.JOB_ID=S.JOB_ID AND T.USER_ID=S.USER_ID
          WHEN NOT MATCHED THEN INSERT
          (JOB_ID, USER_ID, STATUS, REQUEST_SHA256, REQUEST_JSON, CREATED_AT, UPDATED_AT)
          VALUES (@job,@user,'QUEUED',@hash,PARSE_JSON(@request),CURRENT_TIMESTAMP(),CURRENT_TIMESTAMP())""",
          {"job":job_id,"user":user_id,"hash":digest,"request":encoded})
        row = _read(user_id, job_id)
        if not row or row["REQUEST_SHA256"] != digest:
            raise ValueError("Cet identifiant correspond à une autre demande.")
        if row["STATUS"] == "QUEUED" and (user_id,job_id) not in _PENDING:
            _PENDING.add((user_id,job_id))
            try:
                _POOL.submit(_work, user_id, job_id)
            except Exception:
                _PENDING.discard((user_id,job_id))
                raise
    return _public(row)


def _heartbeat(user_id, job_id, token, stop):
    while not stop.wait(60):
        try:
            query_bq(f"""UPDATE `{TABLE}` SET HEARTBEAT_AT=CURRENT_TIMESTAMP()
              WHERE JOB_ID=@job AND USER_ID=@user AND RUN_TOKEN=@token AND STATUS='RUNNING'""",
              {"job":job_id,"user":user_id,"token":token})
        except Exception:
            logger.exception("Touch search heartbeat failed: %s", job_id)


def _claim(user_id, job_id, token):
    query_bq(f"""BEGIN TRANSACTION;
      UPDATE `{TABLE}` SET STATUS='RUNNING', RUN_TOKEN=@token,
        HEARTBEAT_AT=CURRENT_TIMESTAMP(), UPDATED_AT=CURRENT_TIMESTAMP()
      WHERE JOB_ID=@job AND USER_ID=@user AND STATUS='QUEUED';
      ASSERT @@row_count=1 AS 'TOUCH_SEARCH_ALREADY_CLAIMED';
      COMMIT TRANSACTION;""", {"job":job_id,"user":user_id,"token":token})


def _finish(user_id, job_id, token, status, result=None, error=""):
    query_bq(f"""UPDATE `{TABLE}` SET STATUS=@status,
      RESULT_JSON=PARSE_JSON(@result), ERROR_MESSAGE=NULLIF(@error,''),
      UPDATED_AT=CURRENT_TIMESTAMP()
      WHERE JOB_ID=@job AND USER_ID=@user AND RUN_TOKEN=@token AND STATUS='RUNNING';
      ASSERT @@row_count=1 AS 'TOUCH_SEARCH_STATE_CHANGED';""",
      {"job":job_id,"user":user_id,"token":token,"status":status,
       "result":json.dumps(result,ensure_ascii=False,allow_nan=False),"error":error[:2000]})


def _work(user_id, job_id):
    stop = threading.Event()
    heartbeat = None
    token = str(uuid4())
    try:
        try:
            _claim(user_id, job_id, token)
        except Exception:
            logger.exception("Touch search could not claim job: %s", job_id)
            return  # Never infer without a confirmed durable claim.
        logger.info("TOUCH_SEARCH_JOB_STARTED job_id=%s", job_id)
        heartbeat = threading.Thread(target=_heartbeat, args=(user_id,job_id,token,stop), daemon=True)
        heartbeat.start()
        row = _read(user_id, job_id)
        brief = TouchResearchBrief.model_validate(json.loads(row["REQUEST_TEXT"]))
        result = search_touch_contents(brief=brief).model_dump(mode="json")
        _finish(user_id, job_id, token, "COMPLETED", result=result)
        logger.info("TOUCH_SEARCH_JOB_RESULT_SAVED job_id=%s", job_id)
    except Exception as exc:
        logger.exception("Touch search job failed: %s", job_id)
        try:
            _finish(user_id, job_id, token, "FAILED", error=str(exc))
        except Exception:
            logger.exception("Touch search could not persist terminal state: %s", job_id)
    finally:
        stop.set()
        if heartbeat:
            heartbeat.join(timeout=1)
        with _GUARD:
            _PENDING.discard((user_id,job_id))
