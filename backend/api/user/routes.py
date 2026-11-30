from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StringConstraints
from typing import Annotated, Optional

from api.user.models import (
    CreateUserPayload,
    AssignUniversePayload,
    LoginPayload,
    UpdateUserPayload,
    UserKeywordPayload,
    UserProfilePayload,
    UserPreferencesPayload,
    UserProfileAssistantPayload,
    UserProfileRegeneratePayload,
    UserProfileResponse,
    UserProfileAdminResponse,
    UserEditorialProfilePayload,
)

from core.user.user_service import (
    create_user,
    update_user,
    delete_user,
    assign_universes,
    list_users,
    get_user_by_email,
    get_user_by_id,
    get_user_universes,
    get_user_context,
    list_digest_users,
)

from core.user.user_organization_service import (
    create_organization,
    delete_organization,
    list_organizations,
    rename_organization,
)

from core.user.user_preferences_service import (
    get_user_preferences,
    add_user_preference,
    remove_user_preference,
    get_user_preferences_detailed,
    set_user_preferences,
)

from core.user.user_keyword_service import (
    get_user_keywords,
    add_user_keyword,
    remove_user_keyword,
)

from core.user.user_profile_service import (
    get_user_profile,
    update_user_profile,
)

from core.user.profile_orchestrator_service import (
    generate_and_save_user_profile,
    regenerate_current_user_profile,
    save_and_structure_editorial_profile,
)

from core.user.user_expert_service import (
    subscribe_user_to_expert,
    unsubscribe_user_from_expert,
    get_user_experts,
    get_expert_users,
)

from core.digest.bootstrap_service import (
    bootstrap_profile_digests,
)

from core.user.user_access_service import (
    register_user_session,
)

from core.user.profile_assistant_service import (
    run_profile_assistant,
    extract_labels,
)

from utils.auth import get_user_id_from_request

from core.user.profile_editorial_service import generate_profile_editorial_text


router = APIRouter()

# ============================================================
# PROFILE RESPONSE PROJECTIONS
# ============================================================

def _build_public_profile(
    user_id: str,
    profile: Optional[dict],
) -> Optional[dict]:
    """
    Return only the profile information allowed on the
    public front.
    """

    if not profile:

        return None

    return UserProfileResponse(

        user_id=user_id,

        geography_1=profile.get(
            "geography_1"
        ),

        geography_2=profile.get(
            "geography_2"
        ),

        geography_3=profile.get(
            "geography_3"
        ),

        profile_text=profile.get(
            "profile_text"
        ),

    ).model_dump()


def _build_admin_profile(
    user_id: str,
    profile: Optional[dict],
) -> Optional[dict]:
    """
    Return the complete three-layer profile for admin use.
    """

    if not profile:

        return None

    return UserProfileAdminResponse(

        user_id=user_id,

        geography_1=profile.get(
            "geography_1"
        ),

        geography_2=profile.get(
            "geography_2"
        ),

        geography_3=profile.get(
            "geography_3"
        ),

        profile_text=profile.get(
            "profile_text"
        ),

        profile_editorial_text=profile.get(
            "profile_editorial_text"
        ),

        profile_editorial_source_hash=profile.get(
            "profile_editorial_source_hash"
        ),

        profile_editorial_transformer_version=(
            profile.get(
                "profile_editorial_transformer_version"
            )
        ),

        profile_editorial_at=profile.get(
            "profile_editorial_at"
        ),

        profile_editorial_status=profile.get(
            "profile_editorial_status"
        ),

        profile_editorial_error=profile.get(
            "profile_editorial_error"
        ),

        structured_profile=profile.get(
            "structured_profile"
        ),

        profile_source_hash=profile.get(
            "profile_source_hash"
        ),

        profile_schema_version=profile.get(
            "profile_schema_version"
        ),

        profile_transformer_version=profile.get(
            "profile_transformer_version"
        ),

        profile_structured_at=profile.get(
            "profile_structured_at"
        ),

        profile_structured_status=profile.get(
            "profile_structured_status"
        ),

        profile_structured_error=profile.get(
            "profile_structured_error"
        ),

    ).model_dump()


# =========================================================
# USER PREFERENCES
# =========================================================

