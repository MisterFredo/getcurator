import logging
from datetime import date as CalendarDate
from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from openai import APIError
from pydantic import BaseModel, ConfigDict, Field

from core.editorial import repository, service
from core.editorial import review_history
from core.editorial.weekly_review import ReviewUnavailable, build_weekly_review
from core.automation import store
from core.automation.adapters import (
    _review_snapshot,
    Waiting,
)

logger = logging.getLogger(__name__)


router = APIRouter()


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: CalendarDate
    request_id: UUID


class BulkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: UUID
    mode: Literal["selected_dates", "current_month"]
    dates: list[CalendarDate] = Field(default_factory=list, max_length=31)


class RecoverRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    response_id: str = Field(pattern=r"^resp_[a-zA-Z0-9_]+$", max_length=200)


class WeeklyReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    week_end: CalendarDate
    available_from: CalendarDate


def action(call, *args):
    try:
        return call(*args)
    except service.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except APIError as exc:
        logger.exception("Fournisseur Editorial indisponible")
        raise HTTPException(502, "Fournisseur indisponible. Réessayez l’actualisation.") from exc


def submit_background(job_id):
    try:
        service.refresh(job_id)
    except Exception:
        logger.exception("Traitement Editorial interrompu job=%s", job_id)


@router.post("/daily-jobs", status_code=202)
def start_daily_job(payload: StartRequest, background_tasks: BackgroundTasks):
    job = action(service.start, payload.date.isoformat(), str(payload.request_id))
    if job["status"] == "in_progress":
        background_tasks.add_task(submit_background, job["job_id"])
    return {"job": job}


@router.post("/daily-bulk-jobs", status_code=202)
def start_daily_bulk(payload: BulkRequest, background_tasks: BackgroundTasks):
    results = action(service.start_bulk, payload.mode, payload.dates, str(payload.request_id))
    for result in results:
        job = result.get("job")
        if job and job["status"] == "in_progress":
            background_tasks.add_task(submit_background, job["job_id"])
    return {"results": results}


@router.get("/daily-jobs/{job_id}")
def read_daily_job(job_id: UUID):
    return {"job": action(service.read_job, str(job_id))}


@router.post("/daily-jobs/{job_id}/refresh")
def refresh_daily_job(job_id: UUID):
    return {"job": action(service.refresh, str(job_id))}


@router.get("/daily-editions")
def list_daily_editions(date: CalendarDate | None = None, universe_id: str | None = None,
                        limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0)):
    day = date.isoformat() if date else None
    return {"editions": action(repository.list_editions, day, universe_id, limit, offset)}


@router.get("/daily-editions/{edition_id}")
def read_daily_edition(edition_id: UUID):
    return {"edition": action(service.edition_detail, str(edition_id))}


@router.post("/daily-editions/{edition_id}/recover")
def recover_daily_edition(edition_id: UUID, payload: RecoverRequest):
    return {"job": action(service.recover, str(edition_id), payload.response_id)}


@router.post("/weekly-reviews")
def create_weekly_review(payload: WeeklyReviewRequest):

    end = payload.week_end
    available_from = payload.available_from

    today = datetime.now(
        ZoneInfo("Europe/Paris")
    ).date()

    if end.weekday() != 6 or available_from.weekday() != 0:
        raise HTTPException(
            status_code=422,
            detail=(
                "Choisis un dimanche de clôture "
                "et un lundi de début de couverture."
            ),
        )

    if available_from > end:
        raise HTTPException(
            status_code=422,
            detail="Période de couverture invalide.",
        )

    if end >= today:
        raise HTTPException(
            status_code=422,
            detail="La semaine sélectionnée n’est pas terminée.",
        )

    from datetime import timedelta

    start = max(
        end - timedelta(days=27),
        available_from,
    )

    try:

        with review_history.review_execution(end) as lease:

            # 1. Contrôle de couverture et empreinte initiale

            fingerprint, coverage = _review_snapshot(
                start,
                end,
            )

            # 2. Chargement de la revue précédente

            previous = review_history.previous_review(
                end,
                available_from,
            )

            # 3. Génération

            result = build_weekly_review(
                end,
                available_from,
                previous,
            )

            # 4. Vérification du verrou

            lease.check()

            # 5. Vérification de la stabilité du corpus

            after, _ = _review_snapshot(
                start,
                end,
            )

            if after != fingerprint:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Le corpus Editorial a changé "
                        "pendant la génération. "
                        "Vérifie la couverture avant de relancer."
                    ),
                )

            # 6. Métadonnées documentaires

            result["editorial_fingerprint"] = fingerprint
            result["editorial_coverage"] = coverage

            # 7. Enregistrement d'une nouvelle version

            lease.check()

            saved = review_history.save_review(result)

            return review_history.public_review(saved)

    except store.Busy as exc:

        raise HTTPException(
            status_code=409,
            detail=(
                "Une Weekly Review est déjà en cours "
                "pour cette période ou le verrou a été perdu."
            ),
        ) from exc

    except Waiting as exc:

        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except ReviewUnavailable as exc:

        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc

    except APIError as exc:

        raise HTTPException(
            status_code=502,
            detail=str(exc),
        ) from exc


@router.get("/weekly-reviews")
def list_weekly_reviews(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"reviews": review_history.list_reviews(limit, offset)}


def _read_weekly_review(review_id: UUID):
    review = review_history.read_review(str(review_id))
    if not review:
        raise HTTPException(404, "Revue introuvable.")
    return review


@router.get("/weekly-reviews/compare")
def compare_weekly_reviews(previous_id: UUID, current_id: UUID):
    previous = _read_weekly_review(previous_id)
    current = _read_weekly_review(current_id)
    if previous["end"] >= current["end"]:
        raise HTTPException(422, "La clôture de la revue de référence doit être antérieure.")
    return review_history.compare_reviews(previous, current)


@router.get("/weekly-reviews/{review_id}")
def read_weekly_review(review_id: UUID):
    return review_history.public_review(_read_weekly_review(review_id))
