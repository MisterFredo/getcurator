"""Server-side PDF evidence loading and deterministic provenance helpers."""
from core.touch.notebook_models import TouchDocumentEvidence, TouchDocumentReference


def reference_key(ref):
    return (ref.document_id, ref.topic_id, ref.unit_id)


def merge_document_references(refs):
    return list({reference_key(ref): ref for ref in refs}.values())


def load_document_evidence(refs):
    refs = merge_document_references(refs)
    if not refs:
        return []
    from config import BQ_PROJECT, BQ_DATASET
    from utils.bigquery_utils import query_bq
    import json
    base = f"{BQ_PROJECT}.{BQ_DATASET}"
    rows = query_bq(f'''WITH requested AS (
      SELECT JSON_VALUE(r,'$.document_id') document_id,
             JSON_VALUE(r,'$.topic_id') topic_id,
             JSON_VALUE(r,'$.unit_id') unit_id
      FROM UNNEST(JSON_QUERY_ARRAY(@refs)) r
    ) SELECT DISTINCT r.document_id,r.topic_id,r.unit_id,d.TITLE document_title,
      u.PDF_PAGE page,u.FACT fact,u.QUOTE quote
    FROM requested r
    JOIN `{base}.RATECARD_DOCUMENT_TOPIC` t ON t.ID_DOCUMENT=r.document_id AND t.TOPIC_ID=r.topic_id
    JOIN `{base}.RATECARD_DOCUMENT_TOPIC_UNIT` l ON l.ID_DOCUMENT=r.document_id AND l.TOPIC_ID=r.topic_id AND l.UNIT_ID=r.unit_id
    JOIN `{base}.RATECARD_DOCUMENT_UNIT` u ON u.ID_DOCUMENT=r.document_id AND u.UNIT_ID=r.unit_id
    JOIN `{base}.RATECARD_SOURCE_DOCUMENT` d ON d.ID_DOCUMENT=r.document_id
    WHERE COALESCE(d.DOCUMENT_TYPE,'PDF')='PDF' AND t.QUALITY_STATUS='ACCEPTED'
      AND t.QUALITY_VALIDATED_AT IS NOT NULL AND COALESCE(t.EDITORIAL_STATUS,'REVIEW') IN ('REVIEW','SELECTED')
      AND NULLIF(t.MERGED_INTO_TOPIC_ID,'') IS NULL AND u.VERIFICATION_STATUS='VERIFIED'
    ''', {'refs': json.dumps([r.model_dump() for r in refs])}) or []
    found = {}
    for row in rows:
        r = dict(row)
        ref = TouchDocumentReference(**{k:r[k] for k in ('document_id','topic_id','unit_id')})
        key = reference_key(ref)
        if key in found or not (r['fact'] or '').strip() or not (r['document_title'] or '').strip():
            raise ValueError(f'Preuve documentaire invalide ou ambiguë : {key}')
        found[key] = TouchDocumentEvidence(reference=ref, document_title=r['document_title'], page=r['page'], fact=r['fact'], quote=r['quote'] or '')
    if set(found) != {reference_key(r) for r in refs}:
        raise ValueError('Certaines preuves PDF sont absentes ou ne sont plus éligibles.')
    return [found[reference_key(r)] for r in refs]