@router.get("/preferences")
def get_preferences(request: Request):

    user_id = get_user_id_from_request(request)

    if not user_id:
        return {
            "preferences": {
                "COMPANY": [],
                "TOPIC": [],
                "SOLUTION": [],
            }
        }

    from core.user.user_preferences_service import get_user_preferences_grouped

    prefs = get_user_preferences_grouped(user_id)

    return {
        "preferences": prefs or {
            "COMPANY": [],
            "TOPIC": [],
            "SOLUTION": [],
        }
    }


@router.post("/preferences/add")
def add_preference(
    request: Request,
    payload: dict,
):

    user_id = get_user_id_from_request(
        request
    )

    if not user_id:

        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
        )

    try:

        add_user_preference(
            user_id,
            payload.get("type"),
            payload.get("value_id"),
        )

        return {
            "status": "ok",
        }

    except ValueError as e:

        raise HTTPException(
            status_code=400,
            detail=str(e),
        )


@router.post("/preferences/remove")
def remove_preference(request: Request, payload: dict):

    user_id = get_user_id_from_request(request)

    if not user_id:
        raise HTTPException(status_code=401, detail="Not authenticated")

    remove_user_preference(
        user_id,
        payload.get("type"),
        payload.get("value_id")
    )

    return {"status": "ok"}

# =========================================================
# USER PREFERENCES (ADMIN)
# =========================================================

@router.get("/preferences/{user_id}")
def get_preferences_by_user(
    user_id: str
):

    prefs = get_user_preferences_detailed(
        user_id
    )

    return {
        "preferences": prefs
    }

# =========================================================
# USER PREFERENCES (ADMIN UPDATE)
# =========================================================

@router.post("/preferences/update")
def update_preferences(
    payload: UserPreferencesPayload,
):

    try:

        set_user_preferences(
            user_id=payload.user_id,
            companies=payload.companies,
            solutions=payload.solutions,
            topics=payload.topics,
        )

        return {
            "status": "ok",
        }

    except ValueError as e:

        raise HTTPException(
            status_code=400,
            detail=str(e),
        )

# =========================================================
# USER KEYWORDS
# =========================================================

@router.get("/keywords/{user_id}")
def get_keywords(user_id: str):

    keywords = get_user_keywords(user_id)

    return {
        "keywords": keywords
    }

# =========================================================
# USER KEYWORDS (CURRENT USER)
# =========================================================

@router.get("/keywords")
def get_my_keywords(request: Request):

    user_id = get_user_id_from_request(request)

    if not user_id:
        return {
            "keywords": []
        }

    return {
        "keywords": get_user_keywords(user_id)
    }


@router.post("/keywords/add")
def add_keyword(
    request: Request,
    payload: UserKeywordPayload
):

    user_id = (
        payload.user_id
        or get_user_id_from_request(request)
    )

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated"
        )

    add_user_keyword(
        user_id=user_id,
        keyword=payload.keyword,
    )

    return {
        "status": "ok"
    }


@router.post("/keywords/remove")
def remove_keyword(
    request: Request,
    payload: UserKeywordPayload
):

    user_id = (
        payload.user_id
        or get_user_id_from_request(request)
    )

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated"
        )

    remove_user_keyword(
        user_id=user_id,
        keyword=payload.keyword,
    )

    return {
        "status": "ok"
    }

# =========================================================
# USER PROFILE BY ID — PUBLIC REPRESENTATION
# =========================================================

@router.get("/profile/{user_id}")
def get_profile(
    user_id: str,
):

    profile = get_user_profile(
        user_id
    )

    return {
        "profile":
            _build_public_profile(
                user_id=user_id,
                profile=profile,
            )
    }


# =========================================================
# USER PROFILE — CURRENT USER
# =========================================================

@router.get("/profile")
def get_my_profile(
    request: Request,
):

    user_id = get_user_id_from_request(
        request
    )

    if not user_id:

        return {
            "profile": None
        }

    profile = get_user_profile(
        user_id
    )

    return {
        "profile":
            _build_public_profile(
                user_id=user_id,
                profile=profile,
            )
    }


# =========================================================
# USER PROFILE — ADMIN REPRESENTATION
# =========================================================

@router.get("/profile/admin/{user_id}")
def get_admin_profile(
    user_id: str,
):

    profile = get_user_profile(
        user_id
    )

    if not profile:

        raise HTTPException(
            status_code=404,
            detail="Profil utilisateur introuvable",
        )

    return {
        "profile":
            _build_admin_profile(
                user_id=user_id,
                profile=profile,
            )
    }


