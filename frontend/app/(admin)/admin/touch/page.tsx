"use client";

import {
  useEffect,
  useMemo,
  useState,
} from "react";

import {
  api,
} from "@/lib/api";

import Link from "next/link";

import {
  useTouchResearch,
} from "@/hooks/useTouchResearch";

import {
  useTouchGuidedResearch,
} from "@/hooks/useTouchGuidedResearch";

import TouchGuidedResearch from "@/components/admin/touch/TouchGuidedResearch";
import TouchResearchModeChoice from "@/components/admin/touch/TouchResearchModeChoice";
import TouchCandidateList from "@/components/admin/touch/TouchCandidateList";
import TouchExpertMonthlyActions from "@/components/admin/touch/TouchExpertMonthlyActions";
import TouchNotebookBuilder from "@/components/admin/touch/TouchNotebookBuilder";
import TouchOutputChoice from "@/components/admin/touch/TouchOutputChoice";
import TouchResearchCoverage from "@/components/admin/touch/TouchResearchCoverage";
import TouchResearchForm from "@/components/admin/touch/TouchResearchForm";
import TouchExpertProfileReminder from "@/components/admin/touch/TouchExpertProfileReminder";
import TouchSelectedCorpus from "@/components/admin/touch/TouchSelectedCorpus";
import TouchWorkflowSteps from "@/components/admin/touch/TouchWorkflowSteps";

import type {
  TouchWorkflowStep,
} from "@/components/admin/touch/TouchWorkflowSteps";

import type {
  SelectOption,
} from "@/components/ui/SearchableMultiSelect";

import type {
  TouchGuidedResolvedEntityGroups,
} from "@/components/admin/touch/TouchGuidedResearch";

import type {
  TouchBriefStructure,
  TouchContentCandidate,
  TouchSavedReport,
  TouchCorpusNotebook,
  TouchEntityReference,
  TouchEntityType,
  TouchGuidedResearchPlan,
  TouchNotebookReportDesign,
  TouchResearchInterpretation,
  TouchResearchMode,
  TouchSearchResult,
} from "@/types/touch";


/* =========================================================
   NORMALIZE OPTIONS
========================================================= */

function normalizeOptions(
  values: unknown,
  idFields: string[],
  labelFields: string[],
): SelectOption[] {

  if (!Array.isArray(values)) {
    return [];
  }

  const options:
    SelectOption[] = [];

  const seenIds =
    new Set<string>();

  for (const value of values) {

    if (
      !value
      || typeof value !== "object"
    ) {
      continue;
    }

    const record =
      value as Record<
        string,
        unknown
      >;

    let id = "";

    for (const field of idFields) {

      const candidate =
        record[field];

      if (
        typeof candidate === "string"
        && candidate.trim()
      ) {

        id = candidate.trim();
        break;

      }

    }

    let label = "";

    for (const field of labelFields) {

      const candidate =
        record[field];

      if (
        typeof candidate === "string"
        && candidate.trim()
      ) {

        label = candidate.trim();
        break;

      }

    }

    if (
      !id
      || !label
      || seenIds.has(id)
    ) {
      continue;
    }

    seenIds.add(
      id,
    );

    options.push({
      id,
      label,
    });

  }

  return options.sort(
    (
      left,
      right,
    ) =>
      left.label.localeCompare(
        right.label,
        undefined,
        {
          sensitivity: "base",
        },
      ),
  );

}


/* =========================================================
   BUILD ENTITY REFERENCES
========================================================= */

function buildEntityReferences(
  type: TouchEntityType,
  values: SelectOption[],
): TouchEntityReference[] {

  return values.map(
    value => ({

      entity_type:
        type,

      entity_id:
        value.id,

      entity_label:
        value.label,

    }),
  );

}


/* =========================================================
   BUILD PERIOD START
========================================================= */

function buildPeriodStart(
  value: string,
): string | null {

  if (!value) {
    return null;
  }

  return `${value}T00:00:00Z`;

}


/* =========================================================
   BUILD EXCLUSIVE PERIOD END
========================================================= */

function buildPeriodEnd(
  value: string,
): string | null {

  if (!value) {
    return null;
  }

  const date =
    new Date(
      `${value}T00:00:00Z`,
    );

  if (
    Number.isNaN(
      date.getTime(),
    )
  ) {
    return null;
  }

  date.setUTCDate(
    date.getUTCDate() + 1,
  );

  return date.toISOString();

}

/* =========================================================
   BUILD DEFAULT REPORT DESIGN
========================================================= */

function buildDefaultReportDesign():
  TouchNotebookReportDesign {

  return {
    report_archetype:
      "DOCUMENTARY_SYNTHESIS",

    organization_mode:
      "THEMATIC",

    time_granularity:
      "AUTO",

    research_type:
      null,

    central_question:
      "",

    scope_summary:
      "",

    target_context:
      null,

    period_start:
      null,

    period_end:
      null,

    geographies:
      [],

    axes:
      [],

    assumptions:
      [],

    editorial_cautions:
      [],

    missing_information:
      [],
  };

}

/* =========================================================
   BUILD INTERPRETED REPORT DESIGN
========================================================= */

