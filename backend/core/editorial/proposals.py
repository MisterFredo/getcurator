import json
from uuid import uuid4
from core.editorial.repository import PREFIX, _rows
from core.editorial.dossier_contents import contents
from core.automation.store import Lease
TABLE=f'{PREFIX}_PROPOSAL'
FORMATS={'STUDY','ARTICLE','POST'}

def list_proposals(dossier):
    rows=_rows(f'''SELECT ID_PROPOSAL AS id, FORMAT AS format, LANGUAGE AS language, ORIGIN AS origin, TITLE AS title, ANGLE AS angle, RATIONALE AS rationale, TO_JSON_STRING(ARGUMENTS) AS arguments, TO_JSON_STRING(MISSING_ELEMENTS) AS missing_elements, INSTRUCTIONS AS instructions, CONTENT_IDS AS content_ids, STATUS AS status FROM `{TABLE}` WHERE ID_DOSSIER=@d ORDER BY CREATED_AT DESC, ID_PROPOSAL''',{'d':dossier})
    for r in rows:
        for k in ('arguments','missing_elements'): r[k]=json.loads(r[k] or '[]')
    return rows

def selected(dossier):
    return sorted({c['id'] for c in contents(dossier) if c['status']=='SELECTED'})

def validate(p, allowed):
    if p['format'] not in FORMATS or p['language'] not in {'FR','EN'} or not p['title'].strip(): raise ValueError('Proposition invalide.')
    ids=p['content_ids']
    if not ids or not set(ids)<=set(allowed): raise ValueError('Corpus vide ou références hors corpus sélectionné.')
    for a in p['arguments']:
        if not isinstance(a,dict) or not isinstance(a.get('statement'),str) or not a['statement'].strip() or not isinstance(a.get('content_ids'),list) or not a['content_ids'] or not set(a['content_ids'])<=set(ids): raise ValueError('Argument sans références valides.')

def save(dossier,p,id=None,origin='MANUAL'):
    id=id or str(uuid4())
    params={'d':dossier,'id':id,'p':json.dumps(p,ensure_ascii=False),'origin':origin}
    _rows(f'''MERGE `{TABLE}` T USING (SELECT PARSE_JSON(@p) p) S ON T.ID_PROPOSAL=@id AND T.ID_DOSSIER=@d
    WHEN MATCHED AND @origin='MANUAL' AND T.STATUS IN ('PENDING','RETAINED','DISMISSED') THEN UPDATE SET FORMAT=JSON_VALUE(p,'$.format'), LANGUAGE=JSON_VALUE(p,'$.language'), TITLE=JSON_VALUE(p,'$.title'), ANGLE=JSON_VALUE(p,'$.angle'), RATIONALE=JSON_VALUE(p,'$.rationale'), ARGUMENTS=JSON_QUERY(p,'$.arguments'), MISSING_ELEMENTS=JSON_QUERY(p,'$.missing_elements'), INSTRUCTIONS=JSON_VALUE(p,'$.instructions'), CONTENT_IDS=JSON_VALUE_ARRAY(p,'$.content_ids'), STATUS=JSON_VALUE(p,'$.status'), UPDATED_AT=CURRENT_TIMESTAMP()
    WHEN NOT MATCHED THEN INSERT (ID_PROPOSAL,ID_DOSSIER,FORMAT,LANGUAGE,ORIGIN,TITLE,ANGLE,RATIONALE,ARGUMENTS,MISSING_ELEMENTS,INSTRUCTIONS,CONTENT_IDS,STATUS,CREATED_AT,UPDATED_AT) VALUES (@id,@d,JSON_VALUE(p,'$.format'),JSON_VALUE(p,'$.language'),@origin,JSON_VALUE(p,'$.title'),JSON_VALUE(p,'$.angle'),JSON_VALUE(p,'$.rationale'),JSON_QUERY(p,'$.arguments'),JSON_QUERY(p,'$.missing_elements'),JSON_VALUE(p,'$.instructions'),JSON_VALUE_ARRAY(p,'$.content_ids'),JSON_VALUE(p,'$.status'),CURRENT_TIMESTAMP(),CURRENT_TIMESTAMP())''',params)
    return id

def edit(dossier,p,id=None):
    with Lease('editorial-proposals/'+dossier):
        if id and not any(x['id']==id and x['status'] in {'PENDING','RETAINED','DISMISSED'} for x in list_proposals(dossier)): raise LookupError('Proposition introuvable ou verrouillée.')
        validate(p,selected(dossier)); save(dossier,p,id)
    return list_proposals(dossier)
