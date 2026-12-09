from core.editorial.repository import PREFIX, _rows

TABLE = f"{PREFIX}_TOPIC_DECISION"
STATUSES = {"PENDING", "RETAINED", "DEFERRED", "DISMISSED"}


def decisions(topic_ids):
    if not topic_ids:
        return {}
    import json
    rows = _rows(f"""
        SELECT ID_TOPIC AS topic_id, STATUS AS status
        FROM `{TABLE}`
        WHERE ID_TOPIC IN UNNEST(JSON_VALUE_ARRAY(@ids))
        QUALIFY ROW_NUMBER() OVER (PARTITION BY ID_TOPIC ORDER BY UPDATED_AT DESC, CREATED_AT DESC) = 1
    """, {"ids": json.dumps(topic_ids)})
    return {row["topic_id"]: row["status"] for row in rows}


def set_decision(review, topic_id, status, reason=None):
    if status not in STATUSES:
        raise ValueError("Statut invalide.")
    dossier = next((d for d in review["dossiers"] if d["topic_id"] == topic_id), None)
    if dossier is None:
        raise LookupError("Dossier introuvable dans cette revue.")
    from core.automation.store import Lease
    with Lease("weekly-topic/" + topic_id) as lease:
        lease.check()
        _rows(f"""
            MERGE `{TABLE}` T
            USING (SELECT @topic AS topic, @review AS review_id, @title AS title,
                          @status AS status, NULLIF(@reason, '') AS reason) S
            ON T.ID_TOPIC = S.topic
            WHEN MATCHED THEN UPDATE SET ID_REVIEW=S.review_id, TITLE=S.title,
                STATUS=S.status, REASON=S.reason, UPDATED_AT=CURRENT_TIMESTAMP()
            WHEN NOT MATCHED THEN INSERT (ID_TOPIC, ID_REVIEW, TITLE, STATUS, REASON, CREATED_AT, UPDATED_AT)
                VALUES(S.topic,S.review_id,S.title,S.status,S.reason,CURRENT_TIMESTAMP(),CURRENT_TIMESTAMP())
        """, {"topic": topic_id, "review": review["id"], "title": dossier["title"],
                "status": status, "reason": reason or ""})
        if status == "RETAINED":
            from core.editorial.dossiers import retain
            retain(review, dossier)
    return status
