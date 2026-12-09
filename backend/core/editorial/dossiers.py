from uuid import uuid4, uuid5, NAMESPACE_URL
from config import BQ_DATASET, BQ_PROJECT
from core.editorial.repository import PREFIX, _rows
from core.editorial import dossier_contents as corpus
from core.automation.store import Lease

TABLE = f'{PREFIX}_DOSSIER'
DECISIONS = f'{PREFIX}_TOPIC_DECISION'
REVIEWS = f'{PREFIX}_WEEKLY_REVIEW'
FIELDS = '''D.ID_DOSSIER AS id,D.ID_TOPIC AS topic_id,COALESCE(D.ORIGIN, 'WEEKLY_REVIEW') AS origin,D.TITLE AS title,
 D.DESCRIPTION AS description,D.EDITORIAL_ANGLE AS angle,D.STATUS AS status,
 D.ID_FIRST_REVIEW AS first_review_id,D.ID_LAST_REVIEW AS last_review_id,
 CAST(D.CREATED_AT AS STRING) AS created_at,CAST(D.UPDATED_AT AS STRING) AS updated_at,
 CAST(D.LAST_ENRICHED_AT AS STRING) AS last_enriched_at,
 D.MERGED_INTO_DOSSIER_ID AS merged_into_dossier_id,
 CAST(D.MERGED_AT AS STRING) AS merged_at,
 D.ID_UNIVERSE AS universe_id,D.ID_REFERENT_USER AS referent_user_id,
 COALESCE(D.MONDAY_FOLLOWUP,FALSE) AS monday_followup'''


def identifier(topic):
    return str(uuid5(NAMESPACE_URL, 'getcurator:editorial-dossier:'+topic))


def resolve_dossier_id(dossier_id):
    visited = set()
    while dossier_id not in visited:
        visited.add(dossier_id)
        rows = _rows(
            f"SELECT MERGED_INTO_DOSSIER_ID AS target FROM `{TABLE}` WHERE ID_DOSSIER=@id",
            {"id": dossier_id},
        )
        if not rows:
            return None
        target = rows[0]["target"]
        if not target:
            return dossier_id
        dossier_id = target
    raise ValueError("Cycle détecté dans les fusions de dossiers.")


def list_dossiers(limit=100, offset=0):
    return _rows(f'''SELECT {FIELDS}, COALESCE(C.total,0) AS content_count,
      COALESCE(C.selected,0) AS selected_count FROM `{TABLE}` D
      LEFT JOIN (SELECT ID_DOSSIER, COUNT(*) total, COUNTIF(STATUS='SELECTED') selected
      FROM `{corpus.TABLE}` GROUP BY ID_DOSSIER) C USING(ID_DOSSIER)
      ORDER BY D.UPDATED_AT DESC,D.ID_DOSSIER LIMIT @limit OFFSET @offset''', {'limit':limit,'offset':offset})


def read_dossier(id):
    rows = _rows(f'SELECT {FIELDS} FROM `{TABLE}` D WHERE D.ID_DOSSIER=@id', {'id':id})
    if not rows:
        raise LookupError('Dossier introuvable.')
    result = rows[0]
    result['contents'] = corpus.contents(id)
    # Titles and links from the saved review snapshots, not a new Library scan.
    from core.editorial.review_history import read_review
    reviews = {}
    for c in result['contents']:
        rid = c['review_id']
        if rid and rid not in reviews:
            r = read_review(rid)
            reviews[rid] = {i['id']:i for d in (r or {}).get('dossiers',[]) for i in d['contents']}
        item = reviews.get(rid,{}).get(c['id'],{})
        c.update(title=item.get('title') or c['id'], source_url=item.get('source_url'))
    # Load only metadata, never article bodies, for search-origin contents.
    import json
    from config import BQ_PROJECT, BQ_DATASET
    missing = [c['id'] for c in result['contents'] if not c['review_id']]
    if missing:
        table = f'{BQ_PROJECT}.{BQ_DATASET}.RATECARD_CONTENT_ENRICHED'
        loaded = {r['id']:r for r in _rows(f"""SELECT ID_CONTENT AS id,TITLE AS title,SOURCE_URL AS source_url
          FROM `{table}` WHERE ID_CONTENT IN UNNEST(JSON_VALUE_ARRAY(@ids))""", {'ids':json.dumps(missing)})}
        for c in result['contents']:
            item = loaded.get(c['id'])
            if item: c.update(title=item['title'] or c['id'], source_url=item['source_url'])
    return result