@router.post("/profile/update")
def update_profile(
    request: Request,
    payload: UserProfilePayload,
):

    user_id = (
        payload.user_id
        or get_user_id_from_request(
            request
        )
    )

    if not user_id:

        raise HTTPException(
            status_code=401,
            detail="Utilisateur non authentifié",
        )

    user = get_user_by_id(
        user_id
    )

    if not user:

        raise HTTPException(
            status_code=404,
            detail="Utilisateur introuvable",
        )

    language = (
        user.get(
            "LANGUAGE"
        )
        or "fr"
    )

    try:

        current_profile = (
            get_user_profile(
                user_id
            )
            or {}
        )

        payload_fields = (
            payload.model_fields_set
        )

        geography_1 = (
            current_profile.get(
                "geography_1"
            )
        )

        geography_2 = (
            current_profile.get(
                "geography_2"
            )
        )

        geography_3 = (
            current_profile.get(
                "geography_3"
            )
        )

        profile_text = (
            current_profile.get(
                "profile_text"
            )
        )

        if "geography_1" in payload_fields:

            geography_1 = (
                payload.geography_1
            )

        if "geography_2" in payload_fields:

            geography_2 = (
                payload.geography_2
            )

        if "geography_3" in payload_fields:

            geography_3 = (
                payload.geography_3
            )

        if "profile_text" in payload_fields:

            profile_text = (
                payload.profile_text
            )

        if not isinstance(
            profile_text,
            str,
        ):

            profile_text = ""

        profile_text = (
            profile_text.strip()
        )

        if not profile_text:

            raise HTTPException(
                status_code=400,
                detail=(
                    "Le profil ne peut pas "
                    "être vide"
                ),
            )

        # Saving the public profile must not generate the editorial mandate
        # or rebuild the JSON. Keep previously generated outputs untouched
        # unless the source values have actually changed.
        changed = any((
            current_profile.get("profile_text") != profile_text,
            current_profile.get("geography_1") != geography_1,
            current_profile.get("geography_2") != geography_2,
            current_profile.get("geography_3") != geography_3,
        ))

        if changed:
            update_user_profile(
                user_id=user_id,
                geography_1=geography_1,
                geography_2=geography_2,
                geography_3=geography_3,
                profile_text=profile_text,
            )

        saved_profile = (
            get_user_profile(
                user_id
            )
        )

        return {

            "status": "saved" if changed else "unchanged",

            "profile":
                _build_public_profile(
                    user_id=user_id,
                    profile=saved_profile,
                ),

        }

    except HTTPException:

        raise

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=(
                "Erreur lors de la sauvegarde "
                f"du profil : {error}"
            ),
        )

# =========================================================
# PROFILE ASSISTANT
# =========================================================

@router.post("/profile/assistant")
def profile_assistant(
    request: Request,
    payload: UserProfileAssistantPayload,
):

    user_id = (
        payload.user_id
        or get_user_id_from_request(
            request
        )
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
            status_code=404,
            detail="User not found",
        )

    language = (
        user.get("LANGUAGE")
        or "fr"
    )

    try:

        (
            result,
            error,
        ) = run_profile_assistant(
            user_id=user_id,
            messages=payload.messages,
            language=language,
            account_context={
                "name": user.get(
                    "NAME"
                ),
                "display_name": user.get(
                    "DISPLAY_NAME"
                ),
                "company": user.get(
                    "COMPANY"
                ),
                "description": user.get(
                    "DESCRIPTION"
                ),
                "profile_type": (
                    user.get(
                        "PROFILE_TYPE"
                    )
                    or "USER"
                ),
                "role": user.get(
                    "ROLE"
                ),
            },
        )

        if error:

            raise HTTPException(
                status_code=500,
                detail=error,
            )

        return result

    except HTTPException:

        raise

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=(
                "Erreur assistant de profil : "
                f"{error}"
            ),
        )

# =========================================================
# REGENERATE CURRENT USER PROFILE
# =========================================================

@router.post("/profile/regenerate")
def regenerate_profile(
    request: Request,
    payload: UserProfileRegeneratePayload,
):

    user_id = (
        payload.user_id
        or get_user_id_from_request(
            request
        )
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
            status_code=404,
            detail="User not found",
        )

    language = (
        user.get(
            "LANGUAGE"
        )
        or "fr"
    )

    try:

        (
            result,
            error,
        ) = regenerate_current_user_profile(
            user_id=user_id,
            language=language,
        )

        if error:

            raise HTTPException(
                status_code=400,
                detail=error,
            )

        saved_profile = get_user_profile(
            user_id
        )

        return {

            "status":
                "regenerated",

            "profile":
                _build_public_profile(
                    user_id=user_id,
                    profile=saved_profile,
                ),

        }

    except HTTPException:

        raise

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=(
                "Erreur régénération du profil : "
                f"{error}"
            ),
        )


