import json,logging
from uuid import uuid4,uuid5,NAMESPACE_URL
from core.automation.store import Lease,Busy
from core.editorial.repository import PREFIX,_rows
from core.editorial import proposals,proposal_corpus,proposal_generation,dossiers
TABLE=f'{PREFIX}_PROPOSAL_JOB'

def latest(d):
    rows = _rows(f'''SELECT TO_JSON_STRING(STATE) AS state FROM `{TABLE}`
      WHERE ID_DOSSIER=@d
      ORDER BY CASE JSON_VALUE(STATE, '$.status')
        WHEN 'RUNNING' THEN 0 WHEN 'QUEUED' THEN 0 WHEN 'FAILED' THEN 1 ELSE 2
      END, CREATED_AT DESC, ID_JOB DESC
      LIMIT 1''', {'d':d})
    return json.loads(rows[0]['state']) if rows else None

def save(j):
    _rows(f'UPDATE `{TABLE}` SET STATE=PARSE_JSON(@s),UPDATED_AT=CURRENT_TIMESTAMP() WHERE ID_JOB=@id',{'id':j['id'],'s':json.dumps(j,ensure_ascii=False,default=str)})

def start(d,language,formats,instructions,corpus_type="NEWS"):
    with Lease('editorial-proposal-start/'+d):
        dossier = dossiers.read_dossier(d)
        if dossier['merged_into_dossier_id']:
            raise ValueError('Ce dossier a été fusionné.')
        j=latest(d)
        if j and j['status']!='COMPLETE': return j
        ids=proposals.selected(d) if corpus_type!='DOCUMENTS' else []
        documents=proposal_corpus.document_sources(d) if corpus_type!='NEWS' else {}
        if not ids and not documents: raise ValueError('Corpus vide.')
        j=dict(id=str(uuid4()),dossier=d,language=language,formats=formats,instructions=instructions,ids=ids,documents=documents,corpus_type=corpus_type,status='QUEUED',cursor=0,notes=[],error=None)
        _rows(f'INSERT INTO `{TABLE}` (ID_JOB,ID_DOSSIER,STATE,CREATED_AT,UPDATED_AT) VALUES (@id,@d,PARSE_JSON(@s),CURRENT_TIMESTAMP(),CURRENT_TIMESTAMP())',{'id':j['id'],'d':d,'s':json.dumps(j)})
        return j

def run(d,id):
    try:
        with Lease('editorial-proposal-worker/'+d) as lease:
            if dossiers.resolve_dossier_id(d) != d:
                return
            j=latest(d)
            if not j or j['id']!=id or j['status']=='COMPLETE': return
            try:
                j.update(status='RUNNING',error=None); save(j)
                if 'batches' not in j:
                    j['batches']=list(proposal_corpus.mixed_batches(j)); j['total']=len(j['batches']); save(j)
                while j['cursor']<j['total']:
                    notes=proposal_generation.analyze(j['batches'][j['cursor']]); lease.check(); j['notes'].extend(notes); j['cursor']+=1; save(j)
                with Lease('editorial-proposals/'+d):
                    if 'result' not in j:
                        j['result']=proposal_generation.generate(j,proposals.list_proposals(d)); lease.check(); save(j)
                    for i,p in enumerate(j['result']):
                        lease.check(); proposals.save(d,p,str(uuid5(NAMESPACE_URL,f'{id}:{i}')),origin='AI')
                j.update(status='COMPLETE',count=len(j['result'])); j.pop('batches',None); j.pop('notes',None); save(j)
            except Exception as e:
                logging.exception('Proposal job %s',id); lease.check(); j.update(status='FAILED',error=str(e)[:2000]); save(j)
    except Busy: return

def public(j):
    return {k:v for k,v in j.items() if k not in {'batches','notes','result','ids','documents'}} if j else None
