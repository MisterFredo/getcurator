"""Transactional merge of two Editorial dossiers (7.3A)."""

from contextlib import ExitStack

from google.api_core.exceptions import BadRequest

from core.automation.store import Lease
from core.editorial import dossier_contents, dossier_documents, dossier_search
from core.editorial import dossier_opportunities, dossiers, proposal_jobs, proposals
from core.editorial.repository import _rows


_ERRORS = {
    "MERGE_DOSSIER_MISSING": (LookupError, "Dossier introuvable."),
    "MERGE_DOSSIER_DUPLICATE": (ValueError, "Identifiant de dossier en doublon."),
    "MERGE_TARGET_UNAVAILABLE": (ValueError, "Le dossier principal doit être actif et non fusionné."),
    "MERGE_SOURCE_UNAVAILABLE": (ValueError, "Le dossier source a déjà été fusionné."),
    "MERGE_SEARCH_BUSY": (ValueError, "Une recherche ou une génération de propositions est en cours sur le dossier source."),
    "MERGE_CHILD_DUPLICATE": (ValueError, "Une recherche ou une proposition a un identifiant en doublon."),
    "MERGE_CORPUS_DUPLICATE": (ValueError, "Un corpus contient déjà des doublons internes."),
    "MERGE_PLAN_DUPLICATE": (ValueError, "Un dossier possède plusieurs plans de recherche."),
}

_SEARCH_TABLES = (
    (dossier_search.TABLE, "editorial-search/"),
    (dossier_documents.JOB, "editorial-document/"),
)


def _assert_unique(table, keys, marker, *, combined=False):
    grouping = keys if combined else f"ID_DOSSIER, {keys}"
    return f"""
        ASSERT NOT EXISTS (
          SELECT 1 FROM `{table}`
          WHERE ID_DOSSIER IN (@source, @target)
          GROUP BY {grouping} HAVING COUNT(*) > 1
        ) AS '{marker}';
    """


def _move_searches(table):
    return f"""
        ASSERT NOT EXISTS (
          SELECT 1 FROM `{table}` WHERE ID_DOSSIER=@source
            AND JSON_VALUE(STATE, '$.status') IN ('QUEUED', 'RUNNING')
        ) AS 'MERGE_SEARCH_BUSY';
        UPDATE `{table}`
        SET ID_DOSSIER=@target, STATE=JSON_SET(STATE, '$.dossier', @target)
        WHERE ID_DOSSIER=@source;
    """


