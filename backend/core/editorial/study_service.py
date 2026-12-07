"""Prepare a retained Study without search or LLM generation."""
from uuid import uuid4
from core.automation.store import Lease
from core.editorial import proposals
from core.editorial.repository import _rows
from core.expertise.content_service import load_contents_by_ids
from core.touch.notebook_models import TouchDocumentReference
from core.touch.notebook_sources import load_document_evidence


def _read(dossier, proposal_id):
    p = next((p for p in proposals.list_proposals(dossier) if p['id'] == proposal_id), None)
    if p is None:
        raise LookupError('Proposition introuvable.')
    if p['format'] != 'STUDY':
        raise ValueError('Seules les propositions Study sont compatibles avec Touch.')
    return p


def read(dossier, proposal_id):
    p = _read(dossier, proposal_id)
    if p['status'] not in {'IN_PRODUCTION', 'PRODUCED'} or not p['production_id'] or p['production_type'] != 'TOUCH':
        raise ValueError('Étude non préparée.')
    return p


def prepare(dossier, proposal_id):
    with Lease('editorial-proposals/'+dossier):
        p = _read(dossier, proposal_id)
        if p['status'] in {'IN_PRODUCTION', 'PRODUCED'}:
            return read(dossier, proposal_id)
        if p['status'] != 'RETAINED' or p['production_id']:
            raise ValueError('La proposition doit être retenue et sans production associée.')
        ids = list(dict.fromkeys(p['content_ids'] or []))
        refs = [TouchDocumentReference.model_validate(r) for r in p['document_references']]
        if not ids and not refs:
            raise ValueError('Corpus vide.')
        if ids:
            rows = load_contents_by_ids(ids, p['language'].lower())
            if {c.id for c in rows} != set(ids):
                raise ValueError('Certains articles de la proposition sont introuvables.')
        load_document_evidence(refs)
        production_id = str(uuid4())
        _rows(f'''UPDATE `{proposals.TABLE}` SET STATUS='IN_PRODUCTION',
            ID_PRODUCTION=@production, PRODUCTION_TYPE='TOUCH', UPDATED_AT=CURRENT_TIMESTAMP()
            WHERE ID_DOSSIER=@d AND ID_PROPOSAL=@id AND FORMAT='STUDY'
              AND STATUS='RETAINED' AND ID_PRODUCTION IS NULL''',
              {'d':dossier,'id':proposal_id,'production':production_id})
        return read(dossier, proposal_id)


import json
from core.touch.candidate_service import load_touch_candidates_by_ids
from core.touch.evaluation_engine import evaluate_touch_candidates, DEFAULT_TOUCH_EVALUATION_BATCH_SIZE
from core.touch.search_models import TouchResearchBrief, TouchResearchInterpretation, TouchResearchAxis


def _state(dossier, proposal_id):
    rows = _rows(f"SELECT TO_JSON_STRING(STUDY_STATE) AS state FROM `{proposals.TABLE}` WHERE ID_DOSSIER=@d AND ID_PROPOSAL=@id", {'d':dossier,'id':proposal_id})
    return json.loads(rows[0]['state'] or '{}') or {} if rows else {}


def context(dossier, proposal_id):
    p = read(dossier, proposal_id)
    ids = list(dict.fromkeys(p['content_ids'] or []))
    state = _state(dossier, proposal_id)
    decisions = state.get('decisions', [])
    ready = {d['content_id'] for d in decisions if d.get('key_contributions')} == set(ids)
    return {'study':p, 'decisions':decisions, 'ready':ready, 'error':state.get('error'), 'total':len(ids), 'completed':len(decisions)}


