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
