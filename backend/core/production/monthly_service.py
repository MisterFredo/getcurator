"""Dedicated Monthly User orchestration using durable Production artifacts.

No provider calls in transactions. Refresh advances one durable pipeline;
GETs remain read-only. Ambiguous submissions never trigger blind resubmission.
"""
import calendar
import copy
import hashlib
import json
import logging
import threading
import time
from datetime import date, datetime, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from core.production import workflow_repository as artifacts, workflow_service as workflow
from core.production.corpus_service import _snapshot, _reference, _sha256
from core.production.digest_source import DIGEST_TABLE, EVIDENCE_FIELDS, read_digest_source
from core.production.models import ProductionPrepareRequest, ProductionPreparedCorpus, ProductionCorpusCounts
from core.production.monthly_prompt import MONTHLY_INSTRUCTIONS
from core.production.monthly_retry_policy import MAX_DOCUMENT_ATTEMPTS, document_budget
from core.production import monthly_correction_service as corrections
from core.production import monthly_simple_service as simple
from core.production.monthly_repair_contract import PROPOSAL_STAGE, CHECK_STAGE, CORRECTION_STAGES
from core.production.monthly_repository import latest_for, previous_reference
from core.production.monthly_review import refresh_review
from core.production.monthly_audit_service import start_audit as start_review, refresh_audit, AUDIT_STAGES
from core.production.monthly_repair_rules import AUDIT_REVISION
from core.production.monthly_parallel_review import (
    BATCH_STAGE, start_parallel_review, refresh_parallel_review, progress as review_progress,
)
from core.production import monthly_state as pipeline_state
from core.production.monthly_runtime import AUTOMATIC_FRAMING
from core.production import monthly_queue
from core.production.repository import save_prepared_production
from core.production.monthly_state import get_production
from core.user.user_service import get_user_by_id
from core.user.user_profile_service import get_user_profile
from utils.bigquery_utils import query_bq

logger = logging.getLogger(__name__)
MAX_PLAN_ATTEMPTS = 2
_RUN_LOCKS = {}
_RUN_LOCKS_GUARD = threading.Lock()


def periods(month, today=None):
    today = today or datetime.now(ZoneInfo("Europe/Paris")).date()
    start = date.fromisoformat(month + "-01")
    if start > today:
        raise ValueError("Le mois demandé est dans le futur.")
    calendar_end = start.replace(day=calendar.monthrange(start.year, start.month)[1])
    end = min(calendar_end, today - timedelta(days=1))
    if end < start:
        raise ValueError("Aucune journée terminée n’est disponible dans ce mois.")
    previous_end = start - timedelta(days=1)
    return start, end, calendar_end, previous_end.replace(day=1), previous_end


def digest_coverage(user_id, start, end):
    rows = query_bq(f"""
        SELECT ID AS id, PERIOD_START AS period_start, PERIOD_END AS period_end
        FROM `{DIGEST_TABLE}`
        WHERE USER_ID=@user AND PERIOD_START<=CAST(@end AS DATE) AND PERIOD_END>CAST(@start AS DATE)
        ORDER BY PERIOD_START, ID
    """, {"user": str(user_id), "start": start.isoformat(), "end": end.isoformat()}) or []
    covered = set()
    for row in rows:
        a = date.fromisoformat(str(row["period_start"])[:10])
        b = date.fromisoformat(str(row["period_end"])[:10]) - timedelta(days=1)
        cursor = max(start, a)
        while cursor <= min(end, b):
            covered.add(cursor.isoformat())
            cursor += timedelta(days=1)
    expected = [(start + timedelta(days=i)).isoformat() for i in range((end-start).days+1)]
    missing = [d for d in expected if d not in covered]
    boundary_start = end - timedelta(days=end.weekday())
    automatic_days = [day for day in missing if date.fromisoformat(day) >= boundary_start] if end.weekday() != 6 else []
    return {"digest_ids": list(dict.fromkeys(str(r["id"]) for r in rows)),
            "period_start": start.isoformat(), "period_end": end.isoformat(),
            "missing_days": missing, "complete": not missing,
            "covered_days": len(covered), "expected_days": len(expected),
            "automatic_complement_days": automatic_days,
            "can_complete_automatically": bool(missing) and len(automatic_days) == len(missing),
            "coverage_basis": "Digest publication intervals; does not certify completeness of upstream Editorials or source collection."}


