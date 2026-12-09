import logging
from datetime import date as CalendarDate
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from openai import APIError
from pydantic import BaseModel, ConfigDict, Field

from core.editorial import repository, service, review_history, topic_decisions
from core.editorial.weekly_review import ReviewUnavailable, build_weekly_review
from core.automation import store
from core.automation.adapters import _review_snapshot, Waiting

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

class MasterDossierInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=20000)
    angle: str = Field(default="", max_length=20000)


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["PENDING", "RETAINED", "DEFERRED", "DISMISSED"]
    reason: str | None = Field(default=None, max_length=2000)
    dossier_id: UUID | None = None
    new_dossier: MasterDossierInput | None = None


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
    end, available_from = payload.week_end, payload.available_from
    today = datetime.now(ZoneInfo("Europe/Paris")).date()
    if end.weekday() != 6 or available_from.weekday() != 0:
        raise HTTPException(422, "Choisis un dimanche de clôture et un lundi de début de couverture.")
    if available_from > end:
        raise HTTPException(422, "Période de couverture invalide.")
    if end >= today:
        raise HTTPException(422, "La semaine sélectionnée n’est pas terminée.")
    start = max(end - timedelta(days=27), available_from)
    try:
        with review_history.review_execution(end) as lease:
            fingerprint, coverage = _review_snapshot(start, end)
            previous = review_history.previous_review(end, available_from)
            result = build_weekly_review(end, available_from, previous)
            lease.check()
            after, _ = _review_snapshot(start, end)
            if after != fingerprint:
                raise HTTPException(409, "Le corpus Editorial a changé pendant la génération. Vérifie la couverture avant de relancer.")
            result["editorial_fingerprint"] = fingerprint
            result["editorial_coverage"] = coverage
            lease.check()
            saved = review_history.save_review(result)
            return review_history.public_review(saved)
    except store.Busy as exc:
        raise HTTPException(409, "Une Weekly Review est déjà en cours pour cette période ou le verrou a été perdu.") from exc
    except Waiting as exc:
        raise HTTPException(409, str(exc)) from exc
    except ReviewUnavailable as exc:
        raise HTTPException(502, str(exc)) from exc
    except APIError as exc:
        raise HTTPException(502, str(exc)) from exc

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

@router.post("/weekly-reviews/{review_id}/topics/{topic_id}/decision")
def update_decision(review_id: UUID, topic_id: UUID, payload: DecisionRequest):
    review = review_history.read_review(str(review_id))
    if review is None:
        raise HTTPException(404, "Revue introuvable.")
    if payload.status == "RETAINED":
        destination = dossier_action(
            dossier_opportunities.accept, review, str(topic_id),
            str(payload.dossier_id) if payload.dossier_id else None,
            payload.new_dossier.model_dump() if payload.new_dossier else None,
            payload.reason,
        )
        return {**review_history.public_review(review), "retained_dossier_id": destination}
    if payload.dossier_id or payload.new_dossier:
        raise HTTPException(422, "Le rattachement requiert une opportunité retenue.")
    dossier_action(topic_decisions.set_decision, review, str(topic_id), payload.status, payload.reason)
    return review_history.public_review(review)


@router.post("/weekly-reviews/{review_id}/topics/{topic_id}/dossier-suggestion")
def suggest_opportunity_dossier(review_id: UUID, topic_id: UUID):
    return dossier_action(dossier_opportunities.suggest, _read_weekly_review(review_id), str(topic_id))


from core.editorial import dossier_merge, dossier_opportunities, dossiers, dossier_jobs

class DossierCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1,max_length=500)
    description: str = Field(default="",max_length=20000)
    angle: str = Field(default="",max_length=20000)

class DossierUpdate(DossierCreate):
    status: Literal["ACTIVE","PAUSED","ARCHIVED","DISMISSED"]
    universe_id: str | None = Field(default=None, min_length=1, max_length=128)
    referent_user_id: str | None = Field(default=None, min_length=1, max_length=128)
    monday_followup: bool = False

class DossierContentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["SELECTED","DISMISSED"]


def dossier_action(call,*args):
    try:
        return action(call,*args)
    except store.Busy as exc:
        raise HTTPException(409,"Dossier en cours de modification. Réessaie.") from exc

@router.get("/dossiers")
def list_dossiers(limit: int=Query(100,ge=1,le=100),offset: int=Query(0,ge=0)):
    return {"dossiers":dossier_action(dossiers.list_dossiers,limit,offset)}

