import json
from core.editorial.repository import PREFIX, _rows

TABLE = f'{PREFIX}_DOSSIER_CONTENT'


def merge_contents(dossier_id, ids, review_id='', origin='WEEKLY_REVIEW'):
    ids = sorted(set(ids))
    if not ids:
        return
    _rows(f'''MERGE `{TABLE}` T
      USING (SELECT DISTINCT id FROM UNNEST(JSON_VALUE_ARRAY(@ids)) id) S
      ON T.ID_DOSSIER=@dossier AND T.ID_CONTENT=S.id
      WHEN NOT MATCHED THEN INSERT
      (ID_DOSSIER,ID_CONTENT,ID_REVIEW,ORIGIN,STATUS,CREATED_AT,UPDATED_AT)
      VALUES (@dossier,S.id,NULLIF(@review,''),@origin,'SELECTED',CURRENT_TIMESTAMP(),CURRENT_TIMESTAMP())''',
      {'dossier': dossier_id, 'ids': json.dumps(ids), 'review': review_id, 'origin': origin})


def contents(dossier_id):
    return _rows(f'''SELECT ID_CONTENT AS id, ID_REVIEW AS review_id, ORIGIN AS origin,
      STATUS AS status, CAST(CREATED_AT AS STRING) AS created_at
      FROM `{TABLE}` WHERE ID_DOSSIER=@id ORDER BY CREATED_AT DESC, ID_CONTENT''', {'id': dossier_id})


def set_status(dossier_id, content_id, status):
    if status not in {'SELECTED','DISMISSED'}:
        raise ValueError('Statut de contenu invalide.')
    if not any(c['id']==content_id for c in contents(dossier_id)):
        raise LookupError('Contenu absent du dossier.')
    _rows(f'''UPDATE `{TABLE}` SET STATUS=@status, UPDATED_AT=CURRENT_TIMESTAMP()
      WHERE ID_DOSSIER=@id AND ID_CONTENT=@content''', {'id':dossier_id,'content':content_id,'status':status})