def coverage(user_id, month):
    start, end, calendar_end, previous_start, previous_end = periods(month)
    return {"current": digest_coverage(user_id, start, end),
            "previous": digest_coverage(user_id, previous_start, previous_end),
            "calendar_end": calendar_end.isoformat(), "provisional": end < calendar_end}


def _complete_boundary_digest(user_id, start, end):
    """Prepare only the incomplete last calendar week, not historical gaps.

    Called from the explicit Monthly preparation POST, never from coverage GETs.
    A Sunday endpoint already corresponds to a complete weekly Digest.
    """
    current = digest_coverage(user_id, start, end)
    if end.weekday() == 6:
        return current
    week_start = end - timedelta(days=end.weekday())
    missing = [day for day in current["missing_days"]
               if max(start, week_start) <= date.fromisoformat(day) <= end]
    if not missing:
        return current
    from core.digest.subject_production_service import generate_subject_digest

    document = generate_subject_digest(user_id, week_start, coverage_end=end)
    current = digest_coverage(user_id, start, end)
    current["boundary_digest_ids"] = [document["id"]]
    return current


def _profile(user_id):
    account = get_user_by_id(user_id)
    if not account or account.get("IS_ACTIVE") is False:
        raise ValueError("Utilisateur actif introuvable.")
    profile = get_user_profile(user_id=user_id) or {}
    if profile.get("profile_structured_status") != "READY" or not profile.get("structured_profile"):
        # Monthly eligibility is active account + ready Digests. The saved
        # Digest contexts remain available; an unavailable current profile is
        # not an extra eligibility filter and is never represented as READY.
        profile = {**profile, "structured_profile": {}, "profile_source_hash": None,
                   "monthly_context_note": "Profil courant non READY ; utiliser les contextes enregistrés dans les Digests sans inventer de responsabilités."}
    return account, profile


def _scoped_snapshot(snapshot, role):
    payload = copy.deepcopy(snapshot.payload)
    payload["monthly_period_role"] = role
    # A boundary-week Digest may appear in both periods; its filtered snapshots
    # must not share the same report/version identity.
    base = payload.get("digest_id") or snapshot.report_id
    report_id = f"digest-subject:{base}:{payload['period_start']}:{payload['period_end']}"
    payload["report_id"] = report_id
    return _snapshot(report_id, snapshot.version_number, payload)


def _read_period(ids, start, end, role, cache):
    result, empty_ids = [], []
    for digest_id in ids:
        try:
            snapshot = _snapshot(*read_digest_source(digest_id, start, end, cache))
        except ValueError as exc:
            if "n’a aucun contenu dans la période" in str(exc):
                empty_ids.append(digest_id)
                continue
            raise
        result.append(_scoped_snapshot(snapshot, role))
    return result, empty_ids


def _index(snapshots):
    references, ids = [], set()
    for snapshot in snapshots:
        if snapshot.payload.get("source_type") != "DIGEST_SUBJECT":
            continue
        for i, content in enumerate(snapshot.payload["contents"]):
            ids.add(content["content_id"])
            for field in EVIDENCE_FIELDS:
                value = content.get(field)
                if isinstance(value, str) and value.strip():
                    references.append(_reference(snapshot, "DIGEST_CONTENT", f"/contents/{i}/{field}"))
                elif field == "chiffres" and isinstance(value, list):
                    for j, number in enumerate(value):
                        if isinstance(number, str) and number.strip():
                            references.append(_reference(snapshot, "DIGEST_CONTENT", f"/contents/{i}/{field}/{j}"))
    return references, ids


