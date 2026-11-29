import uuid

from core.user.user_service import (
    GETCURATOR_ORGANIZATION_ID,
    TABLE_USER,
    TABLE_USER_ORGANIZATION,
)
from utils.bigquery_utils import query_bq


def list_organizations():
    return query_bq(
        f"""
        SELECT
            org.ID_ORGANIZATION,
            org.NAME,
            org.CREATED_AT,
            COUNT(u.ID_ORGANIZATION) AS USER_COUNT
        FROM `{TABLE_USER_ORGANIZATION}` AS org
        LEFT JOIN `{TABLE_USER}` AS u
          ON u.ID_ORGANIZATION = org.ID_ORGANIZATION
        GROUP BY org.ID_ORGANIZATION, org.NAME, org.CREATED_AT
        ORDER BY LOWER(org.NAME), org.ID_ORGANIZATION
        """,
        {},
    )


def create_organization(name: str) -> str:
    organization_id = str(uuid.uuid4())
    query_bq(
        f"""
        INSERT INTO `{TABLE_USER_ORGANIZATION}`
            (ID_ORGANIZATION, NAME, CREATED_AT)
        VALUES (@organization_id, @name, CURRENT_TIMESTAMP())
        """,
        {"organization_id": organization_id, "name": name},
    )
    return organization_id


def rename_organization(organization_id: str, name: str) -> None:
    params = {"organization_id": organization_id, "name": name}
    existing = query_bq(
        f"""
        SELECT ID_ORGANIZATION
        FROM `{TABLE_USER_ORGANIZATION}`
        WHERE ID_ORGANIZATION = @organization_id
        LIMIT 1
        """,
        {"organization_id": organization_id},
    )
    if not existing:
        raise ValueError("Organization not found")

    query_bq(
        f"""
        UPDATE `{TABLE_USER_ORGANIZATION}`
        SET NAME = @name
        WHERE ID_ORGANIZATION = @organization_id
        """,
        params,
    )


def delete_organization(organization_id: str) -> None:
    if organization_id == GETCURATOR_ORGANIZATION_ID:
        raise ValueError("The default GetCurator organization cannot be deleted.")

    params = {"organization_id": organization_id}
    query_bq(
        f"""
        DELETE FROM `{TABLE_USER_ORGANIZATION}`
        WHERE ID_ORGANIZATION = @organization_id
          AND NOT EXISTS (
              SELECT 1
              FROM `{TABLE_USER}`
              WHERE ID_ORGANIZATION = @organization_id
          )
        """,
        params,
    )

    remaining = query_bq(
        f"""
        SELECT COUNT(u.ID_ORGANIZATION) AS USER_COUNT
        FROM `{TABLE_USER_ORGANIZATION}` AS org
        LEFT JOIN `{TABLE_USER}` AS u
          ON u.ID_ORGANIZATION = org.ID_ORGANIZATION
        WHERE org.ID_ORGANIZATION = @organization_id
        GROUP BY org.ID_ORGANIZATION
        """,
        params,
    )
    if remaining:
        user_count = remaining[0]["USER_COUNT"]
        if user_count:
            raise ValueError(
                f"Reassign the {user_count} linked account(s) before deleting this organization."
            )
        raise ValueError("The organization changed during deletion. Refresh and try again.")
