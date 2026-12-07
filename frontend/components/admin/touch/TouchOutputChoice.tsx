"use client";

import {
  useEffect,
  useState,
} from "react";

import {
  buildTouchBrief,
} from "@/lib/touch";

import type {
  TouchBriefStructure,
  TouchContentCandidate,
  TouchCorpusNotebook,
} from "@/types/touch";

import TouchBriefPreview from "@/components/admin/touch/TouchBriefPreview";
import TouchLlmPresentation from "@/components/admin/touch/TouchLlmPresentation";
import TouchPresentationPreview from "@/components/admin/touch/TouchPresentationPreview";
import TouchNotebookDocument from "@/components/admin/touch/TouchNotebookDocument";


/* =========================================================
   TYPES
========================================================= */

type TouchOutputMode =
  | "DOCUMENTARY"
  | "INTERPRETATION";


type Props = {
  reportId?: string | null;
  notebook: TouchCorpusNotebook;

  sources: TouchContentCandidate[];
  outputLanguage?: string;
  periodStart?: string | null;
  periodEnd?: string | null;
  expertName?: string | null;
  reportType?: "MONTHLY" | "RESEARCH";

  brief:
    TouchBriefStructure | null;

  onBriefChange: (
    brief: TouchBriefStructure | null
  ) => void;
};


/* =========================================================
   COMPONENT
========================================================= */

