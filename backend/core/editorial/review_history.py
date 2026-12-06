import json
import re
import unicodedata

from contextlib import contextmanager
from datetime import date
from uuid import uuid4, uuid5, NAMESPACE_URL

from core.editorial.repository import PREFIX, _rows


TABLE = f"{PREFIX}_WEEKLY_REVIEW"


# ============================================================
# EXECUTION LOCK
# ============================================================

@contextmanager
def review_execution(end):
    """
    Shared execution lock between manual and scheduled
    Weekly Review generations for the same closing date.
    """
    from core.automation.store import Lease

    with Lease("weekly-review/" + end.isoformat()) as lease:
        yield lease
        lease.check()


# ============================================================
# SAVE REVIEW
# ============================================================

def save_review(result, *, review_id=None):

    review_id = str(review_id or uuid4())
    result = dict(result)
    result["dossiers"] = [dict(d) for d in result["dossiers"]]
    for dossier in result["dossiers"]:
        dossier.pop("topic_id", None)
    prior = read_review(result["previous_review_id"]) if result.get("previous_review_id") else None
    same = existing_review(date.fromisoformat(result["start"]), date.fromisoformat(result["end"]))
    _assign_topic_ids(result, review_id, prior, same)

    _rows(f"""
        MERGE `{TABLE}` AS target

        USING (
            SELECT
                @id AS REVIEW_ID,
                DATE(@start) AS WEEK_START,
                DATE(@end) AS WEEK_END,
                PARSE_JSON(@result) AS RESULT_JSON
        ) AS source

        ON target.REVIEW_ID = source.REVIEW_ID

        WHEN NOT MATCHED THEN
            INSERT (
                REVIEW_ID,
                WEEK_START,
                WEEK_END,
                CREATED_AT,
                RESULT_JSON
            )
            VALUES (
                source.REVIEW_ID,
                source.WEEK_START,
                source.WEEK_END,
                CURRENT_TIMESTAMP(),
                source.RESULT_JSON
            )
    """, {
        "id": review_id,
        "start": result["start"],
        "end": result["end"],
        "result": json.dumps(result, ensure_ascii=False),
    })

    saved = read_review(review_id)

    if saved is None:
        raise RuntimeError(
            "La Weekly Review n'a pas pu être relue "
            "après son enregistrement."
        )

    if (
        saved["start"] != result["start"]
        or saved["end"] != result["end"]
    ):
        raise RuntimeError(
            "Identifiant de Weekly Review déjà utilisé "
            "pour une autre période."
        )

    from core.editorial.dossiers import sync_review
    sync_review(saved)
    return saved


# ============================================================
# EXISTING REVIEW
# ============================================================

def existing_review(start, end):
    """
    Return the latest saved review covering exactly
    the requested documentary window.

    A manually generated review can be reused by
    the scheduled automation.
    """

    rows = _rows(f"""
        SELECT REVIEW_ID AS id

        FROM `{TABLE}`

        WHERE WEEK_START = DATE(@start)
          AND WEEK_END = DATE(@end)
          AND RESULT_JSON IS NOT NULL

        ORDER BY CREATED_AT DESC, REVIEW_ID DESC

        LIMIT 1
    """, {
        "start": start.isoformat(),
        "end": end.isoformat(),
    })

    return read_review(rows[0]["id"]) if rows else None


# ============================================================
# LIST REVIEWS
# ============================================================

def list_reviews(limit, offset):

    return _rows(f"""
        SELECT
            REVIEW_ID AS id,
            CAST(WEEK_START AS STRING) AS start,
            CAST(WEEK_END AS STRING) AS `end`,
            CAST(CREATED_AT AS STRING) AS created_at,
            ARRAY_LENGTH(
                JSON_QUERY_ARRAY(RESULT_JSON, '$.dossiers')
            ) AS dossier_count

        FROM `{TABLE}`

        ORDER BY
            WEEK_END DESC,
            CREATED_AT DESC,
            REVIEW_ID DESC

        LIMIT @limit OFFSET @offset
    """, {
        "limit": limit,
        "offset": offset,
    })


# ============================================================
# READ REVIEW
# ============================================================

def read_review(review_id):

    rows = _rows(f"""
        SELECT
            CAST(CREATED_AT AS STRING) AS created_at,
            TO_JSON_STRING(RESULT_JSON) AS result

        FROM `{TABLE}`

        WHERE REVIEW_ID = @id

        LIMIT 1
    """, {
        "id": str(review_id),
    })

    if not rows:
        return None

    review = {
        "id": str(review_id),
        "created_at": rows[0]["created_at"],
        **json.loads(rows[0]["result"]),
    }
    if any(not d.get("topic_id") for d in review["dossiers"]):
        prior_id = review.get("previous_review_id")
        prior = read_review(prior_id) if prior_id and prior_id != str(review_id) else None
        _assign_topic_ids(review, str(review_id), prior)
    return review


# ============================================================
# PREVIOUS REVIEW
# ============================================================

def previous_review(end, available_from):

    rows = _rows(f"""
        SELECT REVIEW_ID AS id

        FROM `{TABLE}`

        WHERE WEEK_END < DATE(@end)
          AND WEEK_END >= DATE(@available_from)
          AND WEEK_START >= DATE(@available_from)

        ORDER BY
            WEEK_END DESC,
            CREATED_AT DESC,
            REVIEW_ID DESC

        LIMIT 1
    """, {
        "end": end.isoformat(),
        "available_from": available_from.isoformat(),
    })

    return read_review(rows[0]["id"]) if rows else None


