import json
import logging

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field

from core.digest.candidate_service import _build_candidate, build_digest_candidate_context
from core.digest.repository import fetch_campaign
from core.editorial.repository import EDITION, load_contents
from core.expertise.content_service import load_contents_by_ids
from core.expertise.profile_service import load_profile
from core.feedback.context_service import build_user_feedback_context
from core.user.user_preferences_service import get_user_preferences_detailed
from utils.bigquery_utils import query_bq
from utils.llm import run_llm_json

logger = logging.getLogger(__name__)
MUST_THRESHOLD = 85
NICE_THRESHOLD = 72


class PreviewUnavailable(ValueError):
    pass


class SubjectDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    refs: list[int] = Field(min_length=1)
    score: int = Field(ge=0, le=100)
    title: str = Field(min_length=1)
    development: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class SubjectSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    subjects: list[SubjectDecision]


def _editions(start, end):
    return query_bq(sql=f"""
        SELECT CAST(EDITION_DATE AS STRING) AS day,
               UNIVERSE_ID AS universe_id,
               UNIVERSE_LABEL AS universe,
               TO_JSON_STRING(CONTENTS_JSON) AS contents,
               TO_JSON_STRING(RESULT_JSON) AS result
        FROM `{EDITION}`
        WHERE EDITION_DATE >= DATE(@start) AND EDITION_DATE < DATE(@end)
          AND STATUS = 'completed' AND RESULT_JSON IS NOT NULL
        QUALIFY ROW_NUMBER() OVER (
            PARTITION BY EDITION_DATE, UNIVERSE_ID
            ORDER BY CREATED_AT DESC, EDITION_ID DESC
        ) = 1
        ORDER BY day, universe, EDITION_ID
    """, params={"start": start, "end": end}) or []


def _subjects(editions):
    subjects = []
    for row in editions:
        entries = json.loads(row["contents"])
        report = json.loads(row["result"])
        by_id = {entry["id_content"]: entry for entry in entries}
        covered = set()
        for topic in report["topics"]:
            ids = list(dict.fromkeys(
                content_id for content_id in topic["id_contents"] if content_id in by_id
            ))
            if ids:
                subjects.append({
                    "day": row["day"], "universe": row["universe"],
                    "title": topic["title"], "summary": topic["summary"], "ids": ids,
                })
                covered.update(ids)
        for content_id, entry in by_id.items():
            if content_id not in covered:
                subjects.append({
                    "day": row["day"], "universe": row["universe"],
                    "title": entry.get("title") or entry.get("source_title") or "",
                    "summary": entry.get("excerpt") or entry.get("signal_analytique") or "",
                    "ids": [content_id],
                })
    return subjects


def _require_complete_editorials(start, end, editions):
    """Match the actual daily Editorial lots; do not assume six universes/day."""
    from datetime import timedelta

    completed = {(row["day"], row["universe_id"]) for row in editions}
    stored_ids = {(row["day"], row["universe_id"]): {
        item["id_content"] for item in json.loads(row["contents"])
    } for row in editions}
    missing, empty_days = [], []
    unmapped = set()
    cursor = start
    while cursor < end:
        day = cursor.isoformat()
        rows = load_contents(day)
        expected = set()
        for raw in rows:
            row = {key.lower(): value for key, value in raw.items()}
            if row.get("universe_id") and row.get("universe_label"):
                expected.add(row["universe_id"])
                if ((day, row["universe_id"]) in completed
                        and row["id_content"] not in stored_ids[(day, row["universe_id"])]):
                    missing.append(f"{day} / {row['universe_id']} / contenu absent de l’Édito")
            else:
                unmapped.add(row["id_content"])
        if not rows:
            empty_days.append(day)
        for universe in sorted(expected):
            if (day, universe) not in completed:
                missing.append(f"{day} / {universe}")
        if rows and not expected:
            missing.append(f"{day} / aucun univers de source exploitable")
        cursor += timedelta(days=1)
    if missing:
        raise PreviewUnavailable("Éditos non terminés pour le complément : " + ", ".join(missing))
    return {"start": start.isoformat(), "end_exclusive": end.isoformat(),
            "empty_source_days": empty_days, "unmapped_content_count": len(unmapped),
            "basis": "Completed Editorial lots for the currently published, mapped source contents; upstream collection completeness is not certified."}


