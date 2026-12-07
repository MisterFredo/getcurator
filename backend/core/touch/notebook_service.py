from typing import (
    Optional,
)

from core.touch.notebook_recipient_context import get_notebook_recipient_context

from core.expertise.content_service import (
    load_contents_by_ids,
)

from core.numbers.content_service import (
    get_validated_numbers_for_contents,
)

from core.touch.notebook_contribution_service import (
    build_contribution_notes,
)

from core.touch.notebook_models import (
    TouchNotebookOutcome,
    TouchNotebookRequest,
)

from core.touch.notebook_note_service import (
    deduplicate_notebook_notes,
)

from core.touch.notebook_numbers import (
    build_certified_numbers,
)

from core.touch.notebook_organization_service import (
    organize_notebook,
)

from core.touch.notebook_plan_service import (
    prepare_notebook,
    validate_executive_summary,
)

from core.touch.notebook_summary_service import (
    build_notebook_executive_summary,
)

from core.touch.notebook_report_service import (
    save_touch_report,
)

from core.touch.notebook_utils import (
    normalize_language,
    unique_ids,
)

from core.touch.notebook_cross_reading_service import (
    build_notebook_cross_readings,
)


# ============================================================
# CONFIGURATION
# ============================================================

DEFAULT_TOUCH_NOTEBOOK_ATTEMPTS = 2


# ============================================================
# NORMALIZE REQUEST
# ============================================================

def _normalize_request(
    request: TouchNotebookRequest,
) -> TouchNotebookRequest:

    content_ids = unique_ids(
        request.content_ids
    )

    if not content_ids and not request.document_references:

        raise ValueError(
            "Le corpus Touch est vide"
        )

    subject = (
        request.subject
        or ""
    ).strip()

    if not subject:

        raise ValueError(
            "Le sujet du notebook Touch "
            "est obligatoire"
        )

    objective = (
        request.objective
        or ""
    ).strip()

    language = normalize_language(
        request.output_language
    )

    # ========================================================
    # NORMALIZE REPORT DESIGN
    # ========================================================

    report_design = (
        request.report_design
    )

    normalized_axes = [

        axis.model_copy(

            update={

                "label":
                    axis.label.strip(),

                "objective":
                    axis.objective.strip(),

                "search_terms":
                    unique_ids(
                        [
                            term.strip()

                            for term
                            in axis.search_terms

                            if term.strip()
                        ]
                    ),

                "related_angles":
                    unique_ids(
                        [
                            angle.strip()

                            for angle
                            in axis.related_angles

                            if angle.strip()
                        ]
                    ),

            },

        )

        for axis in report_design.axes

        if (
            axis.label.strip()
            or axis.objective.strip()
            or axis.search_terms
            or axis.related_angles
        )

    ]

    normalized_report_design = (
        report_design.model_copy(

            update={

                "central_question":
                    (
                        report_design
                        .central_question
                        .strip()
                    ),

                "scope_summary":
                    (
                        report_design
                        .scope_summary
                        .strip()
                    ),

                "target_context":
                    (
                        report_design
                        .target_context
                        .strip()
                        or None
                    )
                    if report_design.target_context
                    else None,

                "geographies":
                    unique_ids(
                        [
                            geography.strip()

                            for geography
                            in report_design.geographies

                            if geography.strip()
                        ]
                    ),

                "axes":
                    normalized_axes,

                "assumptions":
                    unique_ids(
                        [
                            assumption.strip()

                            for assumption
                            in report_design.assumptions

                            if assumption.strip()
                        ]
                    ),

                "editorial_cautions":
                    unique_ids(
                        [
                            caution.strip()

                            for caution
                            in (
                                report_design
                                .editorial_cautions
                            )

                            if caution.strip()
                        ]
                    ),

                "missing_information":
                    unique_ids(
                        [
                            information.strip()

                            for information
                            in (
                                report_design
                                .missing_information
                            )

                            if information.strip()
                        ]
                    ),

            },

        )
    )

    # ========================================================
    # NORMALIZED REQUEST
    # ========================================================

    return request.model_copy(

        update={

            "subject":
                subject,

            "objective":
                objective,

            "content_ids":
                content_ids,

            "output_language":
                language,

            "report_design":
                normalized_report_design,

        },

    )


# ============================================================
# VALIDATE SELECTED CONTENTS
# ============================================================

def _validate_selected_contents(
    request: TouchNotebookRequest,
):

    if not request.content_ids:
        return []

    contents = load_contents_by_ids(
        content_ids=request.content_ids,
        language=request.output_language,
    )

    contents_by_id = {
        content.id: content
        for content in contents
    }

    missing_content_ids = [
        content_id
        for content_id in request.content_ids
        if content_id not in contents_by_id
    ]

    if missing_content_ids:
        raise ValueError(
            "Certains contenus Touch sont "
            "introuvables : "
            + ", ".join(
                missing_content_ids
            )
        )

    return [
        contents_by_id[content_id]
        for content_id in request.content_ids
    ]