# =========================================================
# REGENERATE USER PROFILE — ADMIN
# =========================================================

@router.post("/profile/admin/regenerate")
def regenerate_admin_profile(
    payload: UserProfileRegeneratePayload,
):

    user_id = payload.user_id

    if not user_id:

        raise HTTPException(
            status_code=400,
            detail="user_id manquant",
        )

    user = get_user_by_id(
        user_id
    )

    if not user:

        raise HTTPException(
            status_code=404,
            detail="User not found",
        )

    language = (
        user.get(
            "LANGUAGE"
        )
        or "fr"
    )

    try:

        (
            result,
            error,
        ) = regenerate_current_user_profile(
            user_id=user_id,
            language=language,
        )

        if error:

            raise HTTPException(
                status_code=400,
                detail=error,
            )

        saved_profile = get_user_profile(
            user_id
        )

        return {

            "status":
                "regenerated",

            "profile":
                _build_admin_profile(
                    user_id=user_id,
                    profile=saved_profile,
                ),

            "generation":
                result,

        }

    except HTTPException:

        raise

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=(
                "Erreur régénération du profil : "
                f"{error}"
            ),
        )

# =========================================================
# USER LANGUAGE
# =========================================================

@router.post("/language")
def update_language(
    request: Request,
    payload: dict
):

    user_id = get_user_id_from_request(
        request
    )

    if not user_id:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated"
        )

    language = (
        payload.get("language")
        or "fr"
    )

    user = get_user_by_id(user_id)

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User not found"
        )

    update_user(
        UpdateUserPayload(
            user_id=user_id,
            name=user.get("NAME"),
            company=user.get("COMPANY"),
            language=language,
            role=user.get("ROLE"),
            universes=None,
        )
    )

    return {
        "status": "ok"
    }

# =========================================================
# CREATE USER
# =========================================================

@router.post("/create")
def create_user_route(payload: CreateUserPayload):
    try:
        user_id = create_user(payload)
        return {
            "status": "ok",
            "user_id": user_id,
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))



@router.get("/bootstrap-admin")
def bootstrap_admin(secret: str):

    if secret != "INIT_123":
        raise HTTPException(status_code=403)

    existing = get_user_by_email("mister.fredo@gmail.com")

    if existing:
        return {"status": "already_exists"}

    payload = CreateUserPayload(
        email="mister.fredo@gmail.com",
        password="felixmax55",
        name="Admin Fredo",
        company="Curator",
        language="fr",
        role="admin",
        profile_type="USER",
        universes=[]
    )

    user_id = create_user(payload)

    return {
        "status": "created",
        "user_id": user_id
    }

# =========================================================
# LIST USERS
# =========================================================

@router.get("/list")
def list_users_route(
    profile_type: Optional[str] = None,
):

    users = list_users(
        profile_type=profile_type,
    )

    return {
        "users": users,
    }


# =========================================================
# LIST DIGEST PROFILES
# =========================================================

@router.get("/digest-users")
def list_digest_users_route(
    profile_type: str = "USER",
):

    users = list_digest_users(
        profile_type=profile_type,
    )

    return {
        "users": users,
    }

# =========================================================
# UPDATE USER
# =========================================================