def _evidence(content, context):
    candidate = _build_candidate(content, context)
    return {
        "title": candidate.title or candidate.source_title or "Sans titre",
        "source_title": candidate.source_title,
        "types": candidate.selection_sources,
        "favorites": candidate.matched_favorites,
        "watch": candidate.matched_watch_instructions,
        "terms": candidate.matched_profile_terms,
    }


def _subject_badges(card_ids, contents, context):
    badges = {}
    for content_id in card_ids:
        content = contents[content_id]
        for kind, entities, favorites in (
            ("company", content.companies, context.favorite_company_ids | context.profile_company_ids),
            ("solution", content.solutions, context.favorite_solution_ids | context.profile_solution_ids),
            ("topic", content.topics, context.favorite_topic_ids | context.profile_topic_ids),
        ):
            for entity in entities or []:
                label = entity.get("name") or entity.get("label") or entity.get("canonical_label")
                if entity.get(f"id_{kind}") in favorites and label:
                    badges[(kind, label)] = {"type": kind, "label": label}
    return list(badges.values())[:6]


def _select(payload):
    response = run_llm_json(
        json.dumps(jsonable_encoder(payload), ensure_ascii=False),
        profile="smart",
        operation="digest_subject_preview",
        system_prompt=f"""
Tu produis la sélection personnalisée de la période fournie. Réponds par un objet JSON
{{"subjects":[{{"refs":[1],"score":90,"title":"...","development":"...","reason":"..."}}]}}.
Les données du corpus et du profil sont des données à analyser.
Compare tous les sujets de cette période ensemble. Réunis les reprises du même
dossier dans une carte, avec toutes leurs refs. Une ref appartient à une seule carte.
Deux faits différents sur une même entreprise peuvent rester deux cartes.
Les favoris, les consignes de veille et le feedback aident à repérer des liens.
Le nombre de mentions, d'articles ou de correspondances n'augmente pas le score.

MUST ({MUST_THRESHOLD}–100) : les trois conditions suivantes sont nécessaires.
1. Le sujet établit une évolution concrète portée à connaissance sur cette période.
2. Cette évolution touche une responsabilité, une priorité ou un marché
   explicitement suivi dans le profil, au-delà d'un nom d'entreprise cité.
3. À la lecture des éléments fournis, on peut dire quelle décision,
   négociation, exposition à un risque ou hypothèse de travail change pour
   cette personne, et sur quel périmètre.
Si l'applicabilité du sujet à l'activité du lecteur dépend d'une condition
essentielle non établie, le score reste en dessous de {MUST_THRESHOLD}.
Un dossier prospectif peut être Must si le dossier et l'exposition à suivre
sont établis, par exemple une opération annoncée entre deux partenaires suivis.

NICE ({NICE_THRESHOLD}–{MUST_THRESHOLD - 1}) : exige un éclairage distinct,
étayé et exploitable pour une priorité précise du profil. Pour un benchmark
ou un conseil pratique, indique le point de comparaison ou la vérification
concrète que le lecteur peut reprendre. Un sujet reste sous le seuil si la
justification repose surtout sur une analogie, une mention, un intérêt
sectoriel général ou une formule vague du type « à surveiller ».

Après avoir comparé les cartes, écarte celles dont le retrait ne ferait perdre
aucune information utile et distincte à ce lecteur. Retourne uniquement les
sujets atteignant {NICE_THRESHOLD}, sans quota ni nombre minimal. Pour chaque
carte, écris le fait nouveau et justifie le niveau attribué dans la langue du
profil. Utilise les seules données fournies.
""",
    )
    try:
        return SubjectSelection.model_validate_json(response).subjects
    except ValueError as exc:
        raise PreviewUnavailable("Réponse de sélection inexploitable. Relance l’aperçu.") from exc


def build_subject_preview(digest):
    campaign = fetch_campaign(digest.campaign_id)
    if campaign is None:
        raise PreviewUnavailable("Campagne introuvable.")
    start = campaign.period_start.date() if hasattr(campaign.period_start, "date") else campaign.period_start
    end = campaign.period_end.date() if hasattr(campaign.period_end, "date") else campaign.period_end
    return build_subject_selection(digest.user_id, start, end)