def _merge_sql():
    dossier = dossiers.TABLE
    news = dossier_contents.TABLE
    docs = dossier_documents.TABLE
    plan = dossier_search.PLAN
    proposal = proposals.TABLE
    return f"""
        DECLARE already_merged BOOL DEFAULT FALSE;
        BEGIN TRANSACTION;

        ASSERT (
          SELECT COUNT(DISTINCT ID_DOSSIER) FROM `{dossier}`
          WHERE ID_DOSSIER IN (@source, @target)
        )=2 AS 'MERGE_DOSSIER_MISSING';
        ASSERT (
          SELECT COUNT(*) FROM `{dossier}`
          WHERE ID_DOSSIER IN (@source, @target)
        )=2 AS 'MERGE_DOSSIER_DUPLICATE';
        SET already_merged = EXISTS (
          SELECT 1 FROM `{dossier}`
          WHERE ID_DOSSIER=@source AND MERGED_INTO_DOSSIER_ID=@target
        );

        IF NOT already_merged THEN
          ASSERT EXISTS (
            SELECT 1 FROM `{dossier}` WHERE ID_DOSSIER=@target AND STATUS='ACTIVE'
              AND NULLIF(MERGED_INTO_DOSSIER_ID, '') IS NULL
          ) AS 'MERGE_TARGET_UNAVAILABLE';
          ASSERT EXISTS (
            SELECT 1 FROM `{dossier}` WHERE ID_DOSSIER=@source
              AND NULLIF(MERGED_INTO_DOSSIER_ID, '') IS NULL
          ) AS 'MERGE_SOURCE_UNAVAILABLE';

          {_assert_unique(news, "ID_CONTENT", "MERGE_CORPUS_DUPLICATE")}
          {_assert_unique(docs, "ID_DOCUMENT, TOPIC_ID", "MERGE_CORPUS_DUPLICATE")}
          {_assert_unique(plan, "ID_DOSSIER", "MERGE_PLAN_DUPLICATE", combined=True)}
          {_assert_unique(dossier_search.TABLE, "ID_JOB", "MERGE_CHILD_DUPLICATE", combined=True)}
          {_assert_unique(dossier_documents.JOB, "ID_JOB", "MERGE_CHILD_DUPLICATE", combined=True)}
          {_assert_unique(proposal, "ID_PROPOSAL", "MERGE_CHILD_DUPLICATE", combined=True)}

          {_assert_unique(proposal_jobs.TABLE, "ID_JOB", "MERGE_CHILD_DUPLICATE", combined=True)}
          {_move_searches(proposal_jobs.TABLE)}
          {_move_searches(dossier_search.TABLE)}
          {_move_searches(dossier_documents.JOB)}

          MERGE `{news}` T
          USING (SELECT * FROM `{news}` WHERE ID_DOSSIER=@source) S
          ON T.ID_DOSSIER=@target AND T.ID_CONTENT=S.ID_CONTENT
          WHEN NOT MATCHED THEN INSERT (
            ID_DOSSIER, ID_CONTENT, ID_REVIEW, ORIGIN, STATUS, CREATED_AT, UPDATED_AT
          ) VALUES (
            @target, S.ID_CONTENT, S.ID_REVIEW, S.ORIGIN, S.STATUS, S.CREATED_AT, S.UPDATED_AT
          );

          MERGE `{docs}` T
          USING (
            SELECT S.ID_DOCUMENT, S.TOPIC_ID, S.STATE, S.CREATED_AT, S.UPDATED_AT,
              IF(P.ID_DOSSIER IS NULL, NULL, JSON_SET(
                P.STATE, '$.units',
                ARRAY(
                  SELECT unit
                  FROM UNNEST(ARRAY_CONCAT(
                    IFNULL(JSON_QUERY_ARRAY(P.STATE, '$.units'), ARRAY<JSON>[]),
                    IFNULL(JSON_QUERY_ARRAY(S.STATE, '$.units'), ARRAY<JSON>[])
                  )) AS unit WITH OFFSET AS position
                  QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY JSON_VALUE(unit, '$.unit_id') ORDER BY position
                  )=1
                  ORDER BY position
                )
              )) AS merged_state
            FROM `{docs}` S
            LEFT JOIN `{docs}` P ON P.ID_DOSSIER=@target
              AND P.ID_DOCUMENT=S.ID_DOCUMENT AND P.TOPIC_ID=S.TOPIC_ID
            WHERE S.ID_DOSSIER=@source
          ) S
          ON T.ID_DOSSIER=@target AND T.ID_DOCUMENT=S.ID_DOCUMENT AND T.TOPIC_ID=S.TOPIC_ID
          WHEN MATCHED THEN UPDATE SET STATE=S.merged_state, UPDATED_AT=CURRENT_TIMESTAMP()
          WHEN NOT MATCHED THEN INSERT (
            ID_DOSSIER, ID_DOCUMENT, TOPIC_ID, STATE, CREATED_AT, UPDATED_AT
          ) VALUES (@target, S.ID_DOCUMENT, S.TOPIC_ID, S.STATE, S.CREATED_AT, S.UPDATED_AT);

          INSERT INTO `{plan}` (ID_DOSSIER, STATE, UPDATED_AT)
          SELECT @target, STATE, UPDATED_AT FROM `{plan}`
          WHERE ID_DOSSIER=@source
            AND NOT EXISTS (SELECT 1 FROM `{plan}` WHERE ID_DOSSIER=@target);

          UPDATE `{proposal}` SET ID_DOSSIER=@target WHERE ID_DOSSIER=@source;
          UPDATE `{dossier_opportunities.TABLE}`
          SET ID_DOSSIER=@target, UPDATED_AT=CURRENT_TIMESTAMP() WHERE ID_DOSSIER=@source;

          UPDATE `{dossier}`
          SET STATUS='ARCHIVED', ARCHIVED_AT=COALESCE(ARCHIVED_AT, CURRENT_TIMESTAMP()),
              MERGED_INTO_DOSSIER_ID=@target, MERGED_AT=CURRENT_TIMESTAMP(),
              UPDATED_AT=CURRENT_TIMESTAMP()
          WHERE ID_DOSSIER=@source;

          UPDATE `{dossier}` SET UPDATED_AT=CURRENT_TIMESTAMP()
          WHERE ID_DOSSIER=@target;
        END IF;

        COMMIT TRANSACTION;
        SELECT @target AS dossier_id, @source AS merged_dossier_id, already_merged;
    """


def _source_search_leases(source_id):
    keys = set()
    for table, prefix in _SEARCH_TABLES:
        rows = _rows(
            f"SELECT DISTINCT ID_JOB AS id FROM `{table}` WHERE ID_DOSSIER=@source",
            {"source": source_id},
        )
        keys.update(prefix + row["id"] for row in rows)
    return keys


def merge_dossiers(source_id: str, target_id: str) -> dict:
    """Absorb source_id into target_id. Repeating the same merge is safe."""
    if not source_id or not target_id or source_id == target_id:
        raise ValueError("Indique deux dossiers distincts.")

    # Searches may acquire their job lease before acquiring the dossier lease.
    search_keys = _source_search_leases(source_id)
    dossier_ids = sorted((source_id, target_id))
    lock_keys = [
        *sorted(search_keys),
        *("editorial-proposal-start/" + dossier_id for dossier_id in dossier_ids),
        *("editorial-proposal-worker/" + dossier_id for dossier_id in dossier_ids),
        *("editorial-dossier/" + dossier_id for dossier_id in dossier_ids),
        *("editorial-proposals/" + dossier_id for dossier_id in dossier_ids),
    ]
    with ExitStack() as stack:
        leases = [stack.enter_context(Lease(key)) for key in lock_keys]
        if _source_search_leases(source_id) - search_keys:
            raise ValueError("Une nouvelle recherche a été lancée. Réessaie la fusion.")
        for lease in leases:
            lease.check()
        try:
            rows = _rows(_merge_sql(), {"source": source_id, "target": target_id})
        except BadRequest as exc:
            for marker, (error_type, message) in _ERRORS.items():
                if marker in str(exc):
                    raise error_type(message) from exc
            raise

    if not rows:
        raise RuntimeError("Résultat de fusion non confirmé. Réessaie la même fusion.")
    return rows[0]
