"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { waitForTouchSearch, readPendingTouchSearch, clearPendingTouchSearch } from "@/lib/touch-search-jobs";
import type { PendingTouchSearch } from "@/lib/touch-search-jobs";

import type {
  TouchCandidateEvaluation,
  TouchConsolidation,
  TouchContentCandidate,
  TouchContentDecision,
  TouchConversationMessage,
  TouchEntityReference,
  TouchResearchBrief,
  TouchResearchInterpretation,
  TouchSearchResult,
} from "@/types/touch";

/* =========================================================
   TYPES
========================================================= */

export type TouchResearchRequest = {
  expertId?: string | null;

  query: string;

  outputLanguage?: string;

  periodStart?: string | null;
  periodEnd?: string | null;

  companies?: TouchEntityReference[];
  solutions?: TouchEntityReference[];
  topics?: TouchEntityReference[];

  preparedInterpretation?:
    TouchResearchInterpretation | null;
};


type SearchRecoveryContext = {
  request: TouchResearchRequest;
  conversationHistory: TouchConversationMessage[];
  selectedContentIds: string[];
  dismissedContentIds: string[];
  candidates: TouchContentCandidate[];
  evaluation: TouchCandidateEvaluation;
  interpretation: TouchResearchInterpretation | null;
  consolidation: TouchConsolidation | null;
  selectionInitialized: boolean;
};

export type UseTouchResearchResult = {
  loading: boolean;
  error: string | null;
  backendErrors: string[];

  interpretation:
    TouchResearchInterpretation | null;

  candidates: TouchContentCandidate[];

  decisions: TouchContentDecision[];

  decisionsByContentId: Map<
    string,
    TouchContentDecision
  >;

  consolidation:
    TouchConsolidation | null;

  conversationHistory:
    TouchConversationMessage[];

  selectedContentIds: string[];

  selectedCandidates:
    TouchContentCandidate[];

  dismissedContentIds: string[];

  restoreResearch: (
    search: TouchSearchResult,
    selectedIds: string[],
    dismissedIds: string[],
  ) => void;

  runSearch: (
    request: TouchResearchRequest
  ) => Promise<void>;

  toggleContent: (
    contentId: string
  ) => void;

  selectContent: (
    contentId: string
  ) => void;

  unselectContent: (
    contentId: string
  ) => void;

  dismissContent: (
    contentId: string
  ) => void;

  restoreContent: (
    contentId: string
  ) => void;

  applyScoreSelection: () => void;

  resetResearch: () => void;
};


/* =========================================================
   MERGE CANDIDATES
========================================================= */

function mergeCandidates(
  current: TouchContentCandidate[],
  incoming: TouchContentCandidate[],
): TouchContentCandidate[] {

  const candidatesById =
    new Map<
      string,
      TouchContentCandidate
    >();

  for (const candidate of current) {

    candidatesById.set(
      candidate.content_id,
      candidate,
    );

  }

  for (const candidate of incoming) {

    candidatesById.set(
      candidate.content_id,
      candidate,
    );

  }

  return Array.from(
    candidatesById.values(),
  );

}


/* =========================================================
   MERGE DECISIONS
========================================================= */

function mergeDecisions(
  current: TouchContentDecision[],
  incoming: TouchContentDecision[],
): TouchContentDecision[] {

  const decisionsById =
    new Map<
      string,
      TouchContentDecision
    >();

  for (const decision of current) {

    decisionsById.set(
      decision.content_id,
      decision,
    );

  }

  for (const decision of incoming) {

    decisionsById.set(
      decision.content_id,
      decision,
    );

  }

  return Array.from(
    decisionsById.values(),
  );

}


/* =========================================================
   HOOK
========================================================= */