def prepare(payload, *, complete_previous_boundary=True):
    user_id, language = str(payload.user_id), payload.language
    key = f"getcurator/monthly-user/{user_id}/{payload.month}/{language}"
    production_id = str(uuid5(NAMESPACE_URL, key + (f"/{payload.request_id}" if payload.new_version else "")))
    existing = get_production(production_id)
    if existing:
        return existing
    if not payload.new_version:
        existing = latest_for(user_id, payload.month, language)
        if existing:
            return existing
    account, profile = _profile(user_id)
    start, end, calendar_end, previous_start, previous_end = periods(payload.month)
    current = _complete_boundary_digest(user_id, start, end)
    previous = digest_coverage(user_id, previous_start, previous_end)
    if not current["digest_ids"]:
        raise ValueError("Aucun Digest V2 enregistré pour cet utilisateur et cette période.")
    if not current["complete"] and not payload.allow_incomplete:
        raise ValueError("Couverture Digest incomplète. Complétez les éditions ou choisissez explicitement une version provisoire.")
    cache = {}
    snapshots, empty_ids = _read_period(current["digest_ids"], start, end, "CURRENT", cache)
    if not snapshots:
        raise ValueError("Aucun contenu lié aux Digests n’est publié dans la période demandée.")
    reference_id = None
    reference_document_id = None
    comparison = "NONE"
    current_snapshots = list(snapshots)
    previous_coverage_before_reference = copy.deepcopy(previous)
    try:
        reference = previous_reference(user_id, previous_start.strftime("%Y-%m"), language)
        if reference:
            previous_production, previous_document = reference
            previous_snapshots = [s for s in previous_production["corpus"]["reports"]
                                  if s["payload"].get("monthly_period_role") == "CURRENT"
                                  and s["payload"].get("source_type") == "DIGEST_SUBJECT"]
            if previous_snapshots:
                for saved in previous_snapshots:
                    frozen = _snapshot(saved["report_id"], saved["version_number"], saved["payload"])
                    snapshots.append(_scoped_snapshot(frozen, "PREVIOUS"))
                reference_id = previous_production["production_id"]
                reference_document_id = previous_document["artifact_id"]
                reference_payload = {
                    "source_type": "MONTHLY_REFERENCE", "subject": previous_production["title"],
                    "production_id": reference_id, "document_artifact_id": reference_document_id,
                    "corpus_sha256": previous_production["corpus_sha256"],
                    "document": previous_document["result"]["document"], "context_only": True,
                    "profile_context": previous_production["corpus"]["request"]["monthly_user"].get("structured_profile"),
                    "profile_source_hash": previous_production["corpus"]["request"]["monthly_user"].get("profile_source_hash"),
                }
                snapshots.append(_snapshot(f"monthly-reference:{reference_id}:{reference_document_id}", 1, reference_payload))
                previous = previous_production["corpus"]["request"]["monthly_user"]["current_coverage"]
                comparison = "MONTHLY_REPORT"
        if comparison == "NONE":
            if previous["digest_ids"]:
                from core.digest.subject_preview_service import PreviewUnavailable
                try:
                    if complete_previous_boundary:
                        previous = _complete_boundary_digest(user_id, previous_start, previous_end)
                except PreviewUnavailable as exc:
                    # The prior month remains explicitly partial; lack of prior
                    # Editorials must not prevent a usable current-month report.
                    previous["boundary_completion_error"] = str(exc)
            if previous["digest_ids"]:
                try:
                    previous_snapshots, _ = _read_period(previous["digest_ids"], previous_start, previous_end, "PREVIOUS", cache)
                except ValueError as exc:
                    logger.warning("Référence Digest antérieure inutilisable : %s", exc)
                    previous_snapshots = []
                    previous["reference_error"] = str(exc)
                snapshots.extend(previous_snapshots)
                if previous_snapshots:
                    comparison = "DIGESTS"

    except Exception as exc:
        # Prior-month context is optional. Its absence, corruption or temporary
        # unavailability must not invalidate an otherwise complete current month.
        logger.exception("Référence mensuelle antérieure indisponible : %s", user_id)
        snapshots = current_snapshots
        previous = previous_coverage_before_reference
        previous["reference_error"] = str(exc)[:500]
        reference_id = reference_document_id = None
        comparison = "NONE"

    name = str(account.get("DISPLAY_NAME") or account.get("NAME") or user_id)
    audience_type = "EXPERT" if str(account.get("PROFILE_TYPE") or "").upper() == "EXPERT" else "USER"
    metadata = {
        "audience_type": audience_type,
        "kind": "MONTHLY_USER", "user_id": user_id, "name": name, "month": payload.month,
        "timezone": "Europe/Paris",
        "period_start": start.isoformat(), "period_end": end.isoformat(),
        "calendar_end": calendar_end.isoformat(),
        "provisional": end < calendar_end or not current["complete"],
        "current_coverage": current, "previous_coverage": previous,
        "empty_current_digest_ids": empty_ids, "comparison_mode": comparison,
        "previous_month": previous_start.strftime("%Y-%m"),
        "reference_production_id": reference_id, "reference_document_artifact_id": reference_document_id,
        "structured_profile": profile["structured_profile"],
        "profile_context_note": profile.get("monthly_context_note"),
        "profile_source_hash": profile.get("profile_source_hash"),
        "automatic_document_attempts": MAX_DOCUMENT_ATTEMPTS,
    }
    request = ProductionPrepareRequest(
        title=f"Monthly - {name} - {payload.month}",
        digest_ids=current["digest_ids"], analysis_start=start, analysis_end=end,
        objective=(("Synthétiser les développements documentés dans les Digests du mois sur le périmètre "
                    "sectoriel de l’expert. Expliquer les mécanismes, les acteurs concernés et les implications "
                    "pour ce secteur, sans inventer une entreprise destinataire ni ses pratiques internes. "
                    "Comparer aux preuves et à la référence du mois précédent lorsqu’elles existent, "
                    "sans inventer d’évolution ou d’absence significative.") if audience_type == "EXPERT" else
                   ("Synthétiser les sujets pertinents des Digests du mois pour le destinataire, "
                   "en expliquant leurs évolutions et leur importance métier. Comparer à la référence "
                   "du mois précédent lorsqu’elle existe, sans inventer d’évolution ou d’absence significative.")),
        target_audience=name, output_language=language, target_page_count=None,
        monthly_user=metadata,
    )
    index, content_ids = _index(snapshots)
    corpus_hash = _sha256({"request": request.model_dump(mode="json"),
                           "reports": [s.model_dump(exclude={"payload"}) for s in snapshots]})
    corpus = ProductionPreparedCorpus(
        production_id=production_id, prepared_at=datetime.now(ZoneInfo("UTC")),
        data_policy="SAVED_REPORTS_AND_DIGEST_CONTENTS", request=request, reports=snapshots,
        evidence_index=index, corpus_sha256=corpus_hash,
        counts=ProductionCorpusCounts(reports=len(snapshots), unique_contents=len(content_ids),
            notes=0, events=0, number_occurrences=0, unique_number_ids=0,
            sections=0, executive_summary_items=0, cross_readings=0),
    )
    return save_prepared_production(corpus)


