"""Cockpit controls over the same durable jobs used by the Render cron."""

from typing import Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    HTTPException,
    Query,
)

from pydantic import BaseModel, ConfigDict

from core.automation import runner, store


router = APIRouter()


# ============================================================
# MODELS
# ============================================================

class LaunchRequest(BaseModel):

    model_config = ConfigDict(extra="forbid")

    kind: Literal[
        "web",
        "brightdata",
        "editorial",
        "digests",
        "monthly",
        "weekly_review",
    ]

    period: str | None = None


# ============================================================
# LIST JOBS
# ============================================================

@router.get("/jobs")
def jobs(limit: int = Query(30, ge=1, le=100)):

    return {
        "jobs": store.jobs()[:limit],
        "scheduler": store.read("heartbeat.json"),
    }


# ============================================================
# READ JOB
# ============================================================

@router.get("/jobs/{job_id}")
def read_job(job_id: UUID):

    try:

        return {
            "job": store.public(
                store.get(str(job_id))
            )
        }

    except LookupError as exc:

        raise HTTPException(
            404, str(exc)
        ) from exc


# ============================================================
# LAUNCH JOB
# ============================================================

@router.post("/jobs", status_code=202)
def launch_job(
    payload: LaunchRequest,
    background_tasks: BackgroundTasks,
):

    try:

        job = runner.launch(
            payload.kind,
            payload.period,
        )

    except ValueError as exc:

        raise HTTPException(
            422, str(exc)
        ) from exc

    background_tasks.add_task(
        runner.tick,
        scheduled=False,
        only_job=job["id"],
    )

    return {
        "job": job,
        "message": (
            "Traitement enregistré côté serveur ; "
            "suivi disponible dans le Cockpit."
        ),
    }


# ============================================================
# RESUME JOB
# ============================================================

@router.post("/jobs/{job_id}/resume", status_code=202)
def resume_job(
    job_id: UUID,
    background_tasks: BackgroundTasks,
):

    try:

        job = store.resume(str(job_id))

    except LookupError as exc:

        raise HTTPException(
            404, str(exc)
        ) from exc

    background_tasks.add_task(
        runner.tick,
        scheduled=False,
        only_job=job["id"],
    )

    return {
        "job": store.public(job),
        "message": (
            "Reprise demandée sur les étapes sauvegardées."
        ),
    }
