import json
from uuid import uuid4
from core.editorial.repository import PREFIX, _rows
from core.editorial import dossiers, dossier_contents
from core.automation.store import Lease
from core.touch.search_models import TouchResearchBrief
from core.touch.guided_research_models import TouchGuidedResearchPlan

TABLE = f'{PREFIX}_DOSSIER_SEARCH_JOB'
PLAN = f'{PREFIX}_DOSSIER_RESEARCH_PLAN'

def encode(value):
    return json.dumps(value, ensure_ascii=False)

def read_plan(d):
    rows = _rows(f'SELECT TO_JSON_STRING(STATE) AS state FROM `{PLAN}` WHERE ID_DOSSIER=@d', {'d':d})
    return json.loads(rows[0]['state']) if rows else None

def save_plan(d, plan, history):
    dossiers.read_dossier(d)
    if not plan.ready_for_search: raise ValueError('Plan non validable.')
    state = {'plan':plan.model_dump(mode='json'),'history':[x.model_dump(mode='json') for x in history]}
    with Lease('editorial-dossier/'+d):
        if dossiers.resolve_dossier_id(d) != d:
            raise ValueError('Ce dossier a été fusionné.')
        _rows(f'''MERGE `{PLAN}` T USING (SELECT @d id) S ON T.ID_DOSSIER=S.id
        WHEN MATCHED THEN UPDATE SET STATE=PARSE_JSON(@s),UPDATED_AT=CURRENT_TIMESTAMP()
        WHEN NOT MATCHED THEN INSERT(ID_DOSSIER,STATE,UPDATED_AT) VALUES(@d,PARSE_JSON(@s),CURRENT_TIMESTAMP())''', {'d':d,'s':encode(state)})
    return state

def read(d,id):
    rows=_rows(f'SELECT TO_JSON_STRING(STATE) AS state FROM `{TABLE}` WHERE ID_DOSSIER=@d AND ID_JOB=@id',{'d':d,'id':id})
    if not rows: raise LookupError('Recherche introuvable.')
    return json.loads(rows[0]['state'])

def history(d):
    return _rows(f'''SELECT ID_JOB AS id,JSON_VALUE(STATE,'$.status') AS status,JSON_VALUE(STATE,'$.brief.query') AS query,
      CAST(CREATED_AT AS STRING) AS created_at,JSON_VALUE(STATE,'$.integrated_count') AS integrated_count
      FROM `{TABLE}` WHERE ID_DOSSIER=@d ORDER BY CREATED_AT DESC,ID_JOB DESC''',{'d':d})

def save(j):
    _rows(f'UPDATE `{TABLE}` SET STATE=PARSE_JSON(@s),UPDATED_AT=CURRENT_TIMESTAMP() WHERE ID_DOSSIER=@d AND ID_JOB=@id',{'d':j['dossier'],'id':j['id'],'s':encode(j)})

def start(d,brief):
    with Lease('editorial-dossier/'+d):
        dossier=dossiers.read_dossier(d)
        if dossier['status']!='ACTIVE': raise ValueError('Dossier non actif.')
        if any(x['status'] in ('QUEUED','RUNNING') for x in history(d)): raise ValueError('Une recherche est déjà en cours. Reprenez-la.')
        brief.selected_content_ids=[x['id'] for x in dossier['contents'] if x['status']=='SELECTED']
        brief.dismissed_content_ids=[x['id'] for x in dossier['contents'] if x['status']=='DISMISSED']
        brief.previously_proposed_content_ids=[]
        plan=read_plan(d)
        if plan:
            framing=plan['plan']
            if not brief.prepared_interpretation:
                brief.query += '\nCadrage permanent : '+ framing.get('central_question','')+'\n'+framing.get('scope_summary','')+'\nObjectif : '+framing.get('objective','')
            exclusions=framing.get('exclusions',[])
            if exclusions:
                text='\nExclusions éditoriales impératives : '+ '; '.join(exclusions)
                brief.query+=text
                if brief.prepared_interpretation:
                    brief.prepared_interpretation.scope_summary+=text
                    brief.prepared_interpretation.editorial_cautions.extend(exclusions)
        j=dict(id=str(uuid4()),dossier=d,status='QUEUED',brief=brief.model_dump(mode='json'),selected=[],dismissed=[],error=None)
        _rows(f'INSERT INTO `{TABLE}` (ID_JOB,ID_DOSSIER,STATE,CREATED_AT,UPDATED_AT) VALUES(@id,@d,PARSE_JSON(@s),CURRENT_TIMESTAMP(),CURRENT_TIMESTAMP())',{'id':j['id'],'d':d,'s':encode(j)})
        return j

def selection(d,id,selected,dismissed):
    with Lease('editorial-search/'+id):
        j=read(d,id)
        if j['status'] not in ('COMPLETED','PARTIAL'): raise ValueError('Recherche non modifiable.')
        allowed={x['content_id'] for x in j['result']['candidates']}
        if not set(selected+dismissed)<=allowed or set(selected)&set(dismissed): raise ValueError('Sélection invalide.')
        j.update(selected=list(dict.fromkeys(selected)),dismissed=list(dict.fromkeys(dismissed))); save(j); return j

def validate(d,id):
    with Lease('editorial-search/'+id), Lease('editorial-dossier/'+d):
        j=read(d,id)
        if j['status']=='VALIDATED': return j
        if j['status'] not in ('COMPLETED','PARTIAL'): raise ValueError('Recherche non validable.')
        if dossiers.read_dossier(d)['status']!='ACTIVE': raise ValueError('Dossier non actif.')
        # Insert-only: existing human decisions always win, including concurrent weekly enrichment.
        for status,ids in [('SELECTED',j['selected']),('DISMISSED',j['dismissed'])]:
            _rows(f'''MERGE `{dossier_contents.TABLE}` T USING (SELECT DISTINCT id FROM UNNEST(JSON_VALUE_ARRAY(@ids)) id) S
            ON T.ID_DOSSIER=@d AND T.ID_CONTENT=S.id WHEN NOT MATCHED THEN INSERT
            (ID_DOSSIER,ID_CONTENT,ORIGIN,STATUS,CREATED_AT,UPDATED_AT) VALUES(@d,S.id,@origin,@status,CURRENT_TIMESTAMP(),CURRENT_TIMESTAMP())''',{'d':d,'ids':encode(ids),'origin':'SEARCH:'+id,'status':status})
        count=sum(x['origin']=='SEARCH:'+id and x['status']=='SELECTED' for x in dossier_contents.contents(d))
        _rows(f'UPDATE `{dossiers.TABLE}` SET UPDATED_AT=CURRENT_TIMESTAMP(),LAST_ENRICHED_AT=CURRENT_TIMESTAMP() WHERE ID_DOSSIER=@d',{'d':d})
        j.update(status='VALIDATED',integrated_count=count); save(j); return j