@router.post("/update")
def update_user_route(payload: UpdateUserPayload):
    try:
        update_user(payload)
        return {"status": "ok"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

# =========================================================
# DELETE USER
# =========================================================

@router.delete("/{user_id}")
def delete_user_route(
    user_id: str,
):

    try:

        result = delete_user(
            user_id
        )

        return result

    except ValueError as e:

        raise HTTPException(
            status_code=404,
            detail=str(e),
        )

    except Exception as e:

        raise HTTPException(
            status_code=500,
            detail=f"Erreur suppression user : {e}",
        )


# =========================================================
# LOGIN
# =========================================================

@router.post("/login")
def login(payload: LoginPayload):

    user = get_user_by_email(payload.email)

    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if payload.password != user["PASSWORD"]:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    universes = get_user_universes(user["ID_USER"])

    return {
        "token": user["ID_USER"],
        "user_id": user["ID_USER"],
        "email": user["EMAIL"],
        "role": user.get("ROLE", "user"),
        "profile_type": user.get("PROFILE_TYPE", "USER"),
        "language": user.get("LANGUAGE", "fr"),  # 🔥 AJOUT
        "universes": universes,
    }

# =========================================================
# REGISTER USER SESSION
# =========================================================

@router.post("/access/session")
def register_access_session(
    request: Request,
    payload: dict,
):

    user_id = get_user_id_from_request(
        request
    )

    if not user_id:

        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
        )

    session_id = payload.get(
        "session_id"
    )

    if not session_id:

        raise HTTPException(
            status_code=400,
            detail="Missing session_id",
        )

    forwarded_for = request.headers.get(
        "x-forwarded-for"
    )

    ip_address = (

        forwarded_for.split(",")[0].strip()

        if forwarded_for

        else (
            request.client.host
            if request.client
            else None
        )

    )

    user_agent = request.headers.get(
        "user-agent"
    )

    try:

        return register_user_session(

            user_id=user_id,

            session_id=session_id,

            ip_address=ip_address,

            user_agent=user_agent,

        )

    except ValueError as error:

        raise HTTPException(

            status_code=400,

            detail=str(error),

        )

    except Exception as error:

        raise HTTPException(

            status_code=500,

            detail=(
                "Erreur enregistrement session : "
                f"{error}"
            ),

        )


# =========================================================
# GET CURRENT USER (ME)
# =========================================================

@router.get("/me")
def get_me(request: Request):

    user_id = get_user_id_from_request(request)

    if not user_id:
        return {"user": None}

    user = get_user_by_id(user_id)

    if not user:
        return {"user": None}

    return {"user": user}


# =========================================================
# USER CONTEXT
# =========================================================

@router.get("/context")
def get_context(request: Request):

    user_id = get_user_id_from_request(request)

    # 🔥 MODE PUBLIC
    if not user_id:
        return {
            "universes": [],
            "preferences": {
                "COMPANY": [],
                "TOPIC": [],
                "SOLUTION": [],
            }
        }

    context = get_user_context(user_id)

    if not context:
        return {}

    return context

# =========================================================
# ASSIGN UNIVERS
# =========================================================

@router.post("/assign-universes")
def assign_universes_route(payload: AssignUniversePayload):
    assign_universes(payload.user_id, payload.universes)

    return {
        "status": "ok",
        "assigned": payload.universes,
    }

# =========================================================
# ADMIN / EXPERTS
# =========================================================

@router.get("/admin/experts")
def admin_list_experts():

    users = list_users(
        profile_type="EXPERT",
    )

    return {
        "experts": users,
    }


# =========================================================
# USER / EXPERTS
# =========================================================

@router.get("/experts")
def list_user_experts(
    request: Request,
):

    user_id = get_user_id_from_request(
        request
    )

    if not user_id:

        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
        )

    return get_user_experts(
        user_id=user_id,
    )


@router.post("/experts/{expert_id}")
def subscribe_to_expert(
    expert_id: str,
    request: Request,
):

    user_id = get_user_id_from_request(
        request
    )

    if not user_id:

        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
        )

    try:

        return subscribe_user_to_expert(

            user_id=user_id,

            expert_id=expert_id,

        )

    except ValueError as error:

        raise HTTPException(

            status_code=400,

            detail=str(
                error,
            ),

        )


@router.delete("/experts/{expert_id}")
def unsubscribe_from_expert(
    expert_id: str,
    request: Request,
):

    user_id = get_user_id_from_request(
        request
    )

    if not user_id:

        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
        )

    return unsubscribe_user_from_expert(

        user_id=user_id,

        expert_id=expert_id,

    )

@router.get("/expert/{expert_id}/users")
def list_expert_users(
    expert_id: str,
):

    return get_expert_users(
        expert_id
    )