def create_manual(title, description, angle):
    title = title.strip()
    if not title or len(title) > 500:
        raise ValueError('Titre obligatoire (500 caractères maximum).')
    id = str(uuid4())
    _rows(f'''INSERT INTO `{TABLE}` (ID_DOSSIER,TITLE,DESCRIPTION,EDITORIAL_ANGLE,
      STATUS,ORIGIN,CREATED_AT,UPDATED_AT)
      VALUES (@id,@title,@description,@angle,'ACTIVE','MANUAL',CURRENT_TIMESTAMP(),CURRENT_TIMESTAMP())''',
      {'id':id,'title':title,'description':description,'angle':angle})
    return read_dossier(id)


def retain(review, topic):
    # Caller holds the topic lease. Existing paused/archived dossiers stay unchanged.
    from core.editorial.dossier_opportunities import dossier_for_topic
    linked_id = dossier_for_topic(topic['topic_id'])
    if linked_id:
        enrich(review, topic)
        return resolve_dossier_id(linked_id)
    id = identifier(topic['topic_id'])
    _rows(f'''MERGE `{TABLE}` T USING (SELECT @id id) S ON T.ID_DOSSIER=S.id
      WHEN NOT MATCHED THEN INSERT (ID_DOSSIER,ID_TOPIC,TITLE,DESCRIPTION,EDITORIAL_ANGLE,
      STATUS,ORIGIN,ID_FIRST_REVIEW,ID_LAST_REVIEW,CREATED_AT,UPDATED_AT)
      VALUES (@id,@topic,@title,@description,@angle,'ACTIVE','WEEKLY_REVIEW',@review,@review,CURRENT_TIMESTAMP(),CURRENT_TIMESTAMP())''',
      {'id':id,'topic':topic['topic_id'],'title':topic['title'],'description':topic.get('development') or '',
       'angle':topic.get('angle') or '', 'review':review['id']})
    enrich(review,topic)
    return id


def enrich(review, topic):
    from core.editorial.dossier_opportunities import dossier_for_topic
    source_id = dossier_for_topic(topic['topic_id']) or identifier(topic['topic_id'])
    while True:
        id = resolve_dossier_id(source_id)
        if id is None:
            return
        with Lease('editorial-dossier/'+id) as lease:
            if resolve_dossier_id(source_id) != id:
                continue
            return _enrich_dossier(id, review, topic, lease)


def _enrich_dossier(id, review, topic, lease):
    rows = _rows(f'SELECT STATUS AS status FROM `{TABLE}` WHERE ID_DOSSIER=@id', {'id':id})
    if not rows or rows[0]['status']!='ACTIVE':
        return
    lease.check()
    corpus.merge_contents(id,[c['id'] for c in topic['contents']],review['id'])
    lease.check()
    _rows(f'''UPDATE `{TABLE}` D
      SET ID_LAST_REVIEW=IF(S.last_end <= DATE(@end),@review,D.ID_LAST_REVIEW),
          LAST_ENRICHED_AT=CURRENT_TIMESTAMP(),UPDATED_AT=CURRENT_TIMESTAMP()
      FROM (
        SELECT X.ID_DOSSIER,
          COALESCE(MAX(R.WEEK_END),DATE '1900-01-01') AS last_end
        FROM `{TABLE}` X
        LEFT JOIN `{REVIEWS}` R ON R.REVIEW_ID=X.ID_LAST_REVIEW
        WHERE X.ID_DOSSIER=@id
        GROUP BY X.ID_DOSSIER
      ) S
      WHERE D.ID_DOSSIER=S.ID_DOSSIER AND D.ID_DOSSIER=@id
        AND D.STATUS='ACTIVE' ''', {'id':id,'review':review['id'],'end':review['end']})


def sync_review(review):
    from core.editorial.dossier_opportunities import TABLE as opportunities
    topics = {r['topic_id'] for r in _rows(f"""
      SELECT ID_TOPIC AS topic_id FROM `{TABLE}`
      WHERE ID_TOPIC IS NOT NULL AND (
        STATUS='ACTIVE' OR NULLIF(MERGED_INTO_DOSSIER_ID, '') IS NOT NULL
      ) AND ID_TOPIC NOT IN (SELECT ID_TOPIC FROM `{opportunities}`)
      UNION DISTINCT
      SELECT O.ID_TOPIC AS topic_id FROM `{opportunities}` O
      JOIN `{DECISIONS}` T USING (ID_TOPIC) WHERE T.STATUS='RETAINED'
    """, {})}
    for topic in review['dossiers']:
        if topic['topic_id'] in topics:
            enrich(review,topic)