# ============================================================
# PUBLIC REVIEW
# ============================================================

def public_review(review):

    from core.editorial.topic_decisions import decisions
    statuses = decisions([d["topic_id"] for d in review["dossiers"]])
    return {
        **{key: value for key, value in review.items() if key != "corpus_ids"},
        "dossiers": [{**d, "decision_status": statuses.get(d["topic_id"], "PENDING")} for d in review["dossiers"]],
    }


# ============================================================
# MATCHING HELPERS
# ============================================================

def _title_terms(title):

    ascii_title = (
        unicodedata.normalize("NFKD", title.casefold())
        .encode("ascii", "ignore")
        .decode()
    )

    return set(
        re.findall(r"[a-z0-9]{3,}", ascii_title)
    )


def _contents(dossier):

    return {
        item["id"]: item
        for item in dossier["contents"]
    }


def _match(old, current, current_contents):

    old_ids = _contents(old).keys()
    old_terms = _title_terms(old["title"])

    ranks = []

    for index, dossier in enumerate(current):

        new_ids = current_contents[index].keys()

        overlap = len(old_ids & new_ids)

        terms = _title_terms(dossier["title"])

        title_score = (
            len(old_terms & terms)
            / max(1, len(old_terms | terms))
        )

        coverage = overlap / max(1, len(old_ids))

        if overlap and (
            coverage >= 0.5
            or (
                overlap >= 2
                and title_score >= 0.35
            )
        ):

            ranks.append((
                (2, coverage, overlap, title_score),
                index,
                "contents",
            ))

        elif (
            title_score >= 0.8
            and len(old_terms & terms) >= 3
        ):

            ranks.append((
                (1, title_score, 0, 0),
                index,
                "title",
            ))

    ranks.sort(reverse=True)

    if not ranks:
        return None, "unmatched"

    if (
        len(ranks) > 1
        and ranks[0][0][:3] == ranks[1][0][:3]
    ):
        return None, "ambiguous"

    return ranks[0][1], ranks[0][2]


# ============================================================
# COMPARE REVIEWS
# ============================================================

def compare_reviews(previous, current):

    current_corpus = set(current["corpus_ids"])
    previous_corpus = set(previous["corpus_ids"])

    successors = current["dossiers"]

    current_contents = [
        _contents(dossier)
        for dossier in successors
    ]

    predecessors = {}
    unmatched = []

    for old_index, old in enumerate(previous["dossiers"]):

        linked = [
            index
            for index, dossier in enumerate(successors)

            if current.get("previous_review_id")
            == previous.get("id")

            and old_index + 1
            in dossier.get("previous_refs", [])
        ]

        if len(linked) == 1:

            index, method = linked[0], "history"

        else:

            index, method = _match(
                old,
                successors,
                current_contents,
            )

        if index is None:

            old_ids = _contents(old).keys()

            unmatched.append({
                "title": old["title"],
                "status": old["status"],
                "match": method,

                "still_in_corpus": len(
                    old_ids & current_corpus
                ),

                "outside_current_corpus": len(
                    old_ids - current_corpus
                ),
            })

        else:

            predecessors.setdefault(
                index, []
            ).append((old, method))

    changes = []

    for index, dossier in enumerate(successors):

        prior = predecessors.get(index, [])

        old_ids = {
            content_id

            for old, _ in prior
            for content_id in _contents(old)
        }

        contents = current_contents[index]

        added = [
            {
                **item,

                "new_to_window":
                    content_id not in previous_corpus,
            }

            for content_id, item in contents.items()

            if content_id not in old_ids
        ]

        removed = old_ids - contents.keys()

        if not prior:

            kind = "new"

        elif len(prior) > 1:

            kind = "merged"

        elif (
            added
            or removed
            or dossier["status"] != prior[0][0]["status"]
        ):

            kind = "updated"

        else:

            kind = "stable"

        changes.append({
            "title": dossier["title"],
            "kind": kind,
            "status": dossier["status"],

            "previous": [
                {
                    "title": old["title"],
                    "status": old["status"],
                    "match": method,
                }

                for old, method in prior
            ],

            "added": added,

            "removed_from_dossier": len(removed),

            "development": dossier["development"],
        })

    return {
        "changes": changes,
        "unmatched": unmatched,
    }

def _assign_topic_ids(review, review_id, prior=None, same=None):
    """One identity per dossier; ambiguous merges/splits require fresh review."""
    dossiers = review["dossiers"]
    candidates = [set() for _ in dossiers]
    if prior:
        for i, d in enumerate(dossiers):
            refs = d.get("previous_refs", [])
            for ref in refs:
                if 1 <= ref <= len(prior["dossiers"]):
                    candidates[i].add(prior["dossiers"][ref-1]["topic_id"])
    if same:
        current_contents = [_contents(d) for d in dossiers]
        for old in same["dossiers"]:
            index, method = _match(old, dossiers, current_contents)
            if index is not None and method == "contents":
                candidates[index].add(old["topic_id"])
    counts = {}
    for ids in candidates:
        for topic_id in ids:
            counts[topic_id] = counts.get(topic_id, 0) + 1
    used = set()
    for i, d in enumerate(dossiers):
        ids = candidates[i]
        inherited = next(iter(ids)) if len(ids) == 1 else None
        topic_id = d.get("topic_id") or (inherited if inherited and counts[inherited] == 1 else None)
        if not topic_id or topic_id in used:
            topic_id = str(uuid5(NAMESPACE_URL, f"getcurator:weekly-topic:{review_id}:{i}"))
        d["topic_id"] = topic_id
        used.add(topic_id)