def _id(production_id, phase):
    return str(uuid5(NAMESPACE_URL, f"monthly-pipeline/{production_id}/{phase}"))


def _history(production_id):
    return [{key: value for key, value in item.items() if key not in {"request", "result"}}
            for item in pipeline_state.history(production_id)]


def _detail(production_id, summary):
    return pipeline_state.get_artifact(production_id, summary["artifact_id"])


def advance(production_id, response_id=None):
    with pipeline_state.pipeline_scope(production_id):
        return _advance(production_id, response_id)


def _recover_saved_generation(production_id, rows):
    """Recover valid frozen output before spending another generation attempt."""
    documents = [row for row in rows if row["stage"] == "DOCUMENT"]
    if not documents or max(documents, key=lambda row: row["version_number"])["status"] == "completed":
        return False
    newest = _detail(production_id, max(documents, key=lambda row: row["version_number"]))
    if (newest.get("request") or {}).get("kind") == simple.REPAIR_KIND:
        return False
    for row in sorted(documents, key=lambda item: item["version_number"], reverse=True):
        saved = _detail(production_id, row)
        if (saved.get("request") or {}).get("kind") == simple.REPAIR_KIND:
            # Its saved text is an edits/resolved_issues patch. Only the simple
            # repair service may apply it to the frozen parent and revalidate it.
            continue
        if row["status"] == "validation_failed" and workflow.needs_saved_document_revalidation(saved):
            recovered = workflow.revalidate_saved_document(production_id, row["artifact_id"])
        elif (row["status"] == "completed" and
              (saved.get("result", {}).get("validation_check") or {}).get("origin") == "SAVED_DOCUMENT_REVALIDATION"):
            # A previous process may have stopped after validation but before
            # reserving the recovery artifact. Finish that local transition.
            recovered = saved
        else:
            continue
        if recovered["status"] != "completed":
            continue
        # Publish a new local artifact so an invalid newer attempt does not
        # remain the selected document. Never copy references between versions.
        aid = _id(production_id, "saved-generation/" + recovered["artifact_id"])
        item, _ = workflow._reserve(production_id=production_id, artifact_id=aid,
            stage="DOCUMENT", corpus_sha256=recovered["corpus_sha256"],
            request={"kind": "MONTHLY_SAVED_DOCUMENT_RECOVERY",
                     "source_artifact_id": recovered["artifact_id"]},
            parent_id=recovered["artifact_id"],
            ready_result={**recovered["result"], "status": "completed",
                          "origin": "SAVED_DOCUMENT_RECOVERY",
                          "source_artifact_id": recovered["artifact_id"]})
        pipeline_state.remember(item)
        return True
    return False