def backfill():
    from core.editorial.review_history import read_review
    rows = _rows(f'''SELECT ID_TOPIC AS topic_id,ID_REVIEW AS review_id FROM `{DECISIONS}`
      QUALIFY ROW_NUMBER() OVER(PARTITION BY ID_TOPIC ORDER BY UPDATED_AT DESC,CREATED_AT DESC)=1
      AND STATUS='RETAINED' ''', {})
    done, missing = [], []
    for row in rows:
        with Lease('weekly-topic/'+row['topic_id']):
            review=read_review(row['review_id'])
            topic=next((d for d in (review or {}).get('dossiers',[]) if d['topic_id']==row['topic_id']),None)
            if not topic:
                missing.append(row['topic_id']); continue
            done.append(retain(review,topic))
    # Replay saved reviews in chronological order; no generation or Library access.
    for row in _rows(f'SELECT REVIEW_ID AS id FROM `{REVIEWS}` ORDER BY WEEK_END,CREATED_AT,REVIEW_ID', {}):
        review=read_review(row['id'])
        if review: sync_review(review)
    return {'recovered':len(done),'missing':missing}


def update(id,title,description,angle,status,settings=None):
    if status not in {'ACTIVE','PAUSED','ARCHIVED','DISMISSED'} or not title.strip():
        raise ValueError('Titre ou statut invalide.')
    settings = settings or {}
    with Lease('editorial-dossier/'+id) as lease:
        previous = read_dossier(id)
        if previous['merged_into_dossier_id']:
            raise ValueError('Ce dossier a été fusionné.')
        universe_id = settings.get('universe_id', previous['universe_id'])
        referent_id = settings.get('referent_user_id', previous['referent_user_id'])
        followup = settings.get('monday_followup', previous['monday_followup'])
        if universe_id and universe_id != previous['universe_id']:
            universe_table = f'{BQ_PROJECT}.{BQ_DATASET}.RATECARD_UNIVERSE'
            if not _rows(f'SELECT ID_UNIVERSE FROM `{universe_table}` WHERE ID_UNIVERSE=@id LIMIT 1',
                         {'id': universe_id}):
                raise ValueError('Univers GetCurator introuvable.')
        if referent_id and referent_id != previous['referent_user_id']:
            from core.user.user_service import get_user_by_id
            user = get_user_by_id(referent_id)
            if not user or user.get('IS_ACTIVE') is False:
                raise ValueError('Choisis un utilisateur ou un expert GetCurator actif.')
        lease.check()
        _rows(f'''UPDATE `{TABLE}` SET TITLE=@title,DESCRIPTION=@description,EDITORIAL_ANGLE=@angle,
          STATUS=@status,ARCHIVED_AT=IF(@status='ARCHIVED',COALESCE(ARCHIVED_AT,CURRENT_TIMESTAMP()),NULL),
          ID_UNIVERSE=NULLIF(@universe,''),ID_REFERENT_USER=NULLIF(@referent,''),
          MONDAY_FOLLOWUP=@followup,UPDATED_AT=CURRENT_TIMESTAMP() WHERE ID_DOSSIER=@id''',
          {'id':id,'title':title.strip(),'description':description,'angle':angle,'status':status,
           'universe':universe_id or '', 'referent':referent_id or '', 'followup':followup})
    return read_dossier(id)


def change_content(id,content_id,status):
    with Lease('editorial-dossier/'+id):
        if resolve_dossier_id(id) != id:
            raise ValueError('Dossier introuvable ou fusionné.')
        corpus.set_status(id,content_id,status)
    return read_dossier(id)


def change_status(id, status):
    if status not in {'ACTIVE', 'DISMISSED'}:
        raise ValueError('Statut invalide.')
    with Lease('editorial-dossier/'+id):
        rows = _rows(f'SELECT STATUS AS status, MERGED_INTO_DOSSIER_ID AS merged_into FROM `{TABLE}` WHERE ID_DOSSIER=@id', {'id':id})
        if not rows:
            raise LookupError('Dossier introuvable.')
        if rows[0]['merged_into']:
            raise ValueError('Ce dossier a été fusionné.')
        current = rows[0]['status']
        if current != status:
            if status == 'ACTIVE' and current != 'DISMISSED':
                raise ValueError('Seul un dossier écarté peut être restauré ici.')
            _rows(f"""UPDATE `{TABLE}` SET STATUS=@status, ARCHIVED_AT=NULL,
                UPDATED_AT=CURRENT_TIMESTAMP() WHERE ID_DOSSIER=@id AND STATUS=@current""",
                {'id':id,'status':status,'current':current})
    return read_dossier(id)