@router.post("/dossiers", status_code=201)
def create_dossier(payload: DossierCreate):
    return dossier_action(dossiers.create_manual,payload.title,payload.description,payload.angle)

@router.get("/dossiers/backfill")
def backfill_status():
    return {"job": dossier_jobs.public(dossier_jobs.latest())}

@router.post("/dossiers/backfill", status_code=202)
def backfill_dossiers(background_tasks: BackgroundTasks):
    try:
        job = dossier_jobs.start()
    except store.Busy:
        job = dossier_jobs.latest()
        if not job:
            raise HTTPException(409, "Initialisation en cours, réessaie.")
    background_tasks.add_task(dossier_jobs.run, job['id'])
    return {"job": dossier_jobs.public(job)}

class DossierMergeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_id: UUID


@router.post("/dossiers/{dossier_id}/merge")
def merge_dossier(dossier_id: UUID, payload: DossierMergeInput):
    return dossier_action(dossier_merge.merge_dossiers, str(dossier_id), str(payload.target_id))


@router.get("/dossiers/{dossier_id}")
def read_dossier(dossier_id: UUID):
    return dossier_action(dossiers.read_dossier,str(dossier_id))

@router.post("/dossiers/{dossier_id}")
def update_dossier(dossier_id: UUID,payload: DossierUpdate):
    settings = payload.model_dump(
        include={"universe_id", "referent_user_id", "monday_followup"}, exclude_unset=True,
    )
    return dossier_action(
        dossiers.update, str(dossier_id), payload.title, payload.description, payload.angle,
        payload.status, settings,
    )

@router.post("/dossiers/{dossier_id}/contents/{content_id}")
def update_dossier_content(dossier_id: UUID,content_id: UUID,payload: DossierContentUpdate):
    return dossier_action(dossiers.change_content,str(dossier_id),str(content_id),payload.status)

from core.editorial import proposals, proposal_jobs

class ProposalInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    format: Literal['STUDY','ARTICLE','POST']
    language: Literal['FR','EN']
    title: str=Field(min_length=1,max_length=500)
    angle: str=''
    rationale: str=''
    arguments: list[dict]=Field(default_factory=list)
    missing_elements: list[str]=Field(default_factory=list)
    instructions: str=''
    content_ids: list[str]
    document_references: list[dict[str,str]]=Field(default_factory=list)
    knowledge_analysis: dict=Field(default_factory=dict)
    status: Literal['PENDING','RETAINED','DISMISSED']='PENDING'

class ProposalGenerationInput(BaseModel):
    corpus_type: Literal['NEWS','DOCUMENTS','MIXED']='NEWS'
    language: Literal['FR','EN']='FR'
    formats: list[Literal['STUDY','ARTICLE']]=Field(min_length=1,max_length=2)
    instructions: str=Field(default='',max_length=10000)
    opportunity_ids: list[UUID]=Field(default_factory=list)

@router.get('/dossiers/{dossier_id}/opportunities')
def list_dossier_opportunities(dossier_id: UUID):
    return {"opportunities": dossier_action(dossier_opportunities.list_opportunities, str(dossier_id))}


@router.get('/dossiers/{dossier_id}/proposals')
def get_proposals(dossier_id: UUID):
    return {'proposals':proposals.list_proposals(str(dossier_id)),'job':proposal_jobs.public(proposal_jobs.latest(str(dossier_id)))}

@router.post('/dossiers/{dossier_id}/proposals')
def create_proposal(dossier_id: UUID,payload: ProposalInput):
    if payload.format == "POST":
        raise HTTPException(422, "Crée le post LinkedIn depuis un article validé.")
    return {'proposals':dossier_action(proposals.edit,str(dossier_id),payload.model_dump())}

@router.post('/dossiers/{dossier_id}/proposals/generate',status_code=202)
def generate_proposals(dossier_id: UUID,payload: ProposalGenerationInput,background_tasks: BackgroundTasks):
    d=str(dossier_id)
    job=dossier_action(proposal_jobs.start,d,payload.language,payload.formats,payload.instructions,payload.corpus_type,[str(id) for id in payload.opportunity_ids])
    background_tasks.add_task(proposal_jobs.run,d,job['id'])
    return {'job':proposal_jobs.public(job)}

