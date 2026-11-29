import uuid

from core.user.user_service import TABLE_USER_ORGANIZATION
from utils.bigquery_utils import query_bq


def list_organizations():
    return query_bq(
        f"""
        SELECT ID_ORGANIZATION, NAME, CREATED_AT
        FROM `{TABLE_USER_ORGANIZATION}`
        ORDER BY LOWER(NAME), ID_ORGANIZATION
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
