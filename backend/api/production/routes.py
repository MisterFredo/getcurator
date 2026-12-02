from typing import Literal
import logging
import json
from core.production import workflow_repository, workflow_service

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
)

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    File,
    UploadFile,
)

from openai import (
    APIConnectionError,
    APIStatusError,
)

from starlette.concurrency import (
    run_in_threadpool,
)


from core.production.pdf_test_service import (
    MAX_TOTAL_BYTES,
    get_pdf_test,
    start_report_draft,
    start_pdf_test,
)

from core.production.document_service import (
    get_document_job,
    start_document,
)

from core.production.corpus_service import (
    prepare_production_corpus,
)

from core.production.models import (
    ProductionPrepareRequest,
    ProductionPreparedCorpus,
)

from core.production.repository import (
    get_production,
    list_productions,
    save_prepared_production,
)

from core.user.user_service import (
    get_user_by_id,
)

from core.production.plan_service import (
    generate_production_plan,
)

from core.production.plan_repository import (
    get_production_plan,
    list_production_plans,
    save_production_plan,
)

from utils.auth import (
    get_user_id_from_request,
)


logger = logging.getLogger(__name__)

# ============================================================
# ADMIN ACCESS
# ============================================================

def _require_production_admin(
    request: Request,
) -> None:
    user_id = get_user_id_from_request(
        request
    )

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
        )

    user = get_user_by_id(
        user_id
    )

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
        )

    role = str(
        user.get("ROLE") or ""
    ).strip().lower()

    if role != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )


router = APIRouter()

# Dedicated Monthly User entry points. They must precede /{production_id}.
from uuid import UUID
from fastapi import BackgroundTasks
from core.production.monthly_models import MonthlyStartRequest, MonthlyRefreshRequest
from core.production import monthly_service, monthly_repository


def _monthly_action(action):
    try:
        return action()
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/monthly-users/recipients")
def monthly_user_recipients():
    from core.digest.subject_production_service import list_subject_recipients
    recipients = {}
    for audience, profile_type in (("user", "USER"), ("expert", "EXPERT")):
        for recipient in list_subject_recipients(audience):
            recipients[recipient["id"]] = {**recipient, "profile_type": profile_type}
    return {"recipients": sorted(recipients.values(),
        key=lambda recipient: (recipient["name"].casefold(), str(recipient["id"])))}


@router.get("/monthly-users/coverage")
def monthly_user_coverage(user_id: UUID, month: str = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")):
    return _monthly_action(lambda: monthly_service.coverage(str(user_id), month))


@router.get("/monthly-users")
def browse_monthly_users(user_id: str = "", month: str = "", status: str = "",
                         limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"monthlies": monthly_repository.list_monthlies(user_id, month, status, limit, offset)}


@router.post("/monthly-users", status_code=202)
def start_monthly_user(payload: MonthlyStartRequest, background_tasks: BackgroundTasks):
    production = _monthly_action(lambda: monthly_service.prepare(payload))
    background_tasks.add_task(monthly_service.run_background, production["production_id"])
    return {"monthly": _monthly_action(lambda: monthly_service.detail(production["production_id"]))}


@router.get("/monthly-users/{production_id}")
def read_monthly_user(production_id: UUID):
    return {"monthly": _monthly_action(lambda: monthly_service.detail(str(production_id)))}


@router.post("/monthly-users/{production_id}/refresh")
def refresh_monthly_user(production_id: UUID, payload: MonthlyRefreshRequest,
                         background_tasks: BackgroundTasks):
    detail = _monthly_action(lambda: monthly_service.detail(str(production_id)))
    background_tasks.add_task(monthly_service.run_background, str(production_id), payload.response_id)
    return {"monthly": detail}


@router.get("/digest-sources")
def browse_digest_sources(
    query: str = Query(default="", max_length=200),
    start: str | None = None,
    end: str | None = None,
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    from datetime import date
    from core.production.digest_source import list_digest_sources
    try:
        return {"digests": list_digest_sources(
            query, date.fromisoformat(start) if start else None,
            date.fromisoformat(end) if end else None, limit, offset,
        )}
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

# ============================================================
# WRITE REPORT FROM REVIEWED PLAN
# ============================================================

class ProductionReportDraftRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid"
    )

    reviewed_plan: str = Field(
        min_length=1,
        max_length=150_000,
    )


# ============================================================
# DURABLE PRODUCTION WORKFLOW (full saved JSON)
# ============================================================

class WorkflowRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=36, max_length=36)