@router.post('/dossiers/{dossier_id}/proposals/{proposal_id}')
def edit_proposal(dossier_id: UUID,proposal_id: UUID,payload: ProposalInput):
    if payload.format == "POST" and not any(
        item["id"] == str(proposal_id) and item["format"] == "POST"
        for item in dossier_action(proposals.list_proposals, str(dossier_id))
    ):
        raise HTTPException(422, "Crée le post LinkedIn depuis un article validé.")
    return {'proposals':dossier_action(proposals.edit,str(dossier_id),payload.model_dump(),str(proposal_id))}

from core.editorial import dossier_search, dossier_search_jobs
from core.touch.search_models import TouchResearchBrief, TouchConversationMessage
from core.touch.guided_research_models import TouchGuidedResearchPlan

class DossierPlanInput(BaseModel):
    plan: TouchGuidedResearchPlan
    history: list[TouchConversationMessage] = Field(default_factory=list)

class DossierSelectionInput(BaseModel):
    selected: list[str] = Field(default_factory=list,max_length=100)
    dismissed: list[str] = Field(default_factory=list,max_length=100)

@router.get('/dossiers/{dossier_id}/research-plan')
def dossier_plan(dossier_id: UUID):
    return {'state':dossier_action(dossier_search.read_plan,str(dossier_id))}

@router.post('/dossiers/{dossier_id}/research-plan')
def save_dossier_plan(dossier_id: UUID,payload: DossierPlanInput):
    return {'state':dossier_action(dossier_search.save_plan,str(dossier_id),payload.plan,payload.history)}

@router.get('/dossiers/{dossier_id}/searches')
def dossier_search_history(dossier_id: UUID):
    return {'searches':dossier_action(dossier_search.history,str(dossier_id))}

@router.post('/dossiers/{dossier_id}/searches',status_code=202)
def start_dossier_search(dossier_id: UUID,payload: TouchResearchBrief,background_tasks: BackgroundTasks):
    d=str(dossier_id); j=dossier_action(dossier_search.start,d,payload)
    background_tasks.add_task(dossier_search_jobs.run,d,j['id']); return j

@router.get('/dossiers/{dossier_id}/searches/{search_id}')
def get_dossier_search(dossier_id: UUID,search_id: UUID):
    return dossier_action(dossier_search.read,str(dossier_id),str(search_id))

@router.post('/dossiers/{dossier_id}/searches/{search_id}/resume',status_code=202)
def resume_dossier_search(dossier_id: UUID,search_id: UUID,background_tasks: BackgroundTasks):
    d=str(dossier_id); id=str(search_id); j=dossier_action(dossier_search.read,d,id)
    background_tasks.add_task(dossier_search_jobs.run,d,id); return j

@router.post('/dossiers/{dossier_id}/searches/{search_id}/selection')
def select_dossier_search(dossier_id: UUID,search_id: UUID,payload: DossierSelectionInput):
    return dossier_action(dossier_search.selection,str(dossier_id),str(search_id),payload.selected,payload.dismissed)

@router.post('/dossiers/{dossier_id}/searches/{search_id}/validate')
def validate_dossier_search(dossier_id: UUID,search_id: UUID):
    return dossier_action(dossier_search.validate,str(dossier_id),str(search_id))

from core.editorial import dossier_enrichment

@router.get('/weekly-reviews/{review_id}/enrichment')
def read_enrichment(review_id: UUID):
    _read_weekly_review(review_id)
    return dossier_action(dossier_enrichment.public,str(review_id))

@router.post('/weekly-reviews/{review_id}/enrichment',status_code=202)
def start_enrichment(review_id: UUID,background_tasks: BackgroundTasks):
    _read_weekly_review(review_id)
    background_tasks.add_task(dossier_enrichment.run,str(review_id))
    return {'status':'REQUESTED'}

from core.editorial import dossier_documents

class DocumentDecision(BaseModel):
    key: str
    status: Literal['SELECTED','DISMISSED']

@router.get('/dossiers/{dossier_id}/documents')
def dossier_documents_list(dossier_id: UUID):
    d=str(dossier_id)
    return {'corpus':dossier_action(dossier_documents.corpus,d),'jobs':dossier_action(dossier_documents.history,d)}

@router.post('/dossiers/{dossier_id}/documents/search',status_code=202)
def dossier_document_start(dossier_id: UUID,background_tasks: BackgroundTasks):
    d=str(dossier_id); j=dossier_action(dossier_documents.start,d)
    background_tasks.add_task(dossier_documents.run,d,j['id']); return j