def _advance(production_id, response_id=None):
    production = get_production(production_id)
    if not production or not production["corpus"]["request"].get("monthly_user"):
        raise LookupError("Monthly User introuvable.")
    monthly_instructions = MONTHLY_INSTRUCTIONS
    if production["corpus"]["request"]["monthly_user"].get("audience_type") == "EXPERT":
        monthly_instructions += """
CADRAGE EXPERT SECTORIEL
Le destinataire est un profil expert, pas une personne dans une entreprise.
Le profil définit le périmètre et les priorités sectorielles. Analyse les
développements, mécanismes et implications pour les acteurs de ce périmètre.
Ne suppose pas de responsabilités personnelles, campagnes, outils ou budgets.
Les mêmes règles de preuves, chiffres, période et comparaison s’appliquent.
"""
    rows = _history(production_id)
    active = next((r for r in rows if r["status"] in artifacts.ACTIVE), None)
    if active:
        active_item = _detail(production_id, active)
        if (active_item.get("request") or {}).get("kind") in {simple.REVIEW_KIND, simple.REPAIR_KIND}:
            simple.refresh(production_id, active["artifact_id"], response_id)
        elif active["stage"] in CORRECTION_STAGES:
            corrections.refresh(production_id, active["artifact_id"], response_id)
        elif active["stage"] == BATCH_STAGE:
            refresh_parallel_review(production_id, active["artifact_id"], response_id)
        elif active.get("response_id") or response_id:
            if active["stage"] in AUDIT_STAGES:
                refresh_audit(production_id, active["artifact_id"], response_id)
            elif active["stage"] == "REVIEW":
                refresh_review(production_id, active["artifact_id"], response_id)
            else:
                workflow.refresh_artifact(production_id, active["artifact_id"], response_id)
        return
    if _recover_saved_generation(production_id, rows):
        return
    if simple.advance(production_id):
        return
    plans = [r for r in rows if r["stage"] == "PLAN"]
    documents = [r for r in rows if r["stage"] == "DOCUMENT"]
    if documents:
        saved_document = _detail(production_id, documents[0])
        if saved_document["status"] == "validation_failed" and workflow.needs_saved_document_revalidation(saved_document):
            workflow.revalidate_saved_document(production_id, saved_document["artifact_id"])
            return
    framing_id = _id(production_id, "automatic-framing:v1")
    automatic = pipeline_state.get_artifact(production_id, framing_id)
    if not plans and not automatic:
        workflow.approve_plan(production_id, framing_id, AUTOMATIC_FRAMING,
                              approval_origin="MONTHLY_AUTOMATIC_FRAMING")
        return
    # Retry only a definitively returned, invalid/incomplete plan, never a
    # rejected or ambiguously submitted provider operation.
    last_plan = _detail(production_id, plans[0]) if plans else None
    if last_plan and last_plan["status"] != "completed":
        if last_plan["status"] in {"validation_failed", "incomplete"} and len(plans) < MAX_PLAN_ATTEMPTS:
            feedback = (last_plan.get("result") or {}).get("error") or {"message": "Le plan précédent était incomplet."}
            workflow.start_plan(production_id, _id(production_id, f"plan:{len(plans)+1}"),
                (monthly_instructions + simple.GENERATION_GUIDANCE) + "\nCORRECTION DU PLAN :\n" + json.dumps(feedback, ensure_ascii=False))
        return
    approved_id = _id(production_id, f"approved:{last_plan['artifact_id']}") if last_plan else framing_id
    approved = pipeline_state.get_artifact(production_id, approved_id)
    if not approved:
        workflow.approve_plan(production_id, approved_id, last_plan["result"]["text"], last_plan["artifact_id"],
                              approval_origin="MONTHLY_AUTOMATIC")
        return
    if not documents:
        workflow.start_managed_document(production_id, _id(production_id, "document:1"), approved_id, monthly_instructions + simple.GENERATION_GUIDANCE)
        return
    last_document = _detail(production_id, documents[0])
    feedback = None
    if last_document["status"] in {"validation_failed", "incomplete"}:
        feedback = (last_document.get("result") or {}).get("error") or {"message": "Document incomplet."}
    budget = document_budget(rows, lambda row: _detail(production_id, row))
    if feedback and budget["can_correct"]:
        workflow.start_managed_document(production_id, _id(production_id, f"document:{len(documents)+1}"), approved_id,
            monthly_instructions + simple.GENERATION_GUIDANCE
            + "\nCorrige uniquement cet échec technique de génération :\n"
            + json.dumps(feedback, ensure_ascii=False))