class WorkflowPlanApproval(WorkflowRunRequest):
    reviewed_plan: str = Field(min_length=1, max_length=150_000)
    parent_artifact_id: str | None = None


class WorkflowDocumentRequest(WorkflowRunRequest):
    plan_artifact_id: str


class WorkflowDocumentImport(WorkflowRunRequest):
    document: dict
    plan_artifact_id: str | None = None


class WorkflowRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    response_id: str | None = Field(default=None, max_length=200)


def _workflow_action(action):
    try:
        return action()
    except workflow_service.WorkflowConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except APIStatusError as exc:
        logger.exception("Production workflow API error")
        raise HTTPException(status_code=502, detail=(
            "La réponse est indisponible chez le fournisseur. Le suivi reste en base ; "
            "actualisez cette version sans régénérer."
        )) from exc
    except Exception as exc:
        logger.exception("Production workflow persistence or retrieval failed")
        raise HTTPException(status_code=500, detail=(
            "L'opération n'a pas pu être confirmée. Rouvrez la production et consultez "
            "son historique avant toute nouvelle génération."
        )) from exc


# Explicit admin corrections after automatic Monthly review has stopped.
from core.production.monthly_editorial_models import MonthlyEditorialEditRequest
from core.production.monthly_editorial_service import editorial_context, save_editorial_edit


from core.production.monthly_correction_models import MonthlyCorrectionProposalRequest
from core.production import monthly_correction_service


@router.post("/monthly-users/{production_id}/correction-proposals", status_code=202,
             dependencies=[Depends(_require_production_admin)])
def create_monthly_correction_proposal(production_id: UUID, payload: MonthlyCorrectionProposalRequest,
                                       request: Request, background_tasks: BackgroundTasks):
    proposal = _workflow_action(lambda: monthly_correction_service.start_editorial(
        str(production_id), payload, get_user_id_from_request(request)))
    background_tasks.add_task(monthly_service.run_background, str(production_id))
    return {"proposal": proposal}


@router.get("/monthly-users/{production_id}/correction-proposals/{proposal_id}",
            dependencies=[Depends(_require_production_admin)])
def read_monthly_correction_proposal(production_id: UUID, proposal_id: UUID):
    from core.production import monthly_queue
    result = _workflow_action(lambda: monthly_correction_service.summary(str(production_id), str(proposal_id)))
    result["queue"] = monthly_queue.position(str(production_id))
    return {"proposal": result}


@router.get("/monthly-users/{production_id}/editorial-context",
            dependencies=[Depends(_require_production_admin)])
def read_monthly_editorial_context(production_id: UUID):
    return _workflow_action(lambda: {"context": editorial_context(str(production_id))})


@router.post("/monthly-users/{production_id}/editorial-edits", status_code=201,
             dependencies=[Depends(_require_production_admin)])
def create_monthly_editorial_edit(production_id: UUID, payload: MonthlyEditorialEditRequest,
                                  request: Request, background_tasks: BackgroundTasks):
    artifact = _workflow_action(lambda: save_editorial_edit(
        str(production_id), payload, get_user_id_from_request(request)))
    # Only a successful durable save schedules the independent review.
    background_tasks.add_task(monthly_service.run_background, str(production_id))
    return {"status": "ok", "artifact_id": artifact["artifact_id"]}


@router.get("/{production_id}/workflow")
def read_production_workflow(production_id: str, limit: int = Query(30, ge=1, le=100),
                             offset: int = Query(0, ge=0)):
    def read():
        if get_production(production_id) is None:
            raise LookupError("Production introuvable.")
        return {"status": "ok", "artifacts": workflow_repository.list_artifacts(production_id, limit, offset)}
    return _workflow_action(read)


