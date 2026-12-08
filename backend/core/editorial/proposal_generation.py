import json
from utils.llm import run_llm_json
from core.editorial.proposal_prompt import SYSTEM,ANALYSIS,FINAL
from core.editorial.proposals import validate
from core.editorial.article_brief import validate_brief

def call(instruction,data):
    prompt=instruction+'\n'+json.dumps(data,ensure_ascii=False,default=str)
    raw=run_llm_json(prompt=prompt,system_prompt=SYSTEM,profile='smart',temperature=0,operation='editorial_proposal_generation')
    result=json.loads(raw)
    if not isinstance(result,dict): raise ValueError('Réponse JSON invalide.')
    return result

def analyze(batch):
    ids={c['id'] for c in batch}; notes=call(ANALYSIS,batch)['notes']; covered=set()
    if not isinstance(notes,list): raise ValueError('Notes invalides.')
    for n in notes:
        refs=set(n['content_ids'])
        if not refs or not refs<=ids or not n['statement'].strip(): raise ValueError('Note invalide.')
        covered.update(refs)
    if covered!=ids: raise ValueError('Couverture documentaire incomplète.')
    return notes

def generate(job,history):
    data={'notes':job['notes'],'history':history,'language':job['language'],'formats':job['formats'],'instructions':job['instructions']}
    chosen = job.get('opportunities', [])
    if chosen:
        data['selected_opportunities'] = [
            {key: item[key] for key in ('title','angle','development','date')} for item in chosen
        ]
    if len(json.dumps(data,ensure_ascii=False))>180000: raise ValueError('Consolidation trop volumineuse : réduire le corpus sélectionné.')
    result=call(FINAL,data)['proposals']; out=[]; seen={(p['format'],p['title'].strip().casefold()) for p in history}
    if not isinstance(result,list): raise ValueError('Propositions invalides.')
    for p in result:
        analysis=p.get('knowledge_analysis',{})
        p={k:p[k] for k in ('format','title','angle','rationale','arguments','missing_elements','content_ids')}
        if p['format'] == 'ARTICLE':
            if not isinstance(analysis, dict):
                raise ValueError('Analyse de proposition Article invalide.')
            analysis = {**analysis, 'article_brief': validate_brief(analysis.get('article_brief'))}
        if chosen:
            if not isinstance(analysis, dict):
                raise ValueError('Analyse de proposition invalide.')
            analysis = {**analysis, 'opportunities': [
                {key: item[key] for key in ('id','title','date')} for item in chosen
            ]}
        p['knowledge_analysis']=analysis
        p.update(language=job['language'],instructions=job['instructions'],status='PENDING')
        refs=job.get('documents',{})
        # Validate opaque source identifiers before separating news and PDF.
        allowed=set(job['ids'])|set(refs)
        if not p['content_ids'] or not set(p['content_ids'])<=allowed: raise ValueError('Références inconnues.')
        for a in p['arguments']:
            if not a['content_ids'] or not set(a['content_ids'])<=set(p['content_ids']): raise ValueError('Argument hors corpus.')
            a['document_references']=[refs[k]['reference'] for k in a['content_ids'] if k in refs]
            a['content_ids']=[k for k in a['content_ids'] if k not in refs]
        p['document_references']=[refs[k]['reference'] for k in p['content_ids'] if k in refs]
        p['content_ids']=[k for k in p['content_ids'] if k not in refs]
        validate(p,job['ids'],[v['reference'] for v in refs.values()])
        if p['format'] not in job['formats'] or not p['arguments']: raise ValueError('Format ou arguments invalides.')
        key=(p['format'],p['title'].strip().casefold())
        if key not in seen: out.append(p); seen.add(key)
    return out
