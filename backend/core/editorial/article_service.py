"""Generate and validate an Article from a retained Editorial proposal."""
import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from config import BQ_DATASET, BQ_PROJECT
from core.automation.store import Lease
from core.editorial import proposals
from core.editorial.article_brief import validate_brief
from core.editorial.repository import CONTENT, _rows
from utils.llm import run_llm_json

BASE = f"{BQ_PROJECT}.{BQ_DATASET}"
INTERNAL_REFERENCE = re.compile(r"\[S\d+\]", re.IGNORECASE)
REFERENCE_SUFFIX = re.compile(r"[ \t]*(?:\[S\d+\][ \t]*)+(?=[.,;:!?)]|$)", re.IGNORECASE | re.MULTILINE)


SOURCE_COMMENTARY = re.compile(
    r"\b(?:le titre (?:de|du|des)|selon (?:l[’']article|la source|les sources)|"
    r"les (?:sources|textes) (?:fournis(?:es)?|disponibles)|(?:sans|faute de) (?:le )?texte intégral|"
    r"le corpus (?:fourni|disponible)|article headline|the headline (?:in|of|from)|"
    r"according to (?:the source|the article)|the provided (?:sources|corpus)|without the full text)\b",
    re.IGNORECASE,
)


def _proposal(dossier_id, proposal_id):
    proposal = next(
        (item for item in proposals.list_proposals(dossier_id) if item["id"] == proposal_id),
        None,
    )
    if proposal is None or proposal["format"] != "ARTICLE":
        raise LookupError("Proposition Article introuvable.")
    return proposal


def read(dossier_id, proposal_id):
    proposal = _proposal(dossier_id, proposal_id)
    rows = _rows(
        f"""SELECT TO_JSON_STRING(ARTICLE_STATE) AS state FROM `{proposals.TABLE}`
            WHERE ID_DOSSIER=@d AND ID_PROPOSAL=@p""",
        {"d": dossier_id, "p": proposal_id},
    )
    if not rows:
        raise LookupError("Proposition Article introuvable.")
    return {"proposal": proposal, "article": json.loads(rows[0]["state"] or "null")}


def _sources(proposal):
    ids = list(dict.fromkeys(proposal["content_ids"] or []))
    references = list(dict.fromkeys(proposals.refkey(item) for item in proposal["document_references"]))
    news = _rows(
        f"""SELECT ID_CONTENT AS id, TITLE AS title, SOURCE_URL AS url,
              CAST(SOURCE_DATE AS STRING) AS date, SUBSTR(EXCERPT, 1, 2000) AS excerpt,
              SUBSTR(SIGNAL_ANALYTIQUE, 1, 1800) AS signal
            FROM `{CONTENT}`
            WHERE ID_CONTENT IN UNNEST(JSON_VALUE_ARRAY(@ids))""",
        {"ids": json.dumps(ids)},
    ) if ids else []
    docs = _rows(
        f"""WITH requested AS (
              SELECT JSON_VALUE(item, '$[0]') AS document_id,
                     JSON_VALUE(item, '$[1]') AS topic_id,
                     JSON_VALUE(item, '$[2]') AS unit_id
              FROM UNNEST(JSON_QUERY_ARRAY(PARSE_JSON(@refs))) AS item
            )
            SELECT R.document_id, R.topic_id, R.unit_id, D.TITLE AS title, U.PDF_PAGE AS page,
                   SUBSTR(U.FACT, 1, 2000) AS fact, SUBSTR(U.QUOTE, 1, 2000) AS quote
            FROM requested R
            JOIN `{BASE}.RATECARD_DOCUMENT_TOPIC_UNIT` L
              ON L.ID_DOCUMENT=R.document_id AND L.TOPIC_ID=R.topic_id AND L.UNIT_ID=R.unit_id
            JOIN `{BASE}.RATECARD_DOCUMENT_UNIT` U
              ON U.ID_DOCUMENT=L.ID_DOCUMENT AND U.UNIT_ID=L.UNIT_ID
            JOIN `{BASE}.RATECARD_SOURCE_DOCUMENT` D ON D.ID_DOCUMENT=U.ID_DOCUMENT
            WHERE U.VERIFICATION_STATUS='VERIFIED'""",
        {"refs": json.dumps(references)},
    ) if references else []
    news_by_id = {row["id"]: row for row in news}
    documents_by_id = {proposals.refkey(row): row for row in docs}
    if set(ids) != news_by_id.keys() or set(references) != documents_by_id.keys():
        raise ValueError("Des sources de la proposition sont introuvables ou ne sont plus vérifiées.")
    sources = [{"kind": "NEWS", **news_by_id[id]} for id in ids]
    sources += [{"kind": "DOCUMENT", **documents_by_id[key]} for key in references]
    if not sources:
        raise ValueError("La proposition doit comporter au moins une source.")
    return [{"ref": f"S{index}", **source} for index, source in enumerate(sources, 1)]


def _text(title, body):
    if not isinstance(title, str) or not isinstance(body, str):
        raise ValueError("Titre ou texte d’article invalide.")
    title, body = (
        INTERNAL_REFERENCE.sub("", REFERENCE_SUFFIX.sub("", value)).strip()
        for value in (title, body)
    )