@router.get("/{production_id}/workflow/artifacts/{artifact_id}")
def read_workflow_artifact(production_id: str, artifact_id: str):
    def read():
        item = workflow_repository.get_artifact(production_id, artifact_id)
        if item is None:
            raise LookupError("Version introuvable.")
        return {"status": "ok", "artifact": item}
    return _workflow_action(read)


@router.post("/{production_id}/workflow/plan-jobs", status_code=202)
def create_workflow_plan(production_id: str, payload: WorkflowRunRequest):
    return _workflow_action(lambda: {"status": "ok", "artifact": workflow_service.start_plan(
        production_id, payload.request_id)})


@router.post("/{production_id}/workflow/approved-plans", status_code=201)
def approve_workflow_plan(production_id: str, payload: WorkflowPlanApproval):
    return _workflow_action(lambda: {"status": "ok", "artifact": workflow_service.approve_plan(
        production_id, payload.request_id, payload.reviewed_plan, payload.parent_artifact_id)})


@router.post("/{production_id}/workflow/document-jobs", status_code=202)
def create_workflow_document(production_id: str, payload: WorkflowDocumentRequest):
    return _workflow_action(lambda: {"status": "ok", "artifact": workflow_service.start_managed_document(
        production_id, payload.request_id, payload.plan_artifact_id)})


@router.post("/{production_id}/workflow/import-document", status_code=201)
def import_workflow_document(production_id: str, payload: WorkflowDocumentImport):
    return _workflow_action(lambda: {"status": "ok", "artifact": workflow_service.import_document(
        production_id, payload.request_id, payload.document, payload.plan_artifact_id)})


@router.post("/{production_id}/workflow/artifacts/{artifact_id}/refresh")
def refresh_workflow_artifact(production_id: str, artifact_id: str, payload: WorkflowRefreshRequest):
    return _workflow_action(lambda: {"status": "ok", "artifact": workflow_service.refresh_artifact(
        production_id, artifact_id, payload.response_id)})


# ============================================================
# GENERATE A STRUCTURED DOCUMENT FROM THE REVIEWED PLAN
# ============================================================

@router.post(
    "/{production_id}/documents/jobs",
    status_code=202,
)
def create_document_job(
    production_id: str,
    payload: ProductionReportDraftRequest,
):
    try:
        job = start_document(
            production_id=production_id,
            reviewed_plan=payload.reviewed_plan,
        )

    except LookupError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except APIStatusError as exc:
        logger.exception(
            "Document API rejection: %s",
            production_id,
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "OpenAI a refusé la demande "
                f"(HTTP {exc.status_code}). "
                "Consulter les logs."
            ),
        ) from exc

    except APIConnectionError as exc:
        logger.exception(
            "Document connection interrupted: %s",
            production_id,
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Connexion à OpenAI interrompue. "
                "L'acceptation de la demande "
                "n'est pas confirmée. Consulter "
                "les logs avant de relancer."
            ),
        ) from exc

    except Exception as exc:
        logger.exception(
            "Document creation failed: %s",
            production_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de démarrer "
                "la génération du document. "
                "Consulter les logs avant "
                "de relancer."
            ),
        ) from exc

    return {
        "status": "ok",
        "job": job,
    }


# ============================================================
# FOLLOW A STRUCTURED DOCUMENT GENERATION
# ============================================================

@router.get(
    "/documents/jobs/{response_id}",
)
def read_document_job(
    response_id: str,
):
    try:
        job = get_document_job(
            response_id=response_id,
        )

    except LookupError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except APIStatusError as exc:
        logger.exception(
            "Document retrieval rejected: %s",
            response_id,
        )

        raise HTTPException(
            status_code=(
                404 if exc.status_code == 404
                else 502
            ),
            detail=(
                "Génération introuvable "
                "ou indisponible chez OpenAI."
            ),
        ) from exc

    except APIConnectionError as exc:
        logger.exception(
            "Document retrieval connection failure: %s",
            response_id,
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Impossible de récupérer "
                "la génération. Le traitement "
                "peut toujours être en cours."
            ),
        ) from exc

    except Exception as exc:
        logger.exception(
            "Document retrieval failed: %s",
            response_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de récupérer "
                "le document. Consulter "
                "les logs backend."
            ),
        ) from exc

    return {
        "status": "ok",
        "job": job,
    }