function buildInterpretedReportDesign(
  interpretation:
    TouchResearchInterpretation,

  periodStart:
    string,

  periodEnd:
    string,
): TouchNotebookReportDesign {

  const reportArchetype:
    TouchNotebookReportDesign[
      "report_archetype"
    ] =

      interpretation.research_type
        === "COMPARATIVE"
        ? "COMPARATIVE_ANALYSIS"

        : interpretation.research_type
            === "CROSS_SECTOR"
          ? "CROSS_CONTEXT_ANALYSIS"

          : "DOCUMENTARY_SYNTHESIS";

  return {

    report_archetype:
      reportArchetype,

    organization_mode:
      interpretation.organization_mode,

    time_granularity:
      interpretation.time_granularity,

    research_type:
      interpretation.research_type,

    central_question:
      interpretation.central_question,

    scope_summary:
      interpretation.scope_summary,

    target_context:
      interpretation.target_context,

    period_start:
      buildPeriodStart(
        periodStart,
      ),

    period_end:
      buildPeriodEnd(
        periodEnd,
      ),

    geographies:
      [...interpretation.geographies],

    axes:
      interpretation.axes.map(
        axis => ({

          ...axis,

          search_terms:
            [...axis.search_terms],

        }),
      ),

    assumptions:
      [...interpretation.assumptions],

    editorial_cautions:
      [
        ...interpretation
          .editorial_cautions,
      ],

    missing_information:
      [
        ...interpretation
          .missing_information,
      ],

  };

}


/* =========================================================
   BUILD GUIDED REPORT DESIGN
========================================================= */

function buildGuidedReportDesign(
  plan: TouchGuidedResearchPlan,
): TouchNotebookReportDesign {

  let reportArchetype:
    TouchNotebookReportDesign[
      "report_archetype"
    ] = "DOCUMENTARY_SYNTHESIS";

  if (
    plan.research_type
    === "COMPARATIVE"
  ) {

    reportArchetype =
      "COMPARATIVE_ANALYSIS";

  } else if (
    plan.research_type
    === "CROSS_SECTOR"
  ) {

    reportArchetype =
      "CROSS_CONTEXT_ANALYSIS";

  }

  const organizationMode:
    TouchNotebookReportDesign[
      "organization_mode"
    ] = (
      plan.research_type
      === "EVOLUTION"
    )
      ? "CHRONOLOGICAL"
      : "THEMATIC";

  return {
    report_archetype:
      reportArchetype,

    organization_mode:
      organizationMode,

    time_granularity:
      "AUTO",

    research_type:
      plan.research_type,

    central_question:
      plan.central_question,

    scope_summary:
      plan.scope_summary,

    target_context:
      plan.target_context,

    period_start:
      plan.period_start,

    period_end:
      plan.period_end,

    geographies:
      [...plan.geographies],

    axes:
      plan.axes.map(
        axis => ({
          ...axis,

          search_terms:
            [...axis.search_terms],

          related_angles:
            [...axis.related_angles],
        }),
      ),

    assumptions:
      [...plan.assumptions],

    editorial_cautions:
      [...plan.editorial_cautions],

    missing_information:
      [...plan.missing_information],
  };

}


/* =========================================================
   PAGE
========================================================= */

