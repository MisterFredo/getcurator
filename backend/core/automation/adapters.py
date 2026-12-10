"""Finite steps over existing engines. No cron calls an HTTP API."""
import hashlib
import json
import os
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

from core.automation import store
from core.automation.calendar import month_bounds


class Waiting(Exception):
    pass


class Attention(Exception):
    pass


def active_profiles():
    from config import BQ_PROJECT, BQ_DATASET
    from utils.bigquery_utils import query_bq
    rows = query_bq(f"""
        SELECT ID_USER AS id, COALESCE(NULLIF(DISPLAY_NAME,''), NULLIF(NAME,''), ID_USER) AS name,
               PROFILE_TYPE AS profile_type, LANGUAGE AS language
        FROM `{BQ_PROJECT}.{BQ_DATASET}.RATECARD_USER`
        WHERE IS_ACTIVE IS TRUE AND PROFILE_TYPE IN ('USER','EXPERT')
        ORDER BY ID_USER
    """) or []
    return list({str(row['id']): {**row, 'id': str(row['id'])} for row in rows}.values())


def _profile(item, *, require_ready=True):
    from core.user.user_service import get_user_by_id
    from core.user.user_profile_service import get_user_profile
    account = get_user_by_id(item['id'])
    if not account or account.get('IS_ACTIVE') is not True:
        return None
    if account.get('PROFILE_TYPE') not in {'USER', 'EXPERT'}:
        return None
    profile = get_user_profile(user_id=item['id']) or {}
    if require_ready and (profile.get('profile_structured_status') != 'READY' or not profile.get('structured_profile')):
        raise Attention('Profil structuré non READY ; profil signalé sans être exclu du lot.')
    return account


def editorial_day(day, state):
    """Use complete fresh lots; otherwise resume existing jobs or reserve a new snapshot."""
    from core.editorial import service, repository as repo
    from core.digest.subject_preview_service import _editions, _require_complete_editorials, PreviewUnavailable
    start = date.fromisoformat(day)
    end = start + timedelta(days=1)
    editions = _editions(day, end.isoformat())
    try:
        proof = _require_complete_editorials(start, end, editions)
        state.update(status='DONE', coverage=proof)
        return
    except PreviewUnavailable:
        pass
    # Resume manually created jobs as well as scheduled jobs. No duplicate paid submission.
    active = repo._rows(f"""
        SELECT DISTINCT JOB_ID FROM `{repo.EDITION}`
        WHERE EDITION_DATE=DATE(@day)
          AND STATUS IN ('pending','starting','queued','in_progress','submission_unknown')
    """, {'day': day})
    ids = list(dict.fromkeys(row['job_id'] for row in active))
    if state.get('job_id') and state['job_id'] not in ids:
        ids.append(state['job_id'])
    for job_id in ids:
        job = service.refresh(job_id)
        if job['status'] in {'submission_unknown', 'failed', 'partial_failed'}:
            state.update(status='BLOCKED', job_id=job_id, error='Éditorial en intervention : ' + job['status'])
            return
        if job['status'] == 'in_progress':
            state.update(status='WAITING', job_id=job_id, error='Éditorial en cours.')
            return
    if ids:
        editions = _editions(day, end.isoformat())
        try:
            proof = _require_complete_editorials(start, end, editions)
            state.update(status='DONE', coverage=proof)
            return
        except PreviewUnavailable:
            pass
    lots = service._lots(day)
    if not lots:
        if repo.load_contents(day):
            state.update(status='BLOCKED', error='Contenus publiés présents mais aucun univers de source exploitable.')
        else:
            state.update(status='DONE', empty=True)
        return
    fingerprint = hashlib.sha256(json.dumps(
        sorted((lot['universe_id'], sorted(c['id_content'] for c in lot['contents'])) for lot in lots),
        sort_keys=True).encode()).hexdigest()
    job_id = str(uuid5(NAMESPACE_URL, f'getcurator:scheduled-editorial:{store.BASE}:{day}:{fingerprint}'))
    result = service.start(day, job_id, missing_only=False, lots=lots)
    state.update(status='WAITING', job_id=job_id, error='Éditorial réservé : ' + result['status'])


def weekly_review_window(period):
    start_week = date.fromisoformat(period)
    available_from = date.fromisoformat(os.getenv(
        'AUTOMATION_WEEKLY_REVIEW_AVAILABLE_FROM', '2026-10-26'))
    end = start_week + timedelta(days=6)
    if start_week.weekday() != 0 or available_from.weekday() != 0 or available_from > end:
        raise ValueError('Période Weekly Review ou début de couverture invalide.')
    return max(end - timedelta(days=27), available_from), end, available_from