# ============================================================
# WRITE REPORT FROM REVIEWED PLAN (MARKDOWN COMPATIBILITY)
# ============================================================

@router.post(
    "/{production_id}/report-draft/jobs",
    status_code=202,
)
def create_report_draft_job(
    production_id: str,
    payload: ProductionReportDraftRequest,
):
    try:
        production = get_production(
            production_id=production_id,
        )

        if production is None:
            raise HTTPException(
                status_code=404,
                detail="Production introuvable.",
            )

        corpus = (
            ProductionPreparedCorpus.model_validate(
                production["corpus"]
            )
        )

        job = start_report_draft(
            production_id=production_id,
            brief=corpus.request.model_dump(
                mode="json"
            ),
            reports=[
                snapshot.payload
                for snapshot in corpus.reports
            ],
            reviewed_plan=payload.reviewed_plan,
            corpus_sha256=corpus.corpus_sha256,
        )

        return {
            "status": "ok",
            "job": job,
        }

    except HTTPException:
        raise

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except APIStatusError as exc:
        logger.exception(
            "Report draft API rejection: %s",
            production_id,
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "OpenAI a refusé la rédaction "
                f"(HTTP {exc.status_code}). "
                "Consulter les logs."
            ),
        ) from exc

    except APIConnectionError as exc:
        logger.exception(
            "Report draft connection failure: %s",
            production_id,
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Connexion à OpenAI interrompue. "
                "L'acceptation de la rédaction "
                "n'est pas confirmée. "
                "Ne pas relancer automatiquement."
            ),
        ) from exc

    except Exception as exc:
        logger.exception(
            "Report draft creation failed: %s",
            production_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de démarrer "
                "la rédaction du rapport. "
                "Consulter les logs avant "
                "de relancer."
            ),
        ) from exc

# ============================================================
# TEST FROM SAVED PRODUCTION + PDF PROTOTYPE
# ============================================================

@router.post(
    "/{production_id}/pdf-test/jobs",
    status_code=202,
)
async def create_saved_production_test(
    production_id: str,
    prototype: UploadFile = File(...),
):
    try:
        production = await run_in_threadpool(
            get_production,
            production_id=production_id,
        )

        if production is None:
            raise HTTPException(
                status_code=404,
                detail="Production introuvable.",
            )

        corpus = (
            ProductionPreparedCorpus.model_validate(
                production["corpus"]
            )
        )

        if len(corpus.reports) != 3:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Cet essai comparatif nécessite "
                    "une production contenant "
                    "exactement trois rapports."
                ),
            )

        # Preserve the complete saved report payloads.
        # No new content retrieval or evidence selection.
        report_export = json.dumps(
            [
                {
                    "report_id": snapshot.report_id,
                    "report_json": snapshot.payload,
                }
                for snapshot in corpus.reports
            ],
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")

        remaining = (
            MAX_TOTAL_BYTES
            - len(report_export)
        )

        if remaining <= 0:
            raise HTTPException(
                status_code=413,
                detail=(
                    "Les rapports dépassent "
                    "la taille autorisée pour l'essai."
                ),
            )

        prototype_data = await prototype.read(
            remaining + 1
        )

        if len(prototype_data) > remaining:
            raise HTTPException(
                status_code=413,
                detail=(
                    "Les rapports et le prototype "
                    "doivent totaliser au maximum "
                    "20 Mo."
                ),
            )

        if b"%PDF-" not in prototype_data[:1024]:
            raise HTTPException(
                status_code=422,
                detail="Le prototype doit être un PDF.",
            )

        logger.warning(
            "Production direct JSON test: "
            "production_id=%s corpus_sha256=%s "
            "reports=%s",
            production_id,
            corpus.corpus_sha256,
            [
                {
                    "report_id": snapshot.report_id,
                    "version": snapshot.version_number,
                }
                for snapshot in corpus.reports
            ],
        )

        job = await run_in_threadpool(
            start_pdf_test,
            [
                (
                    "rapports-sauvegardes.json",
                    report_export,
                ),
                (
                    prototype.filename
                    or "prototype.pdf",
                    prototype_data,
                ),
            ],
        )

        return {
            "status": "ok",
            "job": job,
        }

    except HTTPException:
        raise

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except APIStatusError as exc:
        logger.exception(
            "Saved production test API rejection"
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "OpenAI a refusé la demande "
                f"(HTTP {exc.status_code}). "
                "Consulter les logs backend."
            ),
        ) from exc

    except APIConnectionError as exc:
        logger.exception(
            "Saved production test connection failure"
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Connexion à OpenAI interrompue. "
                "L'acceptation de la génération "
                "n'est pas confirmée. "
                "Vérifier les logs avant de relancer."
            ),
        ) from exc

    except Exception as exc:
        logger.exception(
            "Saved production test failed: %s",
            production_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de démarrer l'essai. "
                "Consulter les logs avant de relancer."
            ),
        ) from exc

    finally:
        await prototype.close()