# ============================================================
# LOAD CERTIFIED NUMBERS
# ============================================================

def _load_certified_numbers(
    request: TouchNotebookRequest,
):

    if not request.content_ids:
        return []

    numbers_by_content = (
        get_validated_numbers_for_contents(
            content_ids=request.content_ids,
        )
    )

    return build_certified_numbers(
        content_ids=request.content_ids,
        numbers_by_content=numbers_by_content,
    )

# ============================================================
# BUILD TOUCH NOTEBOOK
# ============================================================

def build_touch_notebook(
    request: TouchNotebookRequest,
    model: Optional[str] = None,
) -> TouchNotebookOutcome:

    try:

        normalized_request = (
            _normalize_request(
                request
            )
        )

        # Resolve once, before expensive generation; copied requests retain
        # this private server-side cache throughout organization and summary.
        get_notebook_recipient_context(normalized_request)

        print(
            "TOUCH_NOTEBOOK_REPORT_DESIGN",
            normalized_request.report_design.model_dump(
                mode="json",
            ),
        )

        # ====================================================
        # 1. VALIDATE SELECTED CORPUS
        # ====================================================

        selected_contents = (
            _validate_selected_contents(
                normalized_request
            )
        )

        # ====================================================
        # 2. LOAD CANONICAL CERTIFIED NUMBERS
        # ====================================================

        certified_numbers = (
            _load_certified_numbers(
                normalized_request
            )
        )

        # ====================================================
        # 3. BUILD NOTES FROM ORIGINAL CONTRIBUTIONS
        # ====================================================

        contribution_notes = (
            build_contribution_notes(
                request=normalized_request,
            )
        )

        # ====================================================
        # 4. DEDUPLICATE WITHOUT REWRITING
        # ====================================================

        deduplicated_notes = (
            deduplicate_notebook_notes(
                request=normalized_request,
                notes=contribution_notes,
                model=model,
                max_attempts=(
                    DEFAULT_TOUCH_NOTEBOOK_ATTEMPTS
                ),
            )
        )

        # ====================================================
        # 5. ORGANIZE DOCUMENTARY PLAN
        # ====================================================

        notebook = organize_notebook(
            request=normalized_request,
            notes=deduplicated_notes,
            certified_numbers=certified_numbers,
            model=model,
            max_attempts=(
                DEFAULT_TOUCH_NOTEBOOK_ATTEMPTS
            ),
        )

        # ====================================================
        # 6. REPAIR AND VALIDATE FINAL PLAN
        # ====================================================

        notebook = prepare_notebook(
            notebook=notebook,
            allowed_content_ids=set(
                normalized_request.content_ids
            ),
        )

        # ====================================================
        # 7. BUILD EVIDENCE-GROUNDED CROSS READINGS
        # ====================================================
        
        notebook = build_notebook_cross_readings(
        
            request=normalized_request,
        
            notebook=notebook,
        
            model=model,
        
            max_attempts=(
                DEFAULT_TOUCH_NOTEBOOK_ATTEMPTS
            ),
        
        )

        # ====================================================
        # 8. BUILD EVIDENCE-GROUNDED EXECUTIVE SUMMARY
        # ====================================================

        notebook = build_notebook_executive_summary(
            request=normalized_request,
            notebook=notebook,
            model=model,
            max_attempts=(
                DEFAULT_TOUCH_NOTEBOOK_ATTEMPTS
            ),
        )

        # ====================================================
        # 9. VALIDATE SUMMARY REFERENCES AND SOURCES
        # ====================================================

        validate_executive_summary(
            notebook=notebook,
            allowed_content_ids=set(
                normalized_request.content_ids
            ),
        )

        # ====================================================
        # 10. CREATE OR REPLACE SAVED REPORT
        # ====================================================

        if normalized_request.document_references:
            raise ValueError("Persistance PDF indisponible avant le lot 6A.3")

        report_id = save_touch_report(
            request=normalized_request,
            notebook=notebook,
            report_id=(
                normalized_request.report_id
            ),
        )

        return TouchNotebookOutcome(
            status="GENERATED",
            notebook=notebook,
            source_count=len(
                selected_contents
            ),
            report_id=report_id,
            error=None,
        )

    except Exception as exc:

        return TouchNotebookOutcome(
            status="GENERATION_FAILED",
            notebook=None,
            source_count=0,
            report_id=None,
            error=str(exc)[:2000],
        )