export default function TouchPage() {

  /* =======================================================
     WORKFLOW
  ======================================================= */

  const [savedReport, setSavedReport] = useState<TouchSavedReport | null>(null);
  const [savedReportLoading, setSavedReportLoading] = useState(false);
  const [savedReportError, setSavedReportError] = useState<string | null>(null);

  const [
    currentStep,
    setCurrentStep,
  ] = useState<TouchWorkflowStep>(
    "RESEARCH",
  );

  const [
    researchMode,
    setResearchMode,
  ] = useState<
    TouchResearchMode | null
  >(null);

  const [
    notebook,
    setNotebook,
  ] = useState<TouchCorpusNotebook | null>(
    null,
  );

  const [
    reportId,
    setReportId,
  ] = useState<string | null>(
    null,
  );

  const [
    brief,
    setBrief,
  ] = useState<TouchBriefStructure | null>(
    null,
  );

  const [
    reportDesign,
    setReportDesign,
  ] = useState<
    TouchNotebookReportDesign
  >(
    () =>
      buildDefaultReportDesign(),
  );

  /* =======================================================
     FORM
  ======================================================= */

  const [editionId, setEditionId] = useState<string | null>(null);
  const [editionLoading, setEditionLoading] = useState(false);
  const [editionError, setEditionError] = useState<string | null>(null);
  const [corpusSaving, setCorpusSaving] = useState(false);
  const [corpusSaved, setCorpusSaved] = useState(false);

  const [
    selectedExpertId,
    setSelectedExpertId,
  ] = useState("");

  const [
    monthlyPreparationBusy,
    setMonthlyPreparationBusy,
  ] = useState(false);

  const [
    expertOptions,
    setExpertOptions,
  ] = useState<SelectOption[]>([]);

  const [
    expertsLoading,
    setExpertsLoading,
  ] = useState(true);

  const [
    expertsError,
    setExpertsError,
  ] = useState<string | null>(null);

  const [
    query,
    setQuery,
  ] = useState("");

  const [
    reportLanguage,
    setReportLanguage,
  ] = useState<"fr" | "en">(
    "fr",
  );

  const [
    periodStart,
    setPeriodStart,
  ] = useState("");

  const [
    periodEnd,
    setPeriodEnd,
  ] = useState("");

  const [
    selectedCompanies,
    setSelectedCompanies,
  ] = useState<SelectOption[]>([]);

  const [
    selectedSolutions,
    setSelectedSolutions,
  ] = useState<SelectOption[]>([]);

  const [
    selectedTopics,
    setSelectedTopics,
  ] = useState<SelectOption[]>([]);

  /* =======================================================
     LOOKUPS
  ======================================================= */

  const [
    companyOptions,
    setCompanyOptions,
  ] = useState<SelectOption[]>([]);

  const [
    solutionOptions,
    setSolutionOptions,
  ] = useState<SelectOption[]>([]);

  const [
    topicOptions,
    setTopicOptions,
  ] = useState<SelectOption[]>([]);

  const [
    lookupsLoading,
    setLookupsLoading,
  ] = useState(true);

  /* =======================================================
     RESEARCH
  ======================================================= */

  const {
    loading,
    error,
    backendErrors,

    interpretation,

    candidates,

    decisionsByContentId,

    consolidation,

    conversationHistory,

    selectedContentIds,
    selectedCandidates,

    dismissedContentIds,

    restoreResearch,

    runSearch,

    toggleContent,
    unselectContent,
    dismissContent,
    restoreContent,

    applyScoreSelection,
    resetResearch,
  } = useTouchResearch();

  const guidedResearch =
    useTouchGuidedResearch();
  
  const researchReady = Boolean(
    interpretation
    || conversationHistory.length > 0
    || candidates.length > 0,
  );
  
  const researchStarted =
    researchReady
    || guidedResearch.started;

  const corpusReady =
    selectedContentIds.length > 0;

  const notebookReady =
    notebook !== null;

  /* =======================================================
     RESTORE A MONTHLY EDITION
  ======================================================= */

  useEffect(() => {
    const requestedId = new URLSearchParams(window.location.search).get("edition_id");
    if (!requestedId) return;
    let active = true;
    setEditionLoading(true);
    async function loadEdition() {
      try {
        const response = await api.get(
          `/touch/editions/${encodeURIComponent(requestedId!)}`,
        );
        const edition: {
          edition_id: string;
          expert_id: string;
          subject: string;
          period_start: string;
          period_end: string;
          output_language: string;
          status: string;
          search: TouchSearchResult | null;
          selected_content_ids: string[];
          dismissed_content_ids: string[];
          report_id: string | null;
        } = response.edition;
        if (!active) return;
        if (!edition.search || edition.status !== "TO_REVIEW") {
          throw new Error("This edition does not have a corpus ready for review.");
        }
        setEditionId(edition.edition_id);
        setSelectedExpertId(edition.expert_id);
        setQuery(edition.subject);
        setReportLanguage(edition.output_language === "en" ? "en" : "fr");
        setPeriodStart(edition.period_start.slice(0, 10));
        setPeriodEnd(edition.period_end.slice(0, 10));
        setResearchMode("DIRECT");
        setReportId(edition.report_id);
        restoreResearch(
          edition.search,
          edition.selected_content_ids,
          edition.dismissed_content_ids,
        );
        setCurrentStep("CORPUS");
      } catch (exception) {
        if (active) setEditionError(
          exception instanceof Error ? exception.message : "Unable to open edition.",
        );
      } finally {
        if (active) setEditionLoading(false);
      }
    }
    void loadEdition();
    return () => { active = false; };
  }, [restoreResearch]);

  // Reopen the frozen report without reconstructing a search or running a LLM.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const id = params.get("report_id");
    if (!id || params.has("edition_id")) return;
    let active = true;
    setSavedReportLoading(true);
    api.get(`/touch/reports/${encodeURIComponent(id)}`).then(response => {
      if (!active) return;
      const report = response.report as TouchSavedReport;
      if (!report?.notebook || report.report_id !== id) throw new Error("Invalid saved report.");
      setSavedReport(report);
    }).catch(error => {
      if (active) setSavedReportError(error instanceof Error ? error.message : "Unable to open report.");
    }).finally(() => { if (active) setSavedReportLoading(false); });
    return () => { active = false; };
  }, []);

  async function saveEditionCorpus() {
    if (!editionId || corpusSaving) return;
    setCorpusSaving(true);
    setCorpusSaved(false);
    setEditionError(null);
    try {
      await api.put(
        `/touch/editions/${encodeURIComponent(editionId)}/corpus`,
        {
          selected_content_ids: selectedContentIds,
          dismissed_content_ids: dismissedContentIds,
        },
      );
      setCorpusSaved(true);
    } catch (exception) {
      setEditionError(
        exception instanceof Error ? exception.message : "Unable to save corpus.",
      );
    } finally {
      setCorpusSaving(false);
    }
  }

  useEffect(() => {
    setCorpusSaved(false);
  }, [selectedContentIds, dismissedContentIds]);

  /* =======================================================
     LOAD LOOKUPS
  ======================================================= */

  useEffect(() => {

    async function loadLookups() {

      try {

        setLookupsLoading(
          true,
        );

        const [
          companiesResponse,
          solutionsResponse,
          topicsResponse,
        ] = await Promise.all([

          api.get(
            "/company/list",
          ),

          api.get(
            "/solution/list",
          ),

          api.get(
            "/topic/list",
          ),

        ]);

        setCompanyOptions(
          normalizeOptions(

            companiesResponse
              .companies
              ?? [],

            [
              "id",
              "id_company",
              "ID_COMPANY",
            ],

            [
              "label",
              "name",
              "canonical_label",
              "NAME",
            ],

          ),
        );

        setSolutionOptions(
          normalizeOptions(

            solutionsResponse
              .solutions
              ?? [],

            [
              "id",
              "id_solution",
              "ID_SOLUTION",
            ],

            [
              "label",
              "name",
              "canonical_label",
              "NAME",
            ],

          ),
        );

        setTopicOptions(
          normalizeOptions(

            topicsResponse
              .topics
              ?? [],

            [
              "id",
              "id_topic",
              "ID_TOPIC",
            ],

            [
              "label",
              "name",
              "canonical_label",
              "NAME",
            ],

          ),
        );

      } catch (caughtError) {

        console.error(
          "Unable to load Touch lookups",
          caughtError,
        );

      } finally {

        setLookupsLoading(
          false,
        );

      }

    }

    loadLookups();

  }, []);

    /* =======================================================
     LOAD PROFILES — EXPERTS + USERS
  ======================================================= */

  useEffect(() => {
    let active = true;

    async function loadProfiles() {
      setExpertsLoading(true);
      setExpertsError(null);

      try {
        const [expertsResponse, usersResponse] = await Promise.all([
          api.get("/user/admin/experts"),
          api.get(
            "/digest/admin/subject-digests/recipients?audience=user",
          ),
        ]);

        if (!active) return;

        setExpertOptions(
          normalizeOptions(
            [
              ...(expertsResponse.experts ?? []),
              ...(usersResponse.recipients ?? []),
            ],
            ["ID_USER", "id_user", "user_id", "id"],
            [
              "DISPLAY_NAME",
              "display_name",
              "NAME",
              "name",
              "EMAIL",
              "email",
            ],
          ),
        );
      } catch (caughtError) {
        if (!active) return;

        setExpertsError(
          caughtError instanceof Error
            ? caughtError.message
            : "Unable to load profiles.",
        );
      } finally {
        if (active) setExpertsLoading(false);
      }
    }

    void loadProfiles();

    return () => {
      active = false;
    };
  }, []);

  /* =========================================================
     DIRECT RESEARCH REPORT DESIGN
  ========================================================= */
  
  useEffect(() => {
  
    if (
      researchMode !== "DIRECT"
      || !interpretation
    ) {
      return;
    }
  
    setReportDesign(
  
      buildInterpretedReportDesign(
  
        interpretation,
  
        periodStart,
  
        periodEnd,
  
      ),
  
    );
  
  }, [
    interpretation,
    periodEnd,
    periodStart,
    researchMode,
  ]);

  /* =======================================================
   RESEARCH MODE
  ======================================================= */
  
  function handleResearchModeChange(
    mode: TouchResearchMode,
  ) {
  
    if (
      loading
      || guidedResearch.loading
      || researchStarted
      || corpusReady
    ) {
      return;
    }
  
    setResearchMode(
      mode,
    );
  
  }

  /* =======================================================
     SEARCH
  ======================================================= */

  async function handleSearch() {

    const cleanedQuery =
      query.trim();
  
    const canRunDirectSearch =
      researchMode === "DIRECT"
      || (
        researchMode === "GUIDED"
        && researchReady
      );
  
    if (
      !canRunDirectSearch
      || !cleanedQuery
      || loading
    ) {
      return;
    }
  
    await runSearch({

      expertId:
        selectedExpertId || null,

      query:
        cleanedQuery,

      outputLanguage:
        reportLanguage,

      periodStart:
        buildPeriodStart(
          periodStart
        ),

      periodEnd:
        buildPeriodEnd(
          periodEnd
        ),

      companies:
        buildEntityReferences(
          "company",
          selectedCompanies,
        ),

      solutions:
        buildEntityReferences(
          "solution",
          selectedSolutions,
        ),

      topics:
        buildEntityReferences(
          "topic",
          selectedTopics,
        ),

    });

    setQuery("");

  }

  /* =======================================================
     EXECUTE GUIDED PLAN
  ======================================================= */
  
  async function handleValidateGuidedPlan(
    plan: TouchGuidedResearchPlan,
    entities: TouchGuidedResolvedEntityGroups,
  ) {
  
    if (
      loading
      || guidedResearch.loading
      || !plan.ready_for_search
    ) {
      return;
    }
    setReportDesign(
      buildGuidedReportDesign(
        plan,
      ),
    );
  
    const preparedInterpretation:
      TouchResearchInterpretation = {
    
        subject:
          plan.subject,
    
        objective:
          plan.objective,
    
        central_question:
          plan.central_question,
    
        research_type:
          plan.research_type,
    
        scope_summary:
          plan.scope_summary,
    
        target_context:
          plan.target_context,
    
        organization_mode:
          plan.research_type === "EVOLUTION"
            ? "CHRONOLOGICAL"
            : "THEMATIC",
    
        time_granularity:
          "AUTO",
    
        geographies:
          [...plan.geographies],
    
        axes:
          plan.axes.map(
            axis => ({
              ...axis,
              search_terms:
                [...axis.search_terms],
            }),
          ),
    
        assumptions:
          [...plan.assumptions],
    
        editorial_cautions:
          [...plan.editorial_cautions],
    
        missing_information:
          [...plan.missing_information],
    
        companies:
          entities.companies,
    
        solutions:
          entities.solutions,
    
        topics:
          entities.topics,
    
        search_terms:
          [...plan.search_terms],
    
        related_angles:
          [...plan.related_angles],
    
        response_message:
          reportLanguage === "fr"
            ? (
                "Le plan de recherche guidée validé "
                + "est utilisé pour constituer le corpus."
              )
            : (
                "The validated guided research plan "
                + "is being used to build the corpus."
              ),
    
      };
  
    setSelectedCompanies(
  
      entities.companies.map(
        entity => ({
  
          id:
            entity.entity_id,
  
          label:
            entity.entity_label,
  
        }),
      ),
  
    );
  
    setSelectedSolutions(
  
      entities.solutions.map(
        entity => ({
  
          id:
            entity.entity_id,
  
          label:
            entity.entity_label,
  
        }),
      ),
  
    );
  
    setSelectedTopics(
  
      entities.topics.map(
        entity => ({
  
          id:
            entity.entity_id,
  
          label:
            entity.entity_label,
  
        }),
      ),
  
    );
  
    await runSearch({

      expertId:
        selectedExpertId || null,
  
      query:
        plan.central_question
        || plan.subject,
  
      outputLanguage:
        reportLanguage,
  
      periodStart:
        plan.period_start
        ?? buildPeriodStart(
          periodStart,
        ),
  
      periodEnd:
        plan.period_end
        ?? buildPeriodEnd(
          periodEnd,
        ),
  
      companies:
        entities.companies,
  
      solutions:
        entities.solutions,
  
      topics:
        entities.topics,
  
      preparedInterpretation,
  
    });
  
    setQuery(
      "",
    );
  
  }

  /* =======================================================
     INVALIDATE GENERATED OUTPUTS
  ======================================================= */

  function invalidateGeneratedOutputs() {

    setNotebook(
      null,
    );

    setReportId(
      null,
    );

    setBrief(
      null,
    );

  }

  /* =======================================================
     CORPUS ACTIONS
  ======================================================= */

  function handleToggleContent(
    contentId: string,
  ) {

    toggleContent(
      contentId,
    );

    invalidateGeneratedOutputs();

  }


  function handleUnselectContent(
    contentId: string,
  ) {

    unselectContent(
      contentId,
    );

    invalidateGeneratedOutputs();

  }


  function handleDismissContent(
    contentId: string,
  ) {

    dismissContent(
      contentId,
    );

    invalidateGeneratedOutputs();

  }


  function handleRestoreContent(
    contentId: string,
  ) {

    restoreContent(
      contentId,
    );

  }

  /* =======================================================
     FOLLOW-UP
  ======================================================= */

  function handleFollowUp(
    followUp: string,
  ) {

    setQuery(
      followUp,
    );

    setCurrentStep(
      "RESEARCH",
    );

  }

  /* =======================================================
     RESET
  ======================================================= */

  function handleReset() {
    setEditionId(null);
    setEditionError(null);
    setCorpusSaved(false);
    window.history.replaceState(null, "", window.location.pathname);


    resetResearch();
  
    guidedResearch
      .resetGuidedResearch();
  
    setResearchMode(
      null,
    );

    setSelectedExpertId("");
  
    setQuery("");
  
    setPeriodStart("");
  
    setPeriodEnd("");
  
    setSelectedCompanies([]);
  
    setSelectedSolutions([]);
  
    setSelectedTopics([]);
  
    setNotebook(
      null,
    );
  
    setReportId(
      null,
    );
  
    setBrief(
      null,
    );

    setReportDesign(
      buildDefaultReportDesign(),
    );

    setCurrentStep(
      "RESEARCH",
    );
  
  }

  /* =======================================================
     RENDER
  ======================================================= */

  if (savedReportLoading || savedReportError) return (
    <div className="space-y-3">
      <Link href="/admin/touch/reports">Back to saved reports</Link>
      <p role={savedReportError ? "alert" : "status"}>{savedReportError || "Opening saved report…"}</p>
    </div>
  );
  if (savedReport) {
    const sources: TouchContentCandidate[] = savedReport.sources.flatMap(source => {
      if (!source.content_id) return [];
      return [{ content_id: source.content_id, title: source.title || source.original_title || source.content_id,
        excerpt: "", source_title: source.source_name || "", source_url: source.url || "",
        published_at: source.published_at, companies: [], solutions: [], topics: [], universes: [], concepts: [],
        selection_sources: [], matched_entities: [], matched_terms: [], matched_angles: [] }];
    });
    const evidence = savedReport.notebook.document_evidence || [];
    const documentCount = new Set(evidence.map(item => item.reference.document_id)).size;
    return <div className="space-y-6">
      <Link href="/admin/touch/reports">Back to saved reports</Link>
      <h1 className="text-xl font-semibold">{savedReport.subject}</h1>
      <p className="text-sm text-gray-600">V{savedReport.version_number} · {sources.length} articles · {documentCount} PDF · {evidence.length} documentary references</p>
      <p className="text-sm text-gray-600">Saved snapshot — no research or notebook regeneration.</p>
      <TouchOutputChoice reportId={savedReport.report_id} notebook={savedReport.notebook}
        sources={sources} outputLanguage={savedReport.output_language}
        periodStart={savedReport.period_start} periodEnd={savedReport.period_end}
        reportType={savedReport.report_type || "RESEARCH"}
        expertName={expertOptions.find(expert => expert.id === savedReport.expert_id)?.label}
        brief={brief} onBriefChange={setBrief} />
    </div>;
  }

  return (

    <div className="space-y-8">

      {/* ================================================= */}
      {/* HEADER */}
      {/* ================================================= */}

      <div>

        <h1
          className="
            text-3xl
            font-semibold
            text-gray-900
          "
        >
          GetCurator Touch
        </h1>

        <p className="mt-1 text-gray-500">
          Research a subject, build a reliable corpus
          and transform it into a structured evidence
          notebook.
        </p>

        <Link
          href="/admin/touch/reports"
          className="
            mt-3
            inline-block
            text-sm
            font-medium
            text-ratecard-blue
            hover:underline
          "
        >
          View saved reports
        </Link>

      </div>

      {/* ================================================= */}
      {editionLoading && (
        <p className="text-sm text-blue-700">Opening the saved corpus…</p>
      )}
      {editionError && (
        <p className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700">
          {editionError}
        </p>
      )}
      {editionId && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-200 bg-blue-50 p-4">
          <div>
            <p className="text-sm font-medium text-blue-900">Monthly edition — corpus review</p>
            <p className="mt-1 text-xs text-blue-700">
              Adjust the selection, save your choices, then continue to the plan and notebook.
            </p>
            {corpusSaved && <p className="mt-1 text-xs text-green-700">Corpus choices saved.</p>}
          </div>
          <button
            type="button"
            disabled={corpusSaving || loading}
            onClick={() => void saveEditionCorpus()}
            className="rounded-lg bg-ratecard-blue px-3 py-2 text-sm text-white disabled:opacity-50"
          >
            {corpusSaving ? "Saving…" : "Save corpus choices"}
          </button>
        </div>
      )}

      {/* WORKFLOW */}
      {/* ================================================= */}

      <TouchWorkflowSteps
        currentStep={currentStep}
        researchReady={researchReady}
        corpusReady={corpusReady}
        notebookReady={notebookReady}
        onStepChange={setCurrentStep}
      />

      {/* ================================================= */}
      {/* STEP 1 — RESEARCH */}
      {/* ================================================= */}

      {currentStep === "RESEARCH" && (

        <div className="space-y-6">
      
          <section className="rounded-xl border border-gray-200 bg-white p-4">
            <label
              htmlFor="touch-expert"
              className="block text-sm font-medium text-gray-900"
            >
              Expert profile (optional)
            </label>

            <p className="mt-1 text-xs text-gray-500">
              Use an expert’s expertise profile to guide the research,
              or choose an ad hoc request. Reset the research to change
              the expert after starting.
            </p>

            <select
              id="touch-expert"
              value={selectedExpertId}
              onChange={event => {
                if (monthlyPreparationBusy || loading || guidedResearch.loading || researchStarted || corpusReady) {
                  return;
                }
                setSelectedExpertId(event.target.value);
              }}
              disabled={
                expertsLoading
                || monthlyPreparationBusy
                || loading
                || guidedResearch.loading
                || researchStarted
                || corpusReady
              }
              className="mt-3 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900 disabled:opacity-50"
            >
              <option value="">Ad hoc request — no expert</option>
              {expertOptions.map(expert => (
                <option key={expert.id} value={expert.id}>
                  {expert.label}
                </option>
              ))}
            </select>

            {expertsLoading && (
              <p className="mt-2 text-xs text-gray-500">Loading experts…</p>
            )}

            {expertsError && (
              <p className="mt-2 text-sm text-red-700">
                Unable to load experts: {expertsError}
              </p>
            )}

            <TouchExpertMonthlyActions
              expertId={selectedExpertId || null}
              disabled={loading || guidedResearch.loading || expertsLoading}
              onBusyChange={setMonthlyPreparationBusy}
            />
          </section>

          <TouchResearchModeChoice
            value={researchMode}
            disabled={
              loading
              || guidedResearch.loading
              || researchStarted
              || corpusReady
            }
            onChange={
              handleResearchModeChange
            }
          />
      
          <div
            className="
              rounded-xl
              border
              border-gray-200
              bg-white
              p-4
            "
          >
            <label
              htmlFor="touch-report-language"
              className="
                block
                text-sm
                font-medium
                text-gray-900
              "
            >
              Report language
            </label>

            <p className="mt-1 text-xs text-gray-500">
              Choose before starting the research.
              Reset the research to change it later.
            </p>

            <select
              id="touch-report-language"
              value={reportLanguage}
              onChange={event => {
                setReportLanguage(
                  event.target.value as "fr" | "en",
                );
              }}
              disabled={
                loading
                || guidedResearch.loading
                || researchStarted
                || corpusReady
              }
              className="
                mt-3
                rounded-lg
                border
                border-gray-300
                bg-white
                px-3
                py-2
                text-sm
                text-gray-900
                disabled:opacity-50
              "
            >
              <option value="fr">
                Français
              </option>
            
              <option value="en">
                English
              </option>
            </select>

          </div>

          {(
            researchMode === "DIRECT"
            || (
              researchMode === "GUIDED"
              && researchReady
            )
          ) && (
          
            <TouchResearchForm
              query={query}
              onQueryChange={
                setQuery
              }
          
              companyOptions={
                companyOptions
              }
              solutionOptions={
                solutionOptions
              }
              topicOptions={
                topicOptions
              }
          
              selectedCompanies={
                selectedCompanies
              }
              selectedSolutions={
                selectedSolutions
              }
              selectedTopics={
                selectedTopics
              }
          
              onCompaniesChange={
                setSelectedCompanies
              }
              onSolutionsChange={
                setSelectedSolutions
              }
              onTopicsChange={
                setSelectedTopics
              }
          
              periodStart={
                periodStart
              }
              periodEnd={
                periodEnd
              }
          
              onPeriodStartChange={
                setPeriodStart
              }
              onPeriodEndChange={
                setPeriodEnd
              }
          
              loading={
                loading
              }
          
              hasResearch={
                conversationHistory.length > 0
              }
          
              onSubmit={
                handleSearch
              }
          
              onReset={
                handleReset
              }
            />
          
                    )}

                    {(
                      researchMode === "GUIDED"
                      && !researchReady
                    ) && (
          
                      <TouchGuidedResearch
                        key={selectedExpertId || "ad-hoc"}
                        expertId={selectedExpertId || null}
                        outputLanguage={
                          reportLanguage
                        }
                      
                        periodStart={
                          periodStart
                        }
                        periodEnd={
                          periodEnd
                        }
                      
                        onPeriodStartChange={
                          setPeriodStart
                        }
                        onPeriodEndChange={
                          setPeriodEnd
                        }
                      
                        companyOptions={
                          companyOptions
                        }
                        solutionOptions={
                          solutionOptions
                        }
                        topicOptions={
                          topicOptions
                        }
                      
                        selectedCompanies={
                          selectedCompanies
                        }
                        selectedSolutions={
                          selectedSolutions
                        }
                        selectedTopics={
                          selectedTopics
                        }
                      
                        onCompaniesChange={
                          setSelectedCompanies
                        }
                        onSolutionsChange={
                          setSelectedSolutions
                        }
                        onTopicsChange={
                          setSelectedTopics
                        }
                      
                        guided={
                          guidedResearch
                        }
                      
                        onValidatePlan={
                          handleValidateGuidedPlan
                        }
                      
                        validating={
                          loading
                        }
                      
                        onReset={
                          handleReset
                        }
                      />
          
                    )}

          {lookupsLoading && (

            <p className="text-sm text-gray-500">
              Loading companies, solutions and topics…
            </p>

          )}

          {interpretation && (

            <section
              className="
                rounded-xl
                border
                border-blue-100
                bg-blue-50
                px-5
                py-4
              "
            >

              <p
                className="
                  text-xs
                  font-medium
                  uppercase
                  tracking-wide
                  text-blue-600
                "
              >
                Research interpretation
              </p>

              <h2
                className="
                  mt-1
                  text-lg
                  font-semibold
                  text-gray-900
                "
              >
                {interpretation.subject}
              </h2>

              <p
                className="
                  mt-1
                  text-sm
                  leading-6
                  text-gray-700
                "
              >
                {
                  interpretation
                    .response_message
                }
              </p>

              {(
                interpretation
                  .search_terms
                  .length > 0
              ) && (

                <div
                  className="
                    mt-3
                    flex
                    flex-wrap
                    gap-2
                  "
                >

                  {
                    interpretation
                      .search_terms
                      .map(
                        term => (

                          <span
                            key={term}
                            className="
                              rounded-full
                              border
                              border-blue-200
                              bg-white
                              px-2.5
                              py-1
                              text-xs
                              text-blue-700
                            "
                          >
                            {term}
                          </span>

                        ),
                      )
                  }

                </div>

              )}

            </section>

          )}

          {error && (

            <div
              className="
                rounded-lg
                border
                border-red-200
                bg-red-50
                px-4
                py-3
                text-sm
                text-red-700
              "
            >
              {error}
            </div>

          )}

          {backendErrors.length > 0 && (

            <div
              className="
                rounded-lg
                border
                border-amber-200
                bg-amber-50
                px-4
                py-3
              "
            >

              <p
                className="
                  text-sm
                  font-medium
                  text-amber-800
                "
              >
                The research completed with warnings.
              </p>

              <ul
                className="
                  mt-2
                  space-y-1
                  text-sm
                  text-amber-700
                "
              >

                {backendErrors.map(
                  (
                    backendError,
                    index,
                  ) => (

                    <li
                      key={
                        `${backendError}-${index}`
                      }
                    >
                      {backendError}
                    </li>

                  ),
                )}

              </ul>

            </div>

          )}

          <TouchResearchCoverage
            consolidation={
              consolidation
            }
            onFollowUp={
              handleFollowUp
            }
          />

          {(
            researchReady
            && candidates.length > 0
          ) && (

            <div className="flex justify-end">

              <button
                type="button"
                onClick={() =>
                  setCurrentStep(
                    "CORPUS",
                  )
                }
                className="
                  rounded-lg
                  bg-ratecard-blue
                  px-4
                  py-2.5
                  text-sm
                  font-semibold
                  text-white
                "
              >
                Review proposed corpus
              </button>

            </div>

          )}

        </div>

      )}

      {/* ================================================= */}
      {/* STEP 2 — CORPUS */}
      {/* ================================================= */}

      {currentStep === "CORPUS" && (

        <div className="space-y-6">

          <div
            className="
              flex
              flex-wrap
              items-center
              justify-between
              gap-4
            "
          >

            <div>

              <h2 className="text-xl font-semibold text-gray-900">
                Editorial corpus
              </h2>

              <p className="mt-1 text-sm text-gray-500">
                New corpora preselect contents scoring 80 or above,
                excluding OUT_OF_SCOPE. Adjust the selection before saving.
              </p>

            </div>

            <button
              type="button"
              onClick={() =>
                setCurrentStep(
                  "RESEARCH",
                )
              }
              className="
                rounded-lg
                border
                border-gray-300
                bg-white
                px-4
                py-2
                text-sm
                font-medium
                text-gray-700
                hover:bg-gray-50
              "
            >
              Refine research
            </button>

          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={loading || corpusSaving || candidates.length === 0}
              onClick={() => {
                const confirmed = window.confirm(
                  "Replace the current selection with contents scoring 80 or above? "
                  + "OUT_OF_SCOPE and dismissed contents will remain unselected. "
                  + "You can adjust the selection afterwards."
                  + (editionId ? " Save corpus choices to keep this selection." : ""),
                );
                if (!confirmed) return;
                applyScoreSelection();
                setCorpusSaved(false);
                setNotebook(null);
                setBrief(null);
              }}
              className="rounded-lg border border-blue-200 bg-white px-4 py-2 text-sm font-medium text-ratecard-blue hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Apply selection ≥ 80
            </button>
            <p className="text-xs text-gray-500">
              Works with existing corpora. Replaces the selection without rebuilding the research.
            </p>
          </div>

          <div
            className="
              grid
              grid-cols-1
              gap-6
              xl:grid-cols-[minmax(0,1fr)_360px]
            "
          >

            <TouchCandidateList
              candidates={
                candidates
              }
              decisionsByContentId={
                decisionsByContentId
              }
              selectedContentIds={
                selectedContentIds
              }
              dismissedContentIds={
                dismissedContentIds
              }
              onToggleContent={
                handleToggleContent
              }
              onDismissContent={
                handleDismissContent
              }
              onRestoreContent={
                handleRestoreContent
              }
            />

            <aside className="min-w-0 flex flex-col gap-4 xl:sticky xl:top-6 xl:self-start xl:h-[calc(100dvh-3rem)]">
              {selectedExpertId && (
                <TouchExpertProfileReminder
                  expertId={selectedExpertId}
                  expertName={expertOptions.find(expert => expert.id === selectedExpertId)?.label}
                />
              )}
              <div className="min-h-0 flex-1">
            <TouchSelectedCorpus
              candidates={
                selectedCandidates
              }
              decisionsByContentId={
                decisionsByContentId
              }
              onRemove={
                handleUnselectContent
              }
              onValidate={() =>
                setCurrentStep(
                  "NOTEBOOK",
                )
              }
              validating={false}
            />
              </div>
            </aside>

          </div>

        </div>

      )}

      {/* ================================================= */}
      {/* STEP 3 — NOTEBOOK */}
      {/* ================================================= */}

      {currentStep === "NOTEBOOK" && (

        <TouchNotebookBuilder
          editionId={editionId}
          dismissedContentIds={dismissedContentIds}
          expertId={selectedExpertId || null}
          subject={
            interpretation?.subject
            ?? ""
          }
          objective={
            interpretation?.objective
            ?? ""
          }
          reportDesign={
            reportDesign
          }
          selectedContentIds={
            selectedContentIds
          }
          decisionsByContentId={
            decisionsByContentId
          }
          notebook={
            notebook
          }
          onNotebookChange={
            setNotebook
          }
          reportId={
            reportId
          }
          onReportIdChange={
            setReportId
          }
          onContinue={() =>
            setCurrentStep(
              "OUTPUT",
            )
          }
          outputLanguage={
            reportLanguage
          }
        />

      )}

      {/* ================================================= */}
      {/* STEP 4 — OUTPUT */}
      {/* ================================================= */}

      {(
        currentStep === "OUTPUT"
        && notebook
      ) && (

        <TouchOutputChoice
          reportId={reportId}
          reportType={editionId ? "MONTHLY" : "RESEARCH"}
          periodStart={reportDesign.period_start || periodStart}
          periodEnd={reportDesign.period_end || periodEnd}
          expertName={expertOptions.find(expert => expert.id === selectedExpertId)?.label}
          notebook={
            notebook
          }
          outputLanguage={
            reportLanguage
          }
          sources={
            selectedCandidates
          }
          brief={
            brief
          }
          onBriefChange={
            setBrief
          }
        />

      )}
    </div>

  );

}