# ============================================================
# PDF COMPARISON TEST
# ============================================================

@router.post(
    "/pdf-test/jobs",
    status_code=202,
)
async def create_pdf_test_job(
    sources: list[UploadFile] = File(...),
    prototype: UploadFile = File(...),
):
    uploads = [
        *sources,
        prototype,
    ]

    try:
        if len(sources) not in {1, 3}:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Sélectionne trois PDF "
                    "ou un seul export JSON "
                    "contenant trois rapports."
                ),
            )

        documents = []
        remaining = MAX_TOTAL_BYTES

        for upload in uploads:
            data = await upload.read(
                remaining + 1
            )

            if len(data) > remaining:
                raise HTTPException(
                    status_code=413,
                    detail=(
                        "Les quatre PDF doivent "
                        "totaliser au maximum 20 Mo."
                    ),
                )

            remaining -= len(data)

            documents.append((
                upload.filename or "document.pdf",
                data,
            ))

        job = await run_in_threadpool(
            start_pdf_test,
            documents,
        )

        return {
            "status": "ok",
            "job": job,
        }

    except HTTPException:
        raise

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except APIStatusError as exc:
        logger.exception(
            "PDF test API rejection"
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "OpenAI a refusé la demande "
                f"(HTTP {exc.status_code}). "
                "Vérifier le modèle, les droits "
                "du projet et les logs backend."
            ),
        ) from exc

    except APIConnectionError as exc:
        logger.exception(
            "PDF test connection failure"
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "La connexion à OpenAI a échoué. "
                "L'acceptation de la demande "
                "n'est pas confirmée. Ne pas "
                "relancer automatiquement."
            ),
        ) from exc

    except Exception as exc:
        logger.exception(
            "PDF test creation failed"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de démarrer "
                "l'essai PDF. Consulter "
                "les logs avant de relancer."
            ),
        ) from exc

    finally:
        for upload in uploads:
            await upload.close()


@router.get(
    "/pdf-test/jobs/{response_id}",
)
def read_pdf_test_job(
    response_id: str,
):
    try:
        job = get_pdf_test(
            response_id=response_id,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except APIStatusError as exc:
        logger.exception(
            "PDF test retrieval rejected: %s",
            response_id,
        )

        raise HTTPException(
            status_code=(
                404
                if exc.status_code == 404
                else 502
            ),
            detail=(
                "Génération introuvable "
                "ou indisponible chez OpenAI."
            ),
        ) from exc

    except Exception as exc:
        logger.exception(
            "PDF test retrieval failed: %s",
            response_id,
        )

        raise HTTPException(
            status_code=502,
            detail=(
                "Impossible de récupérer "
                "la génération. Son traitement "
                "peut toujours être en cours."
            ),
        ) from exc

    return {
        "status": "ok",
        "job": job,
    }


# ============================================================
# CREATE PRODUCTION AND FREEZE ITS CORPUS
# ============================================================

@router.post(
    "/",
    status_code=201,
)
def create_production(
    payload: ProductionPrepareRequest,
):
    try:
        corpus = (
            prepare_production_corpus(
                request=payload,
            )
        )

        production = (
            save_prepared_production(
                corpus=corpus,
            )
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception(
            "Production corpus preparation failed"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de préparer "
                "la production."
            ),
        ) from exc

    return {
        "status": "ok",
        "production": production,
    }


# ============================================================
# LIST PRODUCTIONS
# ============================================================

@router.get("/")
def browse_productions(
    scope: Literal["all", "survey", "monthly"] = "all",
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
):
    try:
        productions = (
            list_productions(
                limit=limit,
                offset=offset,
                scope=scope,
            )
        )

    except Exception as exc:
        logger.exception(
            "Production listing failed"
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de charger "
                "les productions."
            ),
        ) from exc

    workflow = _workflow_action(lambda: workflow_repository.summaries(
        [item["production_id"] for item in productions]
    ))
    for item in productions:
        item["workflow"] = workflow.get(item["production_id"])

    return {
        "status": "ok",
        "productions": productions,
    }