@router.get('/dossiers/{dossier_id}/documents/search/{job_id}')
def dossier_document_read(dossier_id: UUID,job_id: UUID):
    return dossier_action(dossier_documents.read,str(dossier_id),str(job_id))

@router.post('/dossiers/{dossier_id}/documents/search/{job_id}/resume',status_code=202)
def dossier_document_resume(dossier_id: UUID,job_id: UUID,background_tasks: BackgroundTasks):
    d=str(dossier_id); j=str(job_id); state=dossier_action(dossier_documents.read,d,j)
    background_tasks.add_task(dossier_documents.run,d,j); return state

@router.post('/dossiers/{dossier_id}/documents/search/{job_id}/decision')
def dossier_document_decide(dossier_id: UUID,job_id: UUID,payload: DocumentDecision):
    return {'corpus':dossier_action(dossier_documents.decide,str(dossier_id),str(job_id),payload.key,payload.status)}

# Manual Study preparation — no generation.
from core.editorial import study_service

@router.post('/dossiers/{dossier_id}/proposals/{proposal_id}/study')
def prepare_proposal_study(dossier_id: UUID, proposal_id: UUID):
    return {'study': dossier_action(study_service.prepare, str(dossier_id), str(proposal_id))}

@router.get('/dossiers/{dossier_id}/proposals/{proposal_id}/study')
def read_proposal_study(dossier_id: UUID, proposal_id: UUID):
    return {'study': dossier_action(study_service.read, str(dossier_id), str(proposal_id))}


@router.get('/dossiers/{dossier_id}/proposals/{proposal_id}/study/context')
def proposal_study_context(dossier_id: UUID, proposal_id: UUID):
    return dossier_action(study_service.context, str(dossier_id), str(proposal_id))

@router.post('/dossiers/{dossier_id}/proposals/{proposal_id}/study/contributions')
def proposal_study_contributions(dossier_id: UUID, proposal_id: UUID):
    return dossier_action(study_service.extract_next, str(dossier_id), str(proposal_id))

@router.post('/dossiers/{dossier_id}/proposals/{proposal_id}/study/generate')
def generate_proposal_study(dossier_id: UUID, proposal_id: UUID):
    return dossier_action(study_service.generate, str(dossier_id), str(proposal_id))


class DossierStatusInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ACTIVE", "DISMISSED"]


@router.post('/dossiers/{dossier_id}/status')
def change_dossier_status(dossier_id: UUID, payload: DossierStatusInput):
    return dossier_action(dossiers.change_status, str(dossier_id), payload.status)


from core.editorial import article_service


class ArticleBriefInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reader: str = Field(min_length=1, max_length=1000)
    thesis: str = Field(min_length=1, max_length=2000)
    implications: str = Field(min_length=1, max_length=3000)


class ArticleSaveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    title: str = Field(min_length=1, max_length=500)
    body: str = Field(min_length=1, max_length=30000)
    excerpt: str | None = Field(default=None, min_length=1, max_length=220)
    summary: list[str] | None = Field(default=None, min_length=2, max_length=2)
    validate: bool = False


@router.get("/dossiers/{dossier_id}/proposals/{proposal_id}/article")
def read_proposal_article(dossier_id: UUID, proposal_id: UUID):
    return dossier_action(article_service.read, str(dossier_id), str(proposal_id))


@router.post("/dossiers/{dossier_id}/proposals/{proposal_id}/article/generate")
def generate_proposal_article(dossier_id: UUID, proposal_id: UUID, payload: ArticleBriefInput):
    return dossier_action(article_service.generate, str(dossier_id), str(proposal_id), payload.model_dump())


@router.post("/dossiers/{dossier_id}/proposals/{proposal_id}/article")
def save_proposal_article(dossier_id: UUID, proposal_id: UUID, payload: ArticleSaveInput):
    return dossier_action(article_service.save, str(dossier_id), str(proposal_id), payload.model_dump())


@router.post("/dossiers/{dossier_id}/proposals/{proposal_id}/article/brief")
def prepare_proposal_article_brief(dossier_id: UUID, proposal_id: UUID):
    return dossier_action(article_service.prepare_brief, str(dossier_id), str(proposal_id))


class ArticleRegenerateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)


@router.post("/dossiers/{dossier_id}/proposals/{proposal_id}/article/regenerate")
def regenerate_proposal_article(dossier_id: UUID, proposal_id: UUID, payload: ArticleRegenerateInput):
    return dossier_action(article_service.regenerate, str(dossier_id), str(proposal_id), payload.revision)