export default function TouchOutputChoice({
  reportId = null,
  notebook,
  sources,
  brief,
  onBriefChange,
  outputLanguage = "fr",
  periodStart,
  periodEnd,
  expertName,
  reportType = "RESEARCH",
}: Props) {

  const hasDocuments = (notebook.document_evidence || []).length > 0;
  const [presentationMode, setPresentationMode] = useState<"DIRECT" | "LLM">("LLM");
  const [format, setFormat] = useState<"REPORT" | "PRESENTATION">("REPORT");

  const [
    mode,
    setMode,
  ] = useState<TouchOutputMode>(
    "DOCUMENTARY",
  );

  const [
    editorialInstruction,
    setEditorialInstruction,
  ] = useState("");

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

  /* =======================================================
     INVALIDATE INTERPRETATION
  ======================================================= */

  useEffect(() => {

    if (hasDocuments) setMode("DOCUMENTARY");
    onBriefChange(
      null,
    );

    setError(
      null,
    );

  }, [
    notebook,
    hasDocuments,
    onBriefChange,
  ]);

  /* =======================================================
     GENERATE INTERPRETATION
  ======================================================= */

  async function handleGenerateInterpretation() {

    if (loading || hasDocuments) {
      return;
    }

    try {

      setLoading(
        true,
      );

      setError(
        null,
      );

      const outcome =
        await buildTouchBrief({

          notebook,

          requested_brief_type:
            "AUTO",

          editorial_instruction:
            editorialInstruction.trim(),

          output_language:
            outputLanguage,

        });

      if (
        outcome.status !== "GENERATED"
        || !outcome.brief
      ) {

        throw new Error(
          outcome.error
          || "Unable to create the interpretation.",
        );

      }

      onBriefChange(
        outcome.brief,
      );

    } catch (exception) {

      console.error(
        "Touch interpretation error",
        exception,
      );

      onBriefChange(
        null,
      );

      setError(

        exception instanceof Error

          ? exception.message

          : "Unable to create the interpretation.",

      );

    } finally {

      setLoading(
        false,
      );

    }

  }

  /* =======================================================
     PRINT
  ======================================================= */

  function handlePrint() {

    const datePart = (value?: string | null): string => {
      if (!value) return "";
      const date = new Date(value);
      return Number.isNaN(date.getTime()) ? "" : date.toISOString().slice(0, 10);
    };
    const start = datePart(periodStart);
    let end = datePart(periodEnd);
    // An exclusive midnight boundary belongs to the preceding day.
    if (start && periodEnd && end > start) {
      const endDate = new Date(periodEnd);
      if (endDate.getUTCHours() === 0 && endDate.getUTCMinutes() === 0
        && endDate.getUTCSeconds() === 0 && endDate.getUTCMilliseconds() === 0) {
        end = new Date(endDate.getTime() - 1).toISOString().slice(0, 10);
      }
    }
    const periodName = start && end
      ? start.slice(0, 7) === end.slice(0, 7)
        ? start.slice(0, 7)
        : `${start}_to_${end}`
      : start || end || "undated";
    const safeSubject = ((reportType === "MONTHLY" ? expertName?.trim() : null) || notebook.subject || "Report")
      .normalize("NFD").replace(/[\u0300-\u036f]/g, "")
      .replace(/[^a-zA-Z0-9-]+/g, "-").replace(/^-+|-+$/g, "") || "Report";
    const filename = `GetCurator_${safeSubject}_${periodName}_${outputLanguage.toUpperCase()}_${mode === "DOCUMENTARY" ? "Report" : "Interpretation"}`;
    const previousTitle = document.title;
    const restoreTitle = () => {
      document.title = previousTitle;
      window.removeEventListener("afterprint", restoreTitle);
    };
    window.addEventListener("afterprint", restoreTitle);
    document.title = filename;
    try {
      window.print();
    } catch (exception) {
      restoreTitle();
      throw exception;
    }

  }

  /* =======================================================
     RENDER
  ======================================================= */

  return (

    <section className="space-y-6">

      {/* ================================================= */}
      {/* OUTPUT MODE */}
      {/* ================================================= */}

      <div>

        <h2 className="text-xl font-semibold text-gray-900">
          Choose the output
        </h2>

        <p className="mt-1 text-sm text-gray-500">
          Use the consolidated notebook directly or ask
          GetCurator to provide an assisted interpretation.
        </p>

      </div>

      <div
        className="
          grid
          gap-4
          lg:grid-cols-2
        "
      >

        {/* ================================================= */}
        {/* DOCUMENTARY */}
        {/* ================================================= */}

        <button
          type="button"
          onClick={() =>
            setMode(
              "DOCUMENTARY",
            )
          }
          className={`
            rounded-xl
            border
            p-5
            text-left
            transition
            ${
              mode === "DOCUMENTARY"
                ? (
                    "border-ratecard-blue "
                    + "bg-blue-50 "
                    + "ring-1 "
                    + "ring-ratecard-blue"
                  )
                : (
                    "border-gray-200 "
                    + "bg-white "
                    + "hover:bg-gray-50"
                  )
            }
          `}
        >

          <div
            className="
              flex
              items-start
              justify-between
              gap-4
            "
          >

            <div>

              <h3 className="font-semibold text-gray-900">
                Organised notes
              </h3>

              <p
                className="
                  mt-2
                  text-sm
                  leading-6
                  text-gray-600
                "
              >
                Present the consolidated facts,
                mechanisms, numbers, chronology,
                uncertainties and sources without adding
                an interpretation.
              </p>

            </div>

            <span
              className={`
                flex
                h-5
                w-5
                shrink-0
                items-center
                justify-center
                rounded-full
                border
                ${
                  mode === "DOCUMENTARY"
                    ? (
                        "border-ratecard-blue "
                        + "bg-ratecard-blue"
                      )
                    : "border-gray-300"
                }
              `}
            >

              {mode === "DOCUMENTARY" && (

                <span
                  className="
                    h-2
                    w-2
                    rounded-full
                    bg-white
                  "
                />

              )}

            </span>

          </div>

          <div
            className="
              mt-4
              flex
              flex-wrap
              gap-2
            "
          >

            <span
              className="
                rounded-full
                bg-white
                px-2.5
                py-1
                text-xs
                text-gray-600
              "
            >
              Source-based
            </span>

            <span
              className="
                rounded-full
                bg-white
                px-2.5
                py-1
                text-xs
                text-gray-600
              "
            >
              No added interpretation
            </span>

          </div>

        </button>

        {/* ================================================= */}
        {/* INTERPRETATION */}
        {/* ================================================= */}

        <button
          type="button"
          disabled={hasDocuments}
          onClick={() =>
            setMode(
              "INTERPRETATION",
            )
          }
          className={`
            rounded-xl
            border
            p-5
            text-left
            transition
            ${
              mode === "INTERPRETATION"
                ? (
                    "border-violet-500 "
                    + "bg-violet-50 "
                    + "ring-1 "
                    + "ring-violet-500"
                  )
                : (
                    "border-gray-200 "
                    + "bg-white "
                    + "hover:bg-gray-50"
                  )
            }
          `}
        >

          <div
            className="
              flex
              items-start
              justify-between
              gap-4
            "
          >

            <div>

              <h3 className="font-semibold text-gray-900">
                Assisted interpretation
              </h3>

              <p
                className="
                  mt-2
                  text-sm
                  leading-6
                  text-gray-600
                "
              >
                Ask GetCurator to select, connect and
                organise the notebook notes around a
                central reading.
              </p>

            </div>

            <span
              className={`
                flex
                h-5
                w-5
                shrink-0
                items-center
                justify-center
                rounded-full
                border
                ${
                  mode === "INTERPRETATION"
                    ? (
                        "border-violet-600 "
                        + "bg-violet-600"
                      )
                    : "border-gray-300"
                }
              `}
            >

              {mode === "INTERPRETATION" && (

                <span
                  className="
                    h-2
                    w-2
                    rounded-full
                    bg-white
                  "
                />

              )}

            </span>

          </div>

          <div
            className="
              mt-4
              flex
              flex-wrap
              gap-2
            "
          >

            <span
              className="
                rounded-full
                bg-white
                px-2.5
                py-1
                text-xs
                text-gray-600
              "
            >
              AI-assisted
            </span>

            <span
              className="
                rounded-full
                bg-white
                px-2.5
                py-1
                text-xs
                text-gray-600
              "
            >
              Optional
            </span>

          </div>

        </button>

      </div>

      {/* ================================================= */}
      {/* OUTPUT TOOLBAR */}
      {/* ================================================= */}

      {(
        (mode === "DOCUMENTARY" && format === "REPORT")
        || (mode === "INTERPRETATION" && brief)
      ) && (

        <div
          className="
            touch-output-toolbar
            flex
            flex-wrap
            items-center
            justify-between
            gap-4
            rounded-xl
            border
            border-gray-200
            bg-white
            p-4
          "
        >

          <div>

            <p className="text-sm font-medium text-gray-900">
              Document preview
            </p>

            <p className="mt-1 text-xs text-gray-500">
              Print the current output or save it as a PDF.
            </p>

          </div>

          <button
            type="button"
            onClick={
              handlePrint
            }
            className="
              rounded-lg
              bg-gray-900
              px-4
              py-2
              text-sm
              font-semibold
              text-white
              transition
              hover:bg-gray-800
            "
          >
            Print / Save as PDF
          </button>

        </div>

      )}

      {/* ================================================= */}
      {/* DOCUMENTARY OUTPUT */}
      {/* ================================================= */}

      {mode === "DOCUMENTARY" && (

        <div className="space-y-4">

          <div
            className="
              touch-output-toolbar
              rounded-xl
              border
              border-blue-200
              bg-blue-50
              p-4
            "
          >

            <p className="text-sm font-medium text-blue-800">
              Documentary edition
            </p>

            <p className="mt-1 text-sm text-blue-700">
              The notebook is displayed without an
              additional interpretative layer.
            </p>

          </div>

          <div className="touch-output-toolbar flex flex-wrap gap-3" role="group" aria-label="Report format">
            <button type="button" aria-pressed={format === "REPORT"} onClick={() => setFormat("REPORT")}
              className={`rounded-lg border px-4 py-2 text-sm ${format === "REPORT" ? "bg-blue-50 border-blue-500" : "bg-white"}`}>Rapport / Report</button>
            <button type="button" aria-pressed={format === "PRESENTATION"} onClick={() => setFormat("PRESENTATION")}
              className={`rounded-lg border px-4 py-2 text-sm ${format === "PRESENTATION" ? "bg-blue-50 border-blue-500" : "bg-white"}`}>Présentation / Presentation</button>
          </div>
          {format === "PRESENTATION" && <div className="touch-output-toolbar flex flex-wrap gap-3" role="group" aria-label="Presentation mode">
            <button type="button" className="rounded-lg border px-4 py-2 text-sm" aria-pressed={presentationMode === "LLM"} onClick={() => setPresentationMode("LLM")}>Présentation éditorialisée</button>
            <button type="button" className="rounded-lg border px-4 py-2 text-sm" aria-pressed={presentationMode === "DIRECT"} onClick={() => setPresentationMode("DIRECT")}>Mise en page directe sans LLM</button>
          </div>}
          {format === "PRESENTATION" ? presentationMode === "LLM" ? <TouchLlmPresentation
            reportId={reportId} notebook={notebook} sources={sources} outputLanguage={outputLanguage}
            periodStart={periodStart} periodEnd={periodEnd} expertName={expertName} reportType={reportType}
          /> : <TouchPresentationPreview
            notebook={notebook} sources={sources} outputLanguage={outputLanguage}
            periodStart={periodStart} periodEnd={periodEnd} expertName={expertName} reportType={reportType}
          /> : <TouchNotebookDocument
            periodStart={periodStart}
            periodEnd={periodEnd}
            outputLanguage={outputLanguage}
            expertName={expertName}
            reportType={reportType}
            notebook={
              notebook
            }
            sources={
              sources
            }
          />}

        </div>

      )}

      {/* ================================================= */}
      {/* INTERPRETATION OUTPUT */}
      {/* ================================================= */}

      {hasDocuments && <p className="rounded border bg-amber-50 p-3 text-sm">{outputLanguage === "en" ? "Assisted interpretation is not yet validated for PDF evidence. Use the documentary report or presentation." : "L’interprétation assistée n’est pas encore validée pour les preuves PDF. Utilisez le rapport documentaire ou la présentation."}</p>}
      {mode === "INTERPRETATION" && !hasDocuments && (

        <div className="space-y-4">

          <div
            className="
              touch-output-toolbar
              rounded-xl
              border
              border-gray-200
              bg-white
              p-5
            "
          >

            <label
              htmlFor="touch-editorial-instruction"
              className="
                text-sm
                font-medium
                text-gray-800
              "
            >
              Optional editorial direction
            </label>

            <p className="mt-1 text-sm text-gray-500">
              Indicate a point to emphasise without changing
              the underlying notebook.
            </p>

            <textarea
              id="touch-editorial-instruction"
              value={
                editorialInstruction
              }
              onChange={event =>
                setEditorialInstruction(
                  event.target.value,
                )
              }
              rows={3}
              placeholder={
                "Example: emphasise the respective roles "
                + "of Amazon and OpenAI."
              }
              className="
                mt-3
                w-full
                rounded-lg
                border
                border-gray-300
                px-3
                py-2
                text-sm
                text-gray-900
                outline-none
                focus:border-violet-500
                focus:ring-1
                focus:ring-violet-500
              "
            />

            <div
              className="
                mt-4
                flex
                justify-end
              "
            >

              <button
                type="button"
                onClick={
                  handleGenerateInterpretation
                }
                disabled={
                  loading
                }
                className="
                  rounded-lg
                  bg-violet-600
                  px-4
                  py-2.5
                  text-sm
                  font-semibold
                  text-white
                  transition
                  hover:bg-violet-700
                  disabled:cursor-not-allowed
                  disabled:opacity-50
                "
              >
                {
                  loading
                    ? "Creating interpretation…"
                    : brief
                      ? "Rebuild interpretation"
                      : "Create interpretation"
                }
              </button>

            </div>

          </div>

          {error && (

            <div
              className="
                touch-output-toolbar
                rounded-xl
                border
                border-red-200
                bg-red-50
                p-4
              "
            >

              <p className="text-sm font-medium text-red-800">
                Interpretation failed
              </p>

              <p className="mt-1 text-sm text-red-700">
                {error}
              </p>

            </div>

          )}

          {brief && (

            <TouchBriefPreview
              brief={
                brief
              }
              notebook={
                notebook
              }
              sourceContentIds={
                sources.map(
                  source =>
                    source.content_id,
                )
              }
            />

          )}

        </div>

      )}

    </section>

  );

}
