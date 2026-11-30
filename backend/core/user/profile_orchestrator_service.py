from typing import (
    Any,
    Dict,
    Optional,
    Tuple,
)

from core.user.profile_transformer_service import (
    build_profile_source_hash,
    transform_user_profile,
)

from core.user.user_profile_service import (
    get_user_profile,
    mark_profile_structured_building,
    record_profile_transformation_error,
    save_validated_user_profile,
)


# ============================================================
# TYPES
# ============================================================

OrchestratorResult = Tuple[
    Optional[Dict[str, Any]],
    Optional[str],
]


# ============================================================
# GET CURRENT READY STRUCTURED PROFILE
# ============================================================

def get_current_ready_profile(
    user_id: str,
    source_hash: str,
) -> Optional[Dict[str, Any]]:

    current_profile = get_user_profile(
        user_id=user_id,
    )

    if not current_profile:

        return None

    if (
        current_profile.get(
            "profile_source_hash"
        )
        != source_hash
    ):

        return None

    if (
        current_profile.get(
            "profile_structured_status"
        )
        != "READY"
    ):

        return None

    structured_profile = (
        current_profile.get(
            "structured_profile"
        )
    )

    if not structured_profile:

        return None

    return current_profile


# ============================================================
# CLEAN PROFILE TEXT
# ============================================================

def _clean_profile_text(
    profile_text: Optional[str],
) -> str:

    if not isinstance(
        profile_text,
        str,
    ):

        return ""

    return profile_text.strip()


# ============================================================
# GENERATE AND SAVE PROFILE
# ============================================================

def generate_and_save_user_profile(
    user_id: str,
    profile_text: str,
    geography_1: Optional[str] = None,
    geography_2: Optional[str] = None,
    geography_3: Optional[str] = None,
    language: str = "fr",
    model: Optional[str] = None,
    force: bool = False,
) -> OrchestratorResult:

    if not user_id:

        return (
            None,
            "user_id manquant",
        )

    cleaned_profile_text = (
        _clean_profile_text(
            profile_text
        )
    )

    if not cleaned_profile_text:

        return (
            None,
            "Impossible de structurer un profil vide",
        )

    # ========================================================
    # STRUCTURED SOURCE HASH
    # ========================================================

    structured_source_hash = (
        build_profile_source_hash(
            profile_text=cleaned_profile_text,
            geography_1=geography_1,
            geography_2=geography_2,
            geography_3=geography_3,
            language=language,
            editorial_profile_text=None,
        )
    )

    # ========================================================
    # STRUCTURED IDEMPOTENCY
    # ========================================================

    if not force:

        current_profile = (
            get_current_ready_profile(
                user_id=user_id,
                source_hash=(
                    structured_source_hash
                ),
            )
        )

        if current_profile:

            return (
                {
                    "status":
                        "unchanged",

                    "profile_text":
                        current_profile.get(
                            "profile_text"
                        ),

                    "structured_profile":
                        current_profile.get(
                            "structured_profile"
                        ),

                    "source_hash":
                        structured_source_hash,

                    "warnings":
                        [],
                },
                None,
            )

    # ========================================================
    # STRUCTURED TRANSFORMATION
    # ========================================================

    mark_profile_structured_building(
        user_id=user_id,
    )

    (
        transformer_result,
        transformation_error,
    ) = transform_user_profile(
        profile_text=cleaned_profile_text,
        geography_1=geography_1,
        geography_2=geography_2,
        geography_3=geography_3,
        language=language,
        model=model,
        editorial_profile_text=None,
    )

    if (
        transformation_error
        or not transformer_result
    ):

        error = (
            transformation_error
            or (
                "La transformation du profil "
                "a échoué"
            )
        )

        record_profile_transformation_error(
            user_id=user_id,
            error=error,
        )

        return (
            None,
            error,
        )

    # ========================================================
    # SAVE VALIDATED RESULT
    # ========================================================

    try:

        save_validated_user_profile(
            user_id=user_id,
            geography_1=geography_1,
            geography_2=geography_2,
            geography_3=geography_3,
            profile_text=cleaned_profile_text,
            transformer_result=(
                transformer_result
            ),
        )

    except Exception as exc:

        error = (
            "Impossible d'enregistrer "
            f"le profil structuré : {exc}"
        )

        record_profile_transformation_error(
            user_id=user_id,
            error=error,
        )

        return (
            None,
            error,
        )

    return (
        {
            "status":
                "generated",

            "profile_text":
                cleaned_profile_text,

            "structured_profile":
                (
                    transformer_result
                    .structured_profile
                    .model_dump()
                ),

            "source_hash":
                (
                    transformer_result
                    .source_hash
                ),

            "schema_version":
                (
                    transformer_result
                    .schema_version
                ),

            "transformer_version":
                (
                    transformer_result
                    .transformer_version
                ),

            "warnings":
                (
                    transformer_result
                    .warnings
                ),
        },
        None,
    )


# ============================================================
# REGENERATE CURRENT PROFILE
# ============================================================

def regenerate_current_user_profile(
    user_id: str,
    language: str = "fr",
    model: Optional[str] = None,
) -> OrchestratorResult:

    current_profile = get_user_profile(
        user_id=user_id,
    )

    if not current_profile:

        return (
            None,
            "Profil utilisateur introuvable",
        )

    return generate_and_save_user_profile(
        user_id=user_id,
        profile_text=(
            current_profile.get(
                "profile_text"
            )
            or ""
        ),
        geography_1=current_profile.get(
            "geography_1"
        ),
        geography_2=current_profile.get(
            "geography_2"
        ),
        geography_3=current_profile.get(
            "geography_3"
        ),
        language=language,
        model=model,
        force=True,
    )