export function useTouchResearch():
  UseTouchResearchResult {

  const [
    loading,
    setLoading,
  ] = useState(false);

  const [
    error,
    setError,
  ] = useState<string | null>(
    null,
  );

  const [
    backendErrors,
    setBackendErrors,
  ] = useState<string[]>([]);

  const [
    interpretation,
    setInterpretation,
  ] = useState<
    TouchResearchInterpretation | null
  >(null);

  const [
    candidates,
    setCandidates,
  ] = useState<
    TouchContentCandidate[]
  >([]);

  const [
    evaluation,
    setEvaluation,
  ] = useState<
    TouchCandidateEvaluation
  >({
    decisions: [],
  });

  const [
    consolidation,
    setConsolidation,
  ] = useState<
    TouchConsolidation | null
  >(null);

  const [
    conversationHistory,
    setConversationHistory,
  ] = useState<
    TouchConversationMessage[]
  >([]);

  const [
    selectedContentIds,
    setSelectedContentIds,
  ] = useState<string[]>([]);

  const [
    dismissedContentIds,
    setDismissedContentIds,
  ] = useState<string[]>([]);

  const selectionInitialized = useRef(false);
  const activeSearch = useRef<AbortController | null>(null);
  const resumeStarted = useRef(false);
  useEffect(() => () => { activeSearch.current?.abort(); activeSearch.current = null; resumeStarted.current = false; }, []);

  const restoreResearch = useCallback((
    search: TouchSearchResult,
    selectedIds: string[],
    dismissedIds: string[],
  ) => {
    selectionInitialized.current = true;
    setInterpretation(search.interpretation);
    setCandidates(search.candidates);
    setEvaluation(search.evaluation);
    setConsolidation(search.consolidation);
    setBackendErrors(search.errors ?? []);
    setConversationHistory([]);
    setSelectedContentIds([...selectedIds]);
    setDismissedContentIds([...dismissedIds]);
    setError(null);
  }, []);

  /* =======================================================
     DERIVED DECISIONS
  ======================================================= */

  const decisionsByContentId =
    useMemo(() => {

      return new Map(
        evaluation.decisions.map(
          decision => [
            decision.content_id,
            decision,
          ],
        ),
      );

    }, [
      evaluation.decisions,
    ]);

  /* =======================================================
     DERIVED SELECTED CONTENTS
  ======================================================= */

  const selectedCandidates =
    useMemo(() => {

      const selectedIds =
        new Set(
          selectedContentIds,
        );

      return candidates.filter(
        candidate =>
          selectedIds.has(
            candidate.content_id,
          ),
      );

    }, [
      candidates,
      selectedContentIds,
    ]);

  /* =======================================================
     RUN SEARCH
  ======================================================= */

  const runSearch =
    useCallback(
      async (
        request: TouchResearchRequest,
      ) => {

        const query =
          request.query.trim();

        if (!query || loading || activeSearch.current) {
          return;
        }

        let pending: PendingTouchSearch<SearchRecoveryContext> | null;
        try { pending = readPendingTouchSearch<SearchRecoveryContext>(); }
        catch (error) { setError(error instanceof Error ? error.message : "Suivi invalide"); return; }
        if (pending && pending.brief.query !== query) {
          setError("Une recherche précédente reste enregistrée. Rechargez la page pour reprendre son suivi.");
          return;
        }
        const base: SearchRecoveryContext = pending?.context ?? {
          request, conversationHistory, selectedContentIds, dismissedContentIds,
          candidates, evaluation, interpretation, consolidation,
          selectionInitialized: selectionInitialized.current,
        };
        if (pending) {
          setCandidates(base.candidates);
          setEvaluation(base.evaluation);
          setInterpretation(base.interpretation);
          setConsolidation(base.consolidation);
          setSelectedContentIds(base.selectedContentIds);
          setDismissedContentIds(base.dismissedContentIds);
          setConversationHistory(base.conversationHistory);
          selectionInitialized.current = base.selectionInitialized;
        }
        const controller = new AbortController();
        activeSearch.current = controller;
        setLoading(true);
        setError(null);
        setBackendErrors([]);

        const userMessage:
          TouchConversationMessage = {

            role: "user",

            content: query,

          };

        const nextConversationHistory = [

          ...base.conversationHistory,

          userMessage,

        ];

        const brief:
          TouchResearchBrief = pending?.brief ?? {

            query,

            expert_id:
              request.expertId ?? null,

            output_language:
              request.outputLanguage
              ?? "fr",

            period_start:
              request.periodStart
              ?? null,

            period_end:
              request.periodEnd
              ?? null,

            companies:
              request.companies
              ?? [],

            solutions:
              request.solutions
              ?? [],

            topics:
              request.topics
              ?? [],

            prepared_interpretation:
              request.preparedInterpretation
              ?? null,

            conversation_history:
              conversationHistory,

            selected_content_ids:
              selectedContentIds,

            dismissed_content_ids:
              dismissedContentIds,

            previously_proposed_content_ids:
              candidates.map(
                candidate =>
                  candidate.content_id,
              ),

          };

        try {

          const completed = await waitForTouchSearch(brief, base, controller.signal);
          if (controller.signal.aborted) return;
          const result = completed.search;

          if (!selectionInitialized.current) {
            const decisions = new Map(
              result.evaluation.decisions.map(decision => [
                decision.content_id,
                decision,
              ]),
            );
            const dismissed = new Set(base.dismissedContentIds);
            const defaultIds = result.candidates
              .filter(candidate => {
                const decision = decisions.get(candidate.content_id);
                return decision !== undefined
                  && decision.relevance !== "OUT_OF_SCOPE"
                  && decision.relevance_score >= 80
                  && !dismissed.has(candidate.content_id);
              })
              .map(candidate => candidate.content_id);
            selectionInitialized.current = true;
            setSelectedContentIds(Array.from(new Set(defaultIds)));
          }

          setInterpretation(
            result.interpretation,
          );

          setCandidates(
            current =>
              mergeCandidates(
                current,
                result.candidates,
              ),
          );

          setEvaluation(
            current => ({

              decisions:
                mergeDecisions(
                  current.decisions,
                  result
                    .evaluation
                    .decisions,
                ),

            }),
          );

          setConsolidation(
            result.consolidation,
          );

          setBackendErrors(
            result.errors,
          );

          const assistantMessage =
            result
              .interpretation
              .response_message
              .trim();

          if (assistantMessage) {

            nextConversationHistory.push({

              role: "assistant",

              content:
                assistantMessage,

            });

          }

          setConversationHistory(nextConversationHistory);
          clearPendingTouchSearch(completed.requestId);

        } catch (caughtError) {
          if (controller.signal.aborted) return;

          console.error(
            "Touch search error",
            caughtError,
          );

          setError(
            caughtError instanceof Error
              ? caughtError.message
              : (
                  "Unable to run Touch "
                  + "editorial research."
                ),
          );

        } finally {

          if (activeSearch.current === controller) {
            activeSearch.current = null;
            setLoading(false);
          }

        }

      },
      [
        candidates,
        evaluation,
        interpretation,
        consolidation,
        conversationHistory,
        dismissedContentIds,
        loading,
        selectedContentIds,
      ],
    );
  useEffect(() => {
    if (resumeStarted.current) return;
    resumeStarted.current = true;
    try {
      const pending = readPendingTouchSearch<SearchRecoveryContext>();
      if (pending) void runSearch(pending.context.request);
    } catch (error) {
      setError(error instanceof Error ? error.message : "Suivi de recherche indisponible.");
    }
  }, [runSearch]);



  /* =======================================================
     SELECT CONTENT
  ======================================================= */

  const selectContent =
    useCallback(
      (
        contentId: string,
      ) => {

        setSelectedContentIds(
          current => {

            if (
              current.includes(
                contentId,
              )
            ) {
              return current;
            }

            return [
              ...current,
              contentId,
            ];

          },
        );

        setDismissedContentIds(
          current =>
            current.filter(
              id => id !== contentId,
            ),
        );

      },
      [],
    );

  /* =======================================================
     UNSELECT CONTENT
  ======================================================= */

  const unselectContent =
    useCallback(
      (
        contentId: string,
      ) => {

        setSelectedContentIds(
          current =>
            current.filter(
              id => id !== contentId,
            ),
        );

      },
      [],
    );

  /* =======================================================
     TOGGLE CONTENT
  ======================================================= */

  const toggleContent =
    useCallback(
      (
        contentId: string,
      ) => {

        if (
          selectedContentIds.includes(
            contentId,
          )
        ) {

          unselectContent(
            contentId,
          );

          return;
        }

        selectContent(
          contentId,
        );

      },
      [
        selectedContentIds,
        selectContent,
        unselectContent,
      ],
    );

  /* =======================================================
     DISMISS CONTENT
  ======================================================= */

  const dismissContent =
    useCallback(
      (
        contentId: string,
      ) => {

        setSelectedContentIds(
          current =>
            current.filter(
              id => id !== contentId,
            ),
        );

        setDismissedContentIds(
          current => {

            if (
              current.includes(
                contentId,
              )
            ) {
              return current;
            }

            return [
              ...current,
              contentId,
            ];

          },
        );

      },
      [],
    );

  /* =======================================================
     RESTORE CONTENT
  ======================================================= */

  const restoreContent =
    useCallback(
      (
        contentId: string,
      ) => {

        setDismissedContentIds(
          current =>
            current.filter(
              id => id !== contentId,
            ),
        );

      },
      [],
    );

  /* =======================================================
     APPLY SCORE SELECTION TO ANY CORPUS
  ======================================================= */

  const applyScoreSelection = useCallback(() => {
    const dismissed = new Set(dismissedContentIds);
    const ids = candidates
      .filter(candidate => {
        const decision = decisionsByContentId.get(candidate.content_id);
        return decision !== undefined
          && decision.relevance !== "OUT_OF_SCOPE"
          && decision.relevance_score >= 80
          && !dismissed.has(candidate.content_id);
      })
      .map(candidate => candidate.content_id);

    selectionInitialized.current = true;
    setSelectedContentIds(Array.from(new Set(ids)));
  }, [candidates, decisionsByContentId, dismissedContentIds]);

  /* =======================================================
     RESET
  ======================================================= */

  const resetResearch =
    useCallback(
      () => {

        // Reset cannot discard an accepted/running request and hide its result.
        try {
          if (activeSearch.current || readPendingTouchSearch<SearchRecoveryContext>()) {
            setError("Une recherche reste enregistrée. Attendez son résultat ou rechargez pour reprendre le suivi.");
            return;
          }
        } catch (error) {
          setError(error instanceof Error ? error.message : "Suivi invalide");
          return;
        }
        selectionInitialized.current = false;
        setLoading(false);

        setError(null);

        setBackendErrors([]);

        setInterpretation(null);

        setCandidates([]);

        setEvaluation({
          decisions: [],
        });

        setConsolidation(null);

        setConversationHistory([]);

        setSelectedContentIds([]);

        setDismissedContentIds([]);

      },
      [],
    );

  return {

    loading,
    error,
    backendErrors,

    interpretation,

    candidates,

    decisions:
      evaluation.decisions,

    decisionsByContentId,

    consolidation,

    conversationHistory,

    selectedContentIds,

    selectedCandidates,

    dismissedContentIds,

    restoreResearch,

    runSearch,

    toggleContent,

    selectContent,

    unselectContent,

    dismissContent,

    restoreContent,

    applyScoreSelection,

    resetResearch,

  };

}
