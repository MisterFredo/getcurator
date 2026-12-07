import json
from core.expertise.content_service import load_contents_by_ids
from core.numbers.content_service import get_validated_numbers_for_contents

def batches(ids,language):
    # Bound input size without dropping any source text.
    for offset in range(0,len(ids),20):
        group=ids[offset:offset+20]
        rows=load_contents_by_ids(group,language.lower())
        by_id={c.id:c for c in rows}
        if set(by_id)!=set(group): raise ValueError('Contenus introuvables : '+', '.join(set(group)-set(by_id)))
        numbers=get_validated_numbers_for_contents(group)
        batch=[]; size=0
        for id in group:
            c=by_id[id]
            meta={k:getattr(c,k,None) for k in ('title','excerpt','source_title','source_url','published_at','signal','mecanique','enjeu','friction')}
            meta.update(id=id,numbers=numbers[id])
            body=c.content_body or ''
            for i in range(0,max(1,len(body)),12000):
                item=dict(meta,body=body[i:i+12000],offset=i)
                n=len(json.dumps(item,default=str,ensure_ascii=False))
                if n>48000: raise ValueError('Métadonnées trop volumineuses : '+id)
                if batch and size+n>48000: yield batch; batch=[]; size=0
                batch.append(item); size+=n
        if batch: yield batch


def document_sources(dossier):
    from core.editorial import dossier_documents as docs
    import hashlib
    eligible={(t['document_id'],t['topic_id']) for t in docs.catalogue()}
    result={}
    for t in docs.corpus(dossier):
        if t['status']!='SELECTED' or (t['document_id'],t['topic_id']) not in eligible: continue
        valid={u['unit_id']:u for u in docs.units(t)}
        for u in t['units']:
            if u['unit_id'] not in valid: continue
            ref={k:t[k] for k in ('document_id','topic_id')}
            ref['unit_id']=u['unit_id']
            key='PDF:'+hashlib.sha256(json.dumps(ref,sort_keys=True).encode()).hexdigest()
            result[key]={'id':key,'reference':ref,'document_title':t['document_title'],'title':t['title'],**valid[u['unit_id']]}
    return result

def mixed_batches(job):
    yield from batches(job['ids'],job['language'])
    docs=list(job.get('documents',{}).values())
    for i in range(0,len(docs),20): yield docs[i:i+20]