def _advance_once(production_id, response_id=None):
    try:
        advance(production_id, response_id)
        return True
    except workflow.WorkflowConflict:
        logger.info("Monthly déjà en traitement : %s", production_id)
        return False
    except Exception as exc:
        logger.exception("Monthly interrompu ; reprise via actualisation : %s", production_id)
        try:
            if any(r["status"] in artifacts.ACTIVE for r in _history(production_id)):
                return False
            production = get_production(production_id)
            error_id = _id(production_id, "pipeline-error:" + hashlib.sha256(str(exc).encode()).hexdigest())
            item, created = workflow._reserve(
                production_id=production_id, artifact_id=error_id, stage="REVIEW",
                corpus_sha256=production["corpus_sha256"], request={"kind": "pipeline_error"},
            )
            if created:
                artifacts.save_job(production_id, error_id, {
                    "status": "failed", "error": {"message": str(exc)[:2000]},
                })
        except Exception:
            logger.exception("Impossible de persister le diagnostic Monthly : %s", production_id)
        return False


def detail(production_id):
    with pipeline_state.pipeline_scope(production_id):
        return _detail_view(production_id)


def _detail_view(production_id):
    production = get_production(production_id)
    if not production or not production["corpus"]["request"].get("monthly_user"):
        raise LookupError("Monthly User introuvable.")
    metadata = production["corpus"]["request"]["monthly_user"]
    history = _history(production_id)
    latest = _detail(production_id, history[0]) if history else None
    status, document, document_id, error = "prepared", None, None, None
    correction_progress = None
    attempts = len([r for r in history if r["stage"] == "DOCUMENT"])
    simple_view = simple.detail(production_id)
    budget = {} if simple_view else document_budget(history, lambda row: _detail(production_id, row))
    if latest and not simple_view:
        state, stage = latest["status"], latest["stage"]
        error = (latest.get("result") or {}).get("error")
        if stage in CORRECTION_STAGES:
            proposal_id = latest["artifact_id"] if stage == PROPOSAL_STAGE else latest["request"]["proposal_artifact_id"]
            correction_progress = corrections.summary(production_id, proposal_id)
            phase_status = correction_progress["status"]
            if phase_status == "STARTING" and not latest.get("response_id"):
                status = "starting"
            elif phase_status == "SUBMISSION_UNKNOWN":
                status = "submission_unknown"
            elif phase_status in {"STARTING", "queued", "in_progress", "checking"}:
                status = "correcting"
            elif phase_status == "ready":
                status = "needs_attention" if correction_progress["mode"] == "EDITORIAL" else "correcting"
            elif phase_status == "rejected":
                status = "needs_attention" if correction_progress["mode"] == "EDITORIAL" else ("correcting" if budget["can_correct"] else "failed")
            else:
                status = "failed"
            source_review = pipeline_state.get_artifact(production_id, latest["request"]["review_artifact_id"])
            source_issues = ((source_review or {}).get("result") or {}).get("review", {}).get("issues", [])
            error = {"message": "Proposition de correction en cours de vérification." if status == "correcting" else "Le document attend une correction éditoriale ou une reprise du suivi.",
                     "issues": source_issues}
        elif state == "SUBMISSION_UNKNOWN" or (state == "STARTING" and not latest.get("response_id") and stage != BATCH_STAGE):
            status = "submission_unknown" if state == "SUBMISSION_UNKNOWN" else "starting"
        elif state in artifacts.ACTIVE:
            status = {"PLAN": "planning", "DOCUMENT": "writing", "REVIEW": "reviewing",
                      "REVIEW_PAGE": "reviewing", "REVIEW_CROSS": "reviewing", BATCH_STAGE: "reviewing"}.get(stage, "writing")
        elif stage in {"REVIEW", BATCH_STAGE} and state == "completed":
            review = (latest.get("result") or {}).get("review") or {}
            if review.get("passed"):
                source = pipeline_state.get_artifact(production_id, latest["request"]["document_artifact_id"])
                document, document_id = source["result"]["document"], source["artifact_id"]
                status = "completed"
            elif (latest.get("request") or {}).get("audit_revision") != AUDIT_REVISION:
                # Existing monolithic assessments are retained but do not
                # substitute for the new, complete page-by-page audit.
                status, error = "reviewing", None
            else:
                status = "correcting" if budget["can_correct"] else "failed"
                error = {"message": "Contrôle qualité non satisfait.", "issues": review.get("issues", [])}
        elif stage == "DOCUMENT" and state == "completed":
            status = "reviewing"
        elif stage in AUDIT_STAGES and state == "completed":
            status = "reviewing"
        elif stage == "PLAN" and state == "completed":
            status = "preparing_document"
        elif stage == "APPROVED_PLAN":
            status = "preparing_document"
        elif stage == "DOCUMENT" and state in {"validation_failed", "incomplete"}:
            if workflow.needs_saved_document_revalidation(latest):
                status, error = "revalidating", None
            else:
                status = "correcting" if budget["can_correct"] else "failed"
        elif stage == "PLAN" and state in {"validation_failed", "incomplete"}:
            status = "planning" if len([r for r in history if r["stage"] == "PLAN"]) < MAX_PLAN_ATTEMPTS else "failed"
        else:
            status = "failed"
    if simple_view:
        status = simple_view["status"]
        document = simple_view["document"]
        document_id = simple_view["document_artifact_id"]
        error = simple_view["error"]
    source_metadata = {}
    for snapshot in production["corpus"]["reports"]:
        for source in snapshot["payload"].get("sources", []):
            cid = source.get("content_id")
            if cid:
                source_metadata[cid] = source
    return {"production_id": production_id, "title": production["title"], "status": status,
            "language": production["output_language"], "monthly": metadata,
            "created_at": production["created_at"], "document": document,
            "document_artifact_id": document_id, "history": history,
            "latest_artifact": latest, "error": error, "document_attempts": attempts,
            "retry_budget": budget or None, "correction_progress": correction_progress,
            "simple_review": simple_view["simple_review"] if simple_view else None,
            "review_progress": simple_view.get("review_progress") if simple_view else review_progress(latest), "queue": monthly_queue.position(production_id),
            "last_activity": latest.get("updated_at") if latest else production["created_at"],
            "source_metadata": source_metadata,
            "export_context": {"subject": f"Monthly-{metadata['name']}",
                "language": production["output_language"], "periodStart": metadata["period_start"],
                "periodEnd": metadata["period_end"]}}


