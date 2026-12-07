import logging
from core.automation.store import Lease, Busy
from core.editorial import dossier_search as search
from core.touch.search_models import TouchResearchBrief
from core.touch.search_service import search_touch_contents

def run(d,id):
    try:
        with Lease('editorial-search/'+id) as lease:
            j=search.read(d,id)
            if j['status'] not in ('QUEUED','RUNNING','FAILED'): return
            try:
                j.update(status='RUNNING',error=None); search.save(j)
                outcome=search_touch_contents(brief=TouchResearchBrief.model_validate(j['brief']))
                result=outcome.model_dump(mode='json')
                for c in result['candidates']:
                    for key in ('content_body','signal_analytique','mecanique_expliquee','enjeu_strategique','point_de_friction','chiffres'): c.pop(key,None)
                decisions={x['content_id']:x for x in result['evaluation']['decisions']}
                ids=[c['content_id'] for c in result['candidates']]
                selected=[i for i in ids if i in decisions and decisions[i]['relevance']!='OUT_OF_SCOPE' and decisions[i]['relevance_score']>=80]
                partial=outcome.used_fallback or bool(outcome.errors) or any(i not in decisions for i in ids)
                lease.check(); j.update(result=result,selected=selected,status='PARTIAL' if partial else 'COMPLETED'); search.save(j)
            except Exception as exc:
                logging.exception('Dossier search %s',id); lease.check(); j.update(status='FAILED',error=str(exc)[:2000]); search.save(j)
    except Busy: return