def extract_next(dossier, proposal_id):
    # One explicit request processes one batch; committed batches survive restarts.
    with Lease('editorial-proposals/'+dossier):
        p = read(dossier, proposal_id)
        if p['status'] != 'IN_PRODUCTION':
            raise ValueError('Étude déjà produite.')
        ctx = context(dossier, proposal_id)
        if ctx['ready']:
            return ctx
        ids = list(dict.fromkeys(p['content_ids'] or []))
        decisions = {d['content_id']:d for d in ctx['decisions'] if d.get('key_contributions')}
        pending = [i for i in ids if i not in decisions][:DEFAULT_TOUCH_EVALUATION_BATCH_SIZE]
        candidates = load_touch_candidates_by_ids(pending, p['language'])
        objective = '\n'.join(filter(None,[p.get('angle'),p.get('instructions')])) or p['title']
        brief = TouchResearchBrief(query=p['title']+'\n'+objective, output_language=p['language'].lower())
        interpretation = TouchResearchInterpretation(subject=p['title'], objective=objective, research_type='TOPIC', axes=[TouchResearchAxis(axis_id=str(i+1),axis_type='OTHER',label=a['statement'],objective='Investigate this proposed angle using source evidence only.') for i,a in enumerate(p['arguments'])], missing_information=p['missing_elements'])
        evaluation, errors = evaluate_touch_candidates(brief, interpretation, candidates, editorial_study=True)
        for d in evaluation.decisions:
            if d.key_contributions:
                decisions[d.content_id] = d.model_dump(mode='json')
        missing = [i for i in pending if i not in decisions]
        error = '; '.join(errors + (['Contributions manquantes : '+', '.join(missing)] if missing else [])) or None
        state = {'decisions':[decisions[i] for i in ids if i in decisions], 'error':error}
        _rows(f"UPDATE `{proposals.TABLE}` SET STUDY_STATE=PARSE_JSON(@state), UPDATED_AT=CURRENT_TIMESTAMP() WHERE ID_DOSSIER=@d AND ID_PROPOSAL=@id AND STATUS='IN_PRODUCTION'", {'d':dossier,'id':proposal_id,'state':json.dumps(state,ensure_ascii=False)})
        return context(dossier, proposal_id)


def _saved_report(p):
    from core.touch.notebook_report_service import get_touch_report
    report = get_touch_report(p['production_id'])
    if report is None:
        return None
    if (report['report_type'] != 'RESEARCH'
        or report['subject'] != p['title'].strip()
        or report['output_language'].lower() != p['language'].lower()
        or set(report['content_ids']) != set(p['content_ids'] or [])
        or {proposals.refkey(r) for r in report['document_references']} != {proposals.refkey(r) for r in p['document_references']}):
        raise ValueError('Le rapport réservé ne correspond pas au corpus de la proposition.')
    return report


def generate(dossier, proposal_id):
    """Explicit generation only. Recover a saved report before any new LLM call."""
    from core.touch.notebook_models import TouchNotebookRequest
    from core.touch.notebook_service import build_touch_notebook
    with Lease('editorial-proposals/'+dossier):
        p = read(dossier, proposal_id)
        report = _saved_report(p)
        if report is None:
            if p['status'] == 'PRODUCED':
                raise ValueError('Rapport associé introuvable. Intervention nécessaire.')
            ctx = context(dossier, proposal_id)
            if not ctx['ready']:
                raise ValueError('Extraction des contributions incomplète.')
            ids = list(dict.fromkeys(p['content_ids'] or []))
            decisions = {d['content_id']: d['key_contributions'] for d in ctx['decisions']}
            objective = '\n'.join(filter(None, [p.get('angle'), p.get('instructions')])) or p['title']
            request = TouchNotebookRequest.model_validate({
                'report_id': p['production_id'], 'subject': p['title'],
                'objective': objective, 'output_language': p['language'].lower(),
                'content_ids': ids, 'document_references': p['document_references'],
                'contributions': [{'content_id': i, 'statements': decisions[i]} for i in ids],
                'report_design': {'research_type': 'TOPIC', 'central_question': p.get('angle') or p['title'],
                    'scope_summary': p.get('rationale') or '',
                    'axes': [{'axis_id': str(i+1), 'axis_type': 'OTHER', 'label': a['statement'],
                              'objective': 'Investigate this proposed angle using source evidence only.'} for i,a in enumerate(p['arguments'])],
                    'editorial_cautions': ['Proposed arguments are investigation axes, not established facts.'],
                    'missing_information': p['missing_elements']},
            })
            outcome = build_touch_notebook(request=request)
            if outcome.status != 'GENERATED' or outcome.report_id != p['production_id']:
                raise ValueError(outcome.error or 'Le rapport Touch n’a pas été enregistré.')
            report = _saved_report(p)
            if report is None:
                raise ValueError('Rapport Touch non retrouvé après enregistrement.')
        if p['status'] != 'PRODUCED':
            _rows(f"UPDATE `{proposals.TABLE}` SET STATUS='PRODUCED', UPDATED_AT=CURRENT_TIMESTAMP() WHERE ID_DOSSIER=@d AND ID_PROPOSAL=@id AND ID_PRODUCTION=@production AND STATUS='IN_PRODUCTION'", {'d':dossier,'id':proposal_id,'production':p['production_id']})
        result = context(dossier, proposal_id)
        if result['study']['status'] != 'PRODUCED':
            raise ValueError('Rattachement non confirmé. Réessaie sans régénérer le rapport.')
        return result