def run_background(production_id, response_id=None):
    monthly_queue.enqueue(production_id, response_id)


def _run_background(production_id, response_id=None):
    from core.automation.store import Busy, report_execution
    try:
        with report_execution(production_id):
            return _run_background_local(production_id, response_id)
    except Busy:
        logger.info("Monthly déjà pris en charge ou créneaux occupés : %s", production_id)
        raise


def _run_background_local(production_id, response_id=None):
    """Continue without an open browser; resume safely after process restart.

    The in-process lock prevents duplicate pollers. Artifact reservations are
    still the cross-process authority for all generation submissions.
    """
    with _RUN_LOCKS_GUARD:
        lock = _RUN_LOCKS.setdefault(production_id, threading.Lock())
    if not lock.acquire(blocking=False):
        return
    try:
        deadline = time.monotonic() + 45 * 60
        first_turn = True
        while time.monotonic() < deadline:
            try:
                with pipeline_state.pipeline_scope(production_id):
                    status = detail(production_id)["status"]
                    if status in {"completed", "failed", "submission_unknown", "needs_attention"} and not response_id and not (first_turn and status == "failed"):
                        return
                    progressed = _advance_once(production_id, response_id)
                    response_id = None
                    first_turn = False
                    if not progressed:
                        return
            except Exception:
                logger.exception("Suivi Monthly suspendu ; reprise par actualisation : %s", production_id)
                return
            # No wait between local transitions. Poll active provider work
            # at 1s; a turn has just two workflow reads, not one per artifact.
            if status in {"starting", "planning", "writing", "reviewing", "correcting"}:
                time.sleep(1)
        logger.info("Suivi Monthly suspendu après 45 minutes ; actualiser pour reprendre : %s", production_id)
    finally:
        lock.release()