def preflight_days(kind, period):
    if kind == 'weekly_review':
        # Editorial is produced independently; never regenerate it here.
        return []
    if kind in {'editorial', 'digests'}:
        start = date.fromisoformat(period)
        return [(start + timedelta(days=i)).isoformat() for i in range(7)]
    if kind == 'monthly':
        start, end = month_bounds(period)
        # The weekly chain supplies all earlier days. Close only the final
        # incomplete calendar week, including a possible previous-month Monday.
        if end.weekday() == 6:
            return []
        cursor = end - timedelta(days=end.weekday())
        return [(cursor + timedelta(days=i)).isoformat() for i in range((end-cursor).days+1)]
    return []


def _preview_failure(item, exc):
    # Missing inputs and invalid LLM selections share a domain exception.
    # Only missing inputs may be retried automatically without another paid draft.
    item.pop('uncertain_submission', None)
    message = str(exc)
    if message.startswith(('Éditos non terminés', 'Des contenus des Éditos sont indisponibles',
                           'Ce Digest est déjà en cours', 'Ce Digest est provisoire')):
        raise Waiting(message) from exc
    raise Attention('Sélection Digest invalide ; pas de nouvelle rédaction automatique : ' + message) from exc


def complete_digest(item, start, cutoff=None):
    from core.digest.subject_production_service import generate_subject_digest
    return generate_subject_digest(item['id'], start, coverage_end=cutoff, require_complete=True)


def existing_digest(item, start, cutoff):
    from core.digest.subject_production_service import read_subject_digest
    digest_id = str(uuid5(NAMESPACE_URL, f"getcurator/subject-digest/{item['id']}/{start}"))
    saved = read_subject_digest(digest_id)
    if saved and date.fromisoformat(saved.get('coverage_end') or saved['period_end']) >= cutoff:
        return saved
    return None


def discovery(job, item):
    from core.cockpit import media_jobs
    from fastapi import HTTPException
    scope = 'WEB' if job['kind'] == 'web' else 'LINKEDIN'
    expected = media_jobs.scheduled_id(scope, job['period'])
    try:
        passage = media_jobs.launch(scope, occurrence_key=job['period'])
    except HTTPException as exc:
        if exc.status_code == 409:
            # Progress the current passage regardless of its scope before retrying ours.
            for current in media_jobs.list_jobs()['jobs']:
                if current['status'] == 'RUNNING':
                    media_jobs.tick_job(current['id_job'])
            raise Waiting(str(exc.detail)) from exc
        if exc.status_code == 400:
            raise Attention(str(exc.detail)) from exc
        raise
    item['media_job_id'] = passage['id_job']
    if (passage['id_job'] == expected and passage['status'] == 'PARTIAL'
            and item.pop('resume_collection_once', False)):
        with media_jobs.lock():
            passage = media_jobs.get_job(expected)
            for source in passage['sources']:
                if source['status'] == 'FAILED':
                    # LinkedIn resumes POLLING only: never launch another paid snapshot.
                    source['status'] = 'RUNNING' if source['linkedin'] else 'PENDING'
                    source['started_at'] = media_jobs.stamp()
                    source.pop('error', None)
                    source.pop('next_poll', None)
            passage['status'] = 'RUNNING'
            media_jobs.write(media_jobs.job_path(expected), passage)
    passage = media_jobs.tick_job(passage['id_job'])
    if passage['id_job'] != expected:
        raise Waiting('Reprise d’une collecte antérieure ; notre occurrence attend sa clôture.')
    if passage['status'] == 'PARTIAL':
        item['source_errors'] = [{'id': row['id_source'], 'name': row.get('name'), 'error': row.get('error')}
                                 for row in passage['sources'] if row['status'] == 'FAILED']
        raise Attention('Collecte partielle ; aucun nouveau lancement Bright Data automatique pour cette occurrence.')
    if passage['status'] == 'COMPLETE':
        item.update(status='DONE', discovered_urls=sum(row.get('new', 0) for row in passage['sources']))
    else:
        item.update(status='RUNNING', message='Collecte en cours.')


def _finish_digest(item, account, saved, *, reused):
    from core.digest import gmail_drafts

    item.pop('uncertain_submission', None)
    item.update(digest_id=saved['id'], reused=reused)
    if account.get('PROFILE_TYPE') == 'USER' and gmail_drafts.enabled():
        try:
            item['gmail_draft_id'] = gmail_drafts.create(saved, account)
        except gmail_drafts.DraftAttention as exc:
            raise Attention(str(exc)) from exc
    item['status'] = 'DONE'