@router.post("/profile/admin/editorial/update")
def update_admin_editorial_profile(
    request: Request,
    payload: UserEditorialProfilePayload,
):
    user = get_user_by_id(payload.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not payload.profile_editorial_text.strip():
        raise HTTPException(status_code=400, detail="Le profil éditorial ne peut pas être vide")
    try:
        result, error = save_and_structure_editorial_profile(
            user_id=payload.user_id,
            editorial_profile_text=payload.profile_editorial_text,
            language=user.get("LANGUAGE") or "fr",
        )
        if error:
            raise HTTPException(status_code=400, detail=error)
        return {
            **(result or {}),
            "profile": _build_admin_profile(
                user_id=payload.user_id,
                profile=get_user_profile(payload.user_id),
            ),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur sauvegarde éditoriale : {exc}")


@router.post("/profile/admin/editorial/propose")
def propose_admin_editorial_profile(
    request: Request,
    payload: UserProfileRegeneratePayload,
):
    if not payload.user_id:
        raise HTTPException(status_code=400, detail="user_id manquant")
    user = get_user_by_id(payload.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    current = get_user_profile(payload.user_id) or {}
    text = current.get("profile_text") or ""
    if not text.strip():
        raise HTTPException(status_code=400, detail="Enregistrez un profil de base avant la génération")
    preferences = get_user_preferences_detailed(payload.user_id) or {}
    try:
        proposal = generate_profile_editorial_text(
            profile_text=text,
            geography_1=current.get("geography_1"),
            geography_2=current.get("geography_2"),
            geography_3=current.get("geography_3"),
            companies=extract_labels(preferences.get("companies")),
            solutions=extract_labels(preferences.get("solutions")),
            topics=extract_labels(preferences.get("topics")),
            language=user.get("LANGUAGE") or "fr",
            account_context={
                "name": user.get("NAME"),
                "display_name": user.get("DISPLAY_NAME"),
                "company": user.get("COMPANY"),
                "description": user.get("DESCRIPTION"),
                "profile_type": user.get("PROFILE_TYPE") or "USER",
                "role": user.get("ROLE"),
            },
        )
        return {"status": "proposed", "profile_editorial_text": proposal}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Erreur proposition éditoriale : {exc}")


# =========================================================
# ADMIN / USER ORGANIZATIONS
# =========================================================

class OrganizationNamePayload(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _require_organization_admin(request: Request):
    user_id = get_user_id_from_request(request)
    user = get_user_by_id(user_id) if user_id else None

    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    if user.get("ROLE") != "admin" or user.get("IS_ACTIVE") is False:
        raise HTTPException(status_code=403, detail="Admin access required")


@router.get("/organizations", dependencies=[Depends(_require_organization_admin)])
def list_organizations_route():
    return {"organizations": list_organizations()}


@router.post("/organizations", dependencies=[Depends(_require_organization_admin)], status_code=201)
def create_organization_route(payload: OrganizationNamePayload):
    organization_id = create_organization(payload.name)
    return {"organization_id": organization_id, "name": payload.name}


@router.patch("/organizations/{organization_id}", dependencies=[Depends(_require_organization_admin)])
def rename_organization_route(organization_id: str, payload: OrganizationNamePayload):
    try:
        rename_organization(organization_id, payload.name)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error

    return {"organization_id": organization_id, "name": payload.name}


@router.delete(
    "/organizations/{organization_id}",
    dependencies=[Depends(_require_organization_admin)],
)
def delete_organization_route(organization_id: str):
    try:
        delete_organization(organization_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return {"status": "ok", "organization_id": organization_id}


# =========================================================
# GET USER (BY ID)
# =========================================================

@router.get("/{user_id}")
def get_user(user_id: str):
    user = get_user_by_id(user_id)

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    universes = get_user_universes(user_id)

    return {
        "user": user,
        "universes": universes,
    }


# =========================================================
# ADMIN / USER / EXPERTS
# =========================================================

@router.get("/admin/{user_id}/experts")
def admin_list_user_experts(
    user_id: str,
):

    return {
        "experts": get_user_experts(
            user_id
        )
    }

@router.post(
    "/admin/{user_id}/experts/{expert_id}"
)
def admin_subscribe_user_to_expert(
    user_id: str,
    expert_id: str,
):

    try:

        return subscribe_user_to_expert(

            user_id=user_id,

            expert_id=expert_id,

        )

    except ValueError as error:

        raise HTTPException(

            status_code=400,

            detail=str(
                error,
            ),

        )


@router.delete("/admin/{user_id}/experts/{expert_id}")
def admin_unsubscribe_user_from_expert(
    user_id: str,
    expert_id: str,
):

    unsubscribe_user_from_expert(
        user_id,
        expert_id,
    )

    return {
        "status": "ok",
    }