# ============================================================
# GET SAVED PRODUCTION
# ============================================================

@router.get("/{production_id}")
def read_production(
    production_id: str,
):
    production_id = (
        production_id.strip()
    )

    if not production_id:
        raise HTTPException(
            status_code=400,
            detail=(
                "Identifiant de production vide."
            ),
        )

    try:
        production = get_production(
            production_id=production_id,
        )

    except Exception as exc:
        logger.exception(
            "Production loading failed: %s",
            production_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de charger "
                "la production."
            ),
        ) from exc

    if production is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Production introuvable."
            ),
        )

    return {
        "status": "ok",
        "production": production,
    }


# ============================================================
# GENERATE AND SAVE A NEW PLAN
# ============================================================

@router.post(
    "/{production_id}/plan",
    status_code=201,
)
def generate_editorial_plan(
    production_id: str,
):
    try:
        production = get_production(
            production_id=production_id,
        )

    except Exception as exc:
        logger.exception(
            "Production loading failed: %s",
            production_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de charger "
                "la production."
            ),
        ) from exc

    if production is None:
        raise HTTPException(
            status_code=404,
            detail="Production introuvable.",
        )

    if production["status"] not in {
        "CORPUS_PREPARED",
        "PLAN_TO_REVIEW",
    }:
        raise HTTPException(
            status_code=409,
            detail=(
                "La production ne permet pas "
                "une nouvelle génération du plan "
                "dans son état actuel."
            ),
        )

    try:
        snapshot = generate_production_plan(
            production_id=production_id,
        )

        saved_plan = save_production_plan(
            snapshot=snapshot,
        )

    except ValueError as exc:
        logger.exception(
            "Production plan rejected: %s",
            production_id,
        )

        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception(
            "Production plan generation "
            "or saving failed: %s",
            production_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "La génération ou "
                "l'enregistrement du plan "
                "n'a pas abouti. Consultez "
                "l'historique avant de relancer."
            ),
        ) from exc

    return {
        "status": "ok",
        "plan": saved_plan,
    }


# ============================================================
# READ LATEST OR SPECIFIC PLAN
# ============================================================

@router.get("/{production_id}/plan")
def read_editorial_plan(
    production_id: str,
    version: int | None = Query(
        default=None,
        ge=1,
    ),
):
    try:
        plan = get_production_plan(
            production_id=production_id,
            version=version,
        )

    except Exception as exc:
        logger.exception(
            "Production plan loading failed: %s",
            production_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de charger le plan."
            ),
        ) from exc

    if plan is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "Aucun plan trouvé "
                "pour cette production "
                "et cette version."
            ),
        )

    return {
        "status": "ok",
        "plan": plan,
    }


# ============================================================
# LIST PLAN HISTORY
# ============================================================

@router.get("/{production_id}/plans")
def browse_editorial_plan_versions(
    production_id: str,
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
):
    try:
        plans = list_production_plans(
            production_id=production_id,
            limit=limit,
            offset=offset,
        )

    except Exception as exc:
        logger.exception(
            "Production plan history failed: %s",
            production_id,
        )

        raise HTTPException(
            status_code=500,
            detail=(
                "Impossible de charger "
                "l'historique des plans."
            ),
        ) from exc

    return {
        "status": "ok",
        "plans": plans,
    }