def digest(job, item, persist):
    account = _profile(item)
    if account is None:
        item.update(status='SKIPPED', message='Profil désormais inactif ou supprimé.')
        return
    start = date.fromisoformat(job['period'])
    cutoff = start + timedelta(days=6)
    saved = existing_digest(item, start, cutoff)
    if saved:
        _finish_digest(item, account, saved, reused=True)
        return
    if item.get('uncertain_submission'):
        raise Attention('Interruption pendant la génération synchrone Digest. Aucun résultat complet enregistré ; vérifier avant une nouvelle génération.')
    item.update(status='SUBMITTING', uncertain_submission=True)
    persist()
    try:
        saved = complete_digest(item, start)
    except (store.Busy, Waiting):
        item.pop('uncertain_submission', None)
        raise
    except Exception as exc:
        from core.digest.subject_preview_service import PreviewUnavailable
        if isinstance(exc, PreviewUnavailable):
            _preview_failure(item, exc)
        raise
    _finish_digest(item, account, saved, reused=False)


def monthly(job, item, persist):
    from core.production import monthly_service as service
    from core.production.monthly_models import MonthlyStartRequest
    if _profile(item, require_ready=False) is None:
        item.update(status='SKIPPED', message='Profil désormais inactif ou supprimé.')
        return
    if not item.get('production_id'):
        if item.get('uncertain_submission'):
            start, end = month_bounds(job['period'])
            saved = existing_digest(item, end - timedelta(days=end.weekday()), end)
            if not saved:
                raise Attention('Interruption pendant le complément Digest ; vérifier son résultat avant une nouvelle génération.')
            item.pop('uncertain_submission', None)
        coverage = service.coverage(item['id'], job['period'])['current']
        if not coverage['complete']:
            if not coverage.get('can_complete_automatically'):
                raise Waiting('Digests du mois manquants : ' + ', '.join(coverage['missing_days']))
            _, end = month_bounds(job['period'])
            start = end - timedelta(days=end.weekday())
            item.update(status='SUBMITTING', uncertain_submission=True)
            persist()
            try:
                complete_digest(item, start, end)
            except store.Busy:
                item.pop('uncertain_submission', None)
                raise
            except Exception as exc:
                from core.digest.subject_preview_service import PreviewUnavailable
                if isinstance(exc, PreviewUnavailable):
                    _preview_failure(item, exc)
                raise
            item.pop('uncertain_submission', None)
            coverage = service.coverage(item['id'], job['period'])['current']
            if not coverage['complete']:
                raise Waiting('Couverture mensuelle encore incomplète.')
        request = MonthlyStartRequest(request_id=uuid5(NAMESPACE_URL, job['id'] + '/' + item['id']),
            user_id=item['id'], month=job['period'], language=item['language'],
            allow_incomplete=False, new_version=False)
        try:
            # Prefer the newest full version when an older provisional default
            # ID still exists. Do not regenerate a full blocked/completed report.
            latest = service.latest_for(item['id'], job['period'], item['language']) if hasattr(service, 'latest_for') else None
            latest_meta = ((latest or {}).get('corpus') or {}).get('request', {}).get('monthly_user', {})
            if latest and not latest_meta.get('provisional'):
                saved = latest
            else:
                if latest and latest_meta.get('provisional'):
                    request = request.model_copy(update={'new_version': True})
                saved = service.prepare(request, complete_previous_boundary=False)
                saved_meta = (saved.get('corpus') or {}).get('request', {}).get('monthly_user', {})
                if saved_meta.get('provisional'):
                    request = request.model_copy(update={'new_version': True})
                    saved = service.prepare(request, complete_previous_boundary=False)
        except ValueError as exc:
            raise Attention(str(exc)) from exc
        item['production_id'] = saved['production_id']
        item['presentation_url'] = '/admin/monthly?monthly=' + saved['production_id']
        persist()
    production_id = item['production_id']
    with store.report_execution(production_id):
        with service.pipeline_state.pipeline_scope(production_id):
            before = service.detail(production_id)
            if before['monthly'].get('provisional'):
                raise Attention('La clôture ne fournit pas encore de Monthly complet ; vérifier sa couverture.')
            status = before['status']
            if status in {'submission_unknown', 'needs_attention'}:
                raise Attention((before.get('error') or {}).get('message') or status)
            if status == 'failed' and not item.pop('resume_report_once', False):
                raise Attention((before.get('error') or {}).get('message') or 'Monthly bloqué après contrôle.')
            if status != 'completed':
                service._advance_once(production_id)
        # New context, so durable artifacts from the previous turn are reread.
        after = service.detail(production_id)
        if after['status'] == 'completed':
            document = after.get('document') or {}
            if not document.get('pages') or not after.get('document_artifact_id'):
                raise Attention('Statut terminé sans présentation structurée disponible.')
            item.update(status='DONE', document_artifact_id=after['document_artifact_id'], message='Présentation finale disponible et exportable.')
        elif after['status'] in {'failed', 'submission_unknown', 'needs_attention'}:
            raise Attention((after.get('error') or {}).get('message') or after['status'])
        else:
            item.update(status='RUNNING', message=after['status'])