from core.editorial import monday_queue


class MondayDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ACCEPTED", "DEFERRED", "DISMISSED"]
    dossier_id: UUID | None = None
    new_dossier: MasterDossierInput | None = None
    opportunity_ids: list[UUID] | None = None


@router.get("/weekly-reviews/{review_id}/monday")
def get_monday_queue(review_id: UUID):
    return dossier_action(monday_queue.public, str(review_id))


@router.post("/weekly-reviews/{review_id}/monday", status_code=202)
def prepare_monday_queue(review_id: UUID, background_tasks: BackgroundTasks):
    state = dossier_action(monday_queue.start, str(review_id))
    background_tasks.add_task(monday_queue.run, state["week"])
    return dossier_action(monday_queue.public, str(review_id))


@router.post("/weekly-reviews/{review_id}/monday/{kind}/{item_id}")
def decide_monday_item(review_id: UUID, kind: Literal["route", "article"], item_id: UUID, payload: MondayDecisionInput,
                       background_tasks: BackgroundTasks):
    destination = {
        "dossier_id": str(payload.dossier_id) if payload.dossier_id else None,
        "new_dossier": payload.new_dossier.model_dump() if payload.new_dossier else None,
    } if payload.dossier_id or payload.new_dossier else None
    state = dossier_action(
        monday_queue.decide, str(review_id), kind, str(item_id), payload.status, destination,
        [str(id) for id in payload.opportunity_ids] if payload.opportunity_ids is not None else None,
    )
    if kind == "article" and payload.status == "ACCEPTED":
        background_tasks.add_task(monday_queue.produce_article, state["week"], str(item_id))
    return state


@router.get("/articles")
def list_editorial_articles():
    return dossier_action(article_service.board)



from core.editorial import linkedin_post_service


class LinkedInPostSaveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=2400)
    article_url: str = Field(default="", max_length=1024)
    revision: int = Field(ge=1)
    validate: bool = False


@router.post("/dossiers/{dossier_id}/proposals/{proposal_id}/article/linkedin/generate")
def generate_linkedin_post(dossier_id: UUID, proposal_id: UUID):
    return dossier_action(linkedin_post_service.generate, str(dossier_id), str(proposal_id))


@router.post("/dossiers/{dossier_id}/proposals/{proposal_id}/article/linkedin")
def save_linkedin_post(dossier_id: UUID, proposal_id: UUID, payload: LinkedInPostSaveInput):
    return dossier_action(linkedin_post_service.save, str(dossier_id), str(proposal_id), payload.model_dump())


from core.editorial import timeframe_service


class TimeFramePeriodInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: CalendarDate
    end: CalendarDate


class TimeFrameEventInput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    id: UUID
    actor: str = Field(min_length=1, max_length=150)
    scope: str = Field(default="", max_length=180)
    label: str = Field(min_length=1, max_length=220)
    status: Literal["ANNOUNCED", "TESTING", "ACTIVE", "RESTRICTED", "REFUSED", "WITHDRAWN", "UNCONFIRMED"]
    event_date: CalendarDate | None = None
    source_ids: list[str] = Field(min_length=1, max_length=100)


class TimeFrameSaveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    events: list[TimeFrameEventInput] = Field(max_length=40)
    validate: bool = False


@router.get("/dossiers/{dossier_id}/timeframes")
def list_timeframes(dossier_id: UUID):
    return {"editions": dossier_action(timeframe_service.editions, str(dossier_id))}


@router.post("/dossiers/{dossier_id}/timeframes")
def create_timeframe(dossier_id: UUID, payload: TimeFramePeriodInput):
    return dossier_action(timeframe_service.generate, str(dossier_id),
                          payload.start.isoformat(), payload.end.isoformat())


@router.get("/dossiers/{dossier_id}/timeframes/{edition_id}")
def read_timeframe(dossier_id: UUID, edition_id: UUID):
    return dossier_action(timeframe_service.read, str(dossier_id), str(edition_id))


@router.post("/dossiers/{dossier_id}/timeframes/{edition_id}")
def save_timeframe(dossier_id: UUID, edition_id: UUID, payload: TimeFrameSaveInput):
    return dossier_action(timeframe_service.save, str(dossier_id), str(edition_id), payload.revision,
                          [item.model_dump(mode="json") for item in payload.events], payload.validate)