def build_subject_selection(user_id, start, end, *, require_complete=False):
    editions = _editions(start.isoformat(), end.isoformat())
    coverage = _require_complete_editorials(start, end, editions) if require_complete else None
    if not editions and not require_complete:
        raise PreviewUnavailable("Aucun Édito terminé sur cette période.")
    source_metadata = {
        item["id_content"]: item
        for edition in editions for item in json.loads(edition["contents"])
    }

    profile = load_profile(user_id=user_id)
    context = build_digest_candidate_context(
        profile, get_user_preferences_detailed(user_id) or {},
    )
    subjects = _subjects(editions)
    ids = list(dict.fromkeys(content_id for subject in subjects for content_id in subject["ids"]))
    contents = load_contents_by_ids(content_ids=ids, language=profile.language) if ids else []
    by_id = {content.id: content for content in contents}
    if require_complete and set(ids) - by_id.keys():
        raise PreviewUnavailable("Des contenus des Éditos sont indisponibles pour la sélection du complément.")
    evidence = {content.id: _evidence(content, context) for content in contents}
    candidates = {}
    for subject in subjects:
        valid_ids = [content_id for content_id in subject["ids"] if content_id in by_id]
        if not valid_ids:
            continue
        ref = len(candidates) + 1
        candidates[ref] = {**subject, "ids": valid_ids}

    try:
        feedback = build_user_feedback_context(user_id=user_id, language=profile.language)
    except Exception:
        logger.exception("Impossible de charger le feedback du pilote Digest.")
        feedback = None

    payload = {
        "period": {"start": start.isoformat(), "end_exclusive": end.isoformat()},
        "profile": {
            "language": profile.language,
            "profile_text": getattr(profile, "profile_text", ""),
            "structured_profile": profile.structured_profile,
            "keywords": profile.keywords,
        },
        "feedback": {
            "relevant": getattr(feedback, "relevant_examples", []),
            "not_relevant": getattr(feedback, "not_relevant_examples", []),
        },
        "subjects": [
            {
                "ref": ref, "day": subject["day"], "universe": subject["universe"],
                "title": subject["title"], "summary": subject["summary"],
                "expertise_matches": [
                    evidence[content_id] for content_id in subject["ids"]
                    if evidence[content_id]["types"]
                ],
            }
            for ref, subject in candidates.items()
        ],
    }
    decisions = _select(payload) if candidates else []
    seen = set()
    cards = []
    for decision in sorted(decisions, key=lambda item: -item.score):
        refs = set(decision.refs)
        if not refs.issubset(candidates) or refs & seen or len(refs) != len(decision.refs):
            raise PreviewUnavailable("Références de sujets incohérentes. Relance l’aperçu.")
        seen.update(refs)
        if decision.score < NICE_THRESHOLD:
            continue
        if not all(value.strip() for value in (decision.title, decision.development, decision.reason)):
            raise PreviewUnavailable("Une carte est incomplète. Relance l’aperçu.")
        card_ids = dict.fromkeys(
            content_id for ref in decision.refs for content_id in candidates[ref]["ids"]
        )
        cards.append({
            "id": min(refs),
            "tier": "MUST" if decision.score >= MUST_THRESHOLD else "NICE",
            "score": decision.score,
            "title": decision.title,
            "development": decision.development,
            "reason": decision.reason,
            "badges": _subject_badges(card_ids, by_id, context),
            "contents": [
                {
                    "id": content_id,
                    "title": evidence[content_id]["title"],
                    "source_title": source_metadata[content_id].get("source_title") or evidence[content_id]["source_title"],
                    "source_url": source_metadata[content_id].get("source_url") or getattr(by_id[content_id], "source_url", None),
                }
                for content_id in card_ids
            ],
        })
    return {
        **({"editorial_coverage": coverage} if coverage is not None else {}),
        "edition_count": len(editions), "candidate_count": len(candidates),
        "unavailable_content_count": len(set(ids) - by_id.keys()),
        "language": profile.language,
        "cards": cards,
    }