# ============================================================
# WEEKLY REVIEW
# ============================================================

def _review_snapshot(start, end):
    from core.digest.subject_preview_service import _editions

    end_exclusive = end + timedelta(days=1)
    editions = _editions(start.isoformat(), end_exclusive.isoformat())
    if not editions:
        raise Waiting("Aucun Editorial terminé disponible pour cette période.")

    snapshot = []
    for row in editions:
        try:
            contents = json.loads(row['contents'])
            result = json.loads(row['result'])
            if not isinstance(contents, list) or not isinstance(result, dict):
                raise ValueError("Structure Editorial invalide")
            if not isinstance(result.get('topics'), list):
                raise ValueError("Sujets Editorial absents")
        except (ValueError, TypeError, KeyError) as exc:
            raise Waiting(f"Editorial inexploitable : {row['day']} / {row['universe_id']}") from exc
        snapshot.append((row['day'], row['universe_id'], contents, result))
    snapshot.sort(key=lambda row: (row[0], row[1]))
    covered_days = {row[0] for row in snapshot}
    expected_days = [(start + timedelta(days=i)).isoformat()
                     for i in range((end-start).days+1)]
    coverage = {
        'analysis_start': start.isoformat(),
        'analysis_end': end.isoformat(),
        'basis': 'completed_editorial_snapshots_only',
        'library_recheck': False,
        'edition_count': len(snapshot),
        'days_without_editions': [day for day in expected_days if day not in covered_days],
    }
    fingerprint = hashlib.sha256(json.dumps(
        snapshot, sort_keys=True, ensure_ascii=False,
        separators=(',', ':')).encode()).hexdigest()
    return fingerprint, coverage


def weekly_review(job, item, persist):
    from core.editorial import review_history as history
    from core.editorial.weekly_review import build_weekly_review

    start, end, available_from = weekly_review_window(job['period'])
    with history.review_execution(end) as lease:
        # Recover an interrupted submission by its exact persisted ID.
        if item.get('uncertain_submission'):
            saved = history.read_review(item['review_id']) if item.get('review_id') else None
            if not saved:
                raise Attention('Interruption pendant la Weekly Review ; aucun résultat enregistré. Vérifier avant toute nouvelle génération.')
            item.pop('uncertain_submission', None)
            item.update(status='DONE', review_id=saved['id'], reused=True)
            return

        fingerprint, coverage = _review_snapshot(start, end)
        review_id = str(uuid5(NAMESPACE_URL, job['id'] + '/' + fingerprint))
        saved = history.read_review(review_id)
        if not saved:
            candidate = history.existing_review(start, end)
            if candidate and candidate.get('editorial_fingerprint') == fingerprint:
                saved = candidate
        if saved:
            item.update(status='DONE', review_id=saved['id'], reused=True,
                        editorial_fingerprint=fingerprint, coverage=coverage)
            return

        previous = history.previous_review(end, available_from)
        item.update(status='SUBMITTING', uncertain_submission=True,
                    review_id=review_id, editorial_fingerprint=fingerprint,
                    coverage=coverage)
        persist()
        result = build_weekly_review(end, available_from, previous)
        # Do not certify a review if its inputs changed during generation.
        lease.check()
        try:
            after, _ = _review_snapshot(start, end)
        except Waiting as exc:
            raise Attention('Corpus modifié pendant la Weekly Review ; vérifier avant régénération.') from exc
        if after != fingerprint:
            raise Attention('Corpus modifié pendant la Weekly Review ; vérifier avant régénération.')
        result['editorial_fingerprint'] = fingerprint
        result['editorial_coverage'] = coverage
        saved = history.save_review(result, review_id=review_id)
        item.pop('uncertain_submission', None)
        item.update(status='DONE', review_id=saved['id'], reused=False,
                    presentation_url='/admin/survey/opportunities')
