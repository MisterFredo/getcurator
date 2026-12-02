"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import { deleteTouchEdition } from "@/lib/touch";
import type { TouchSavedReportSummary } from "@/types/touch";

/* The existing component now renders the unified reports list. */
type Edition = {
  archived_at?: string | null;
  edition_id: string;
  expert_id: string;
  period_start: string;
  period_end: string;
  status: string;
  subject: string;
  output_language: string;
  report_id: string | null;
  error: string | null;
  selected_count: number;
  candidate_count?: number | null;
  proposed_count?: number | null;
};
type SavedReport = TouchSavedReportSummary & { report_type?: "MONTHLY" | "RESEARCH"; archived_at?: string | null; is_published?: boolean; published_at?: string | null; output_language?: string };
type Row = {
  key: string;
  type: "MONTHLY" | "STANDALONE";
  subject: string;
  expertId: string | null;
  period: string;
  status: string;
  reportId: string | null;
  edition: Edition | null;
  report: SavedReport | null;
};
type Props = {
  onOpenReport: (reportId: string) => Promise<void>;
  disabled?: boolean;
  refreshKey?: number;
  onChanged?: () => void;
};
const STATUS_LABELS: Record<string, string> = {
  BUILDING: "Preparing", TO_REVIEW: "To review", GENERATED: "Generated",
  ERROR: "Preparation failed", ARCHIVED: "Archived",
};

const REPORT_PAGE_SIZE = 100;

async function loadAllSavedReports(isActive: () => boolean): Promise<SavedReport[]> {
  const reportsById = new Map<string, SavedReport>();
  let offset = 0;
  while (isActive()) {
    const response = await api.get(
      `/touch/reports?archive=all&limit=${REPORT_PAGE_SIZE}&offset=${offset}`,
    );
    if (!isActive()) return [];
    const page: SavedReport[] = response.reports ?? [];
    const previousSize = reportsById.size;
    for (const report of page) reportsById.set(report.report_id, report);
    if (page.length < REPORT_PAGE_SIZE) return Array.from(reportsById.values());
    if (reportsById.size === previousSize) {
      throw new Error("Report pagination did not advance. Check the backend deployment and refresh.");
    }
    offset += page.length;
  }
  return [];
}

export default function TouchMonthlyEditionList({
  onOpenReport, disabled = false, refreshKey = 0, onChanged,
}: Props) {
  const [editions, setEditions] = useState<Edition[]>([]);
  const [reports, setReports] = useState<SavedReport[]>([]);
  const [expertNames, setExpertNames] = useState<Record<string, string>>({});
  const [expertFilter, setExpertFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("ACTIVE");
  const [periodFilter, setPeriodFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("STANDALONE");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [bulkProgress, setBulkProgress] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    async function load() {
      const results = await Promise.allSettled([
        api.get("/touch/editions?limit=200"),
        loadAllSavedReports(() => active),
        api.get("/user/admin/experts"),
        api.get("/digest/admin/subject-digests/recipients?audience=user"),
      ]);
      if (!active) return;
      // Commit both lists together: partial data cannot reliably deduplicate.
      if (results[0].status === "fulfilled" && results[1].status === "fulfilled") {
        setEditions(results[0].value.editions ?? []);
        setReports(results[1].value);
      } else {
        const failed = results.find(result => result.status === "rejected");
        setError(failed?.status === "rejected" && failed.reason instanceof Error
          ? failed.reason.message : "Unable to load reports and editions.");
      }
      {
        const names: Record<string, string> = {};
        const profiles = [
          ...(results[2].status === "fulfilled" ? results[2].value.experts ?? [] : []),
          ...(results[3].status === "fulfilled" ? results[3].value.recipients ?? [] : []),
        ];
        for (const expert of profiles) {
          const id = expert.ID_USER ?? expert.id_user ?? expert.user_id ?? expert.id;
          if (id) names[id] = expert.DISPLAY_NAME ?? expert.display_name ?? expert.NAME ?? expert.name ?? id;
        }
        setExpertNames(names);
      }
      setLoading(false);
    }
    void load();
    return () => { active = false; };
  }, [reload, refreshKey]);

  const rows = useMemo<Row[]>(() => {
    const reportsById = new Map(reports.map(report => [report.report_id, report]));
    // Deduplicate before filtering, using the actual relationship, never titles.
    const linkedIds = new Set(editions.map(edition => edition.report_id).filter(Boolean));
    const monthly: Row[] = editions.map(edition => {
      const report = edition.report_id ? reportsById.get(edition.report_id) ?? null : null;
      return {
        key: `edition:${edition.edition_id}`, type: "MONTHLY",
        subject: edition.subject, expertId: edition.expert_id,
        period: edition.period_start.slice(0, 7),
        status: edition.archived_at || report?.archived_at ? "ARCHIVED" : edition.status,
        reportId: edition.report_id, edition, report,
      };
    });
    const standalone: Row[] = reports.filter(report => !linkedIds.has(report.report_id)).map(report => ({
      key: `report:${report.report_id}`, type: report.report_type === "MONTHLY" ? "MONTHLY" : "STANDALONE",
      subject: report.subject, expertId: report.expert_id ?? null,
      period: report.period_start?.slice(0, 7) ?? "",
      status: report.archived_at ? "ARCHIVED" : "GENERATED",
      reportId: report.report_id, edition: null, report,
    }));
    return [...monthly, ...standalone].sort((a, b) =>
      b.period.localeCompare(a.period) || a.subject.localeCompare(b.subject) || a.key.localeCompare(b.key));
  }, [editions, reports]);
  const expertIds = useMemo(() => Array.from(new Set(rows.map(row => row.expertId)
    .filter((id): id is string => !!id))).sort((a, b) =>
      (expertNames[a] ?? a).localeCompare(expertNames[b] ?? b)), [rows, expertNames]);
  const periods = useMemo(() => Array.from(new Set(rows.map(row => row.period).filter(Boolean)))
    .sort((a, b) => b.localeCompare(a)), [rows]);
  const visible = useMemo(() => rows.filter(row =>
    (!expertFilter || (expertFilter === "NO_EXPERT" ? !row.expertId : row.expertId === expertFilter))
    && (!periodFilter || (periodFilter === "NO_PERIOD" ? !row.period : row.period === periodFilter))
    && (!typeFilter || row.type === typeFilter)
    && (!statusFilter || (statusFilter === "ACTIVE" ? row.status !== "ARCHIVED" : row.status === statusFilter))),
  [rows, expertFilter, periodFilter, typeFilter, statusFilter]);

  const publishable = visible.filter(row => row.reportId && row.report && row.status !== "ARCHIVED" && !row.report.is_published);
  const eligibleIds = new Set(rows.filter(row => row.reportId && row.report && row.status !== "ARCHIVED" && !row.report.is_published).map(row => row.reportId!));
  const selectedPublishable = Array.from(selectedIds).filter(id => eligibleIds.has(id));
  function toggleReport(id: string) {
    setSelectedIds(current => {const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next;});
  }
  async function publishSelected() {
    if (disabled || busyKey || loading || !selectedPublishable.length) return;
    const ids = [...selectedPublishable];
    if (!window.confirm(`Publish ${ids.length} selected reports in Knowledge? Signed-in users will be able to read them.`)) return;
    setBusyKey("bulk"); setError(null);
    const failures: string[] = [];
    let firstError = "";
    for (let index = 0; index < ids.length; index += 1) {
      const id = ids[index];
      setBulkProgress(`Publishing ${index + 1} / ${ids.length}…`);
      try {
        await api.post(`/touch/reports/${encodeURIComponent(id)}/publish`, {});
        setReports(current => current.map(report => report.report_id === id ? {...report, is_published: true} : report));
        setSelectedIds(current => {const next = new Set(current); next.delete(id); return next;});
      } catch (exception) {
        failures.push(id);
        if (!firstError) firstError = exception instanceof Error ? exception.message : "Unable to publish report.";
      }
    }
    setBusyKey(null); setBulkProgress(null);
    if (failures.length) setError(`${ids.length - failures.length} published; ${failures.length} failed and remain selected. ${firstError}`);
    if (!failures.length) onChanged?.();
  }

  function refreshAfterChange() {
    setReload(value => value + 1);
    onChanged?.();
  }
  async function manage(row: Row, action: "archive" | "restore" | "delete" | "reopen" | "reset" | "publish" | "unpublish") {
    if (disabled || busyKey || loading) return;
    if (action === "reset" && (!row.edition || row.edition.status === "BUILDING")) return;
    if (action === "delete" && !window.confirm(`Delete “${row.subject}”? This action cannot be undone.`
      + (row.edition ? " The selected corpus will be preserved for regeneration." : ""))) return;
    if (action === "reopen" && !window.confirm("Reopen the selected corpus? The current report will be kept in archives.")) return;
    if (action === "reset" && !window.confirm(`Reset “${row.subject}”? This will permanently delete the monthly corpus, all source selections and the linked report, if any. Previously archived reports will be preserved. Prepare this edition again to use the current expert profile.`)) return;
    if (action === "publish" && !window.confirm(`Publish “${row.subject}” in Knowledge? Signed-in users will be able to read this saved report.`)) return;
    setBusyKey(row.key);
    setError(null);
    try {
      if (action === "reset" && row.edition) {
        await deleteTouchEdition(row.edition.edition_id);
      } else if (action === "reopen" && row.edition) {
        await api.post(`/touch/editions/${encodeURIComponent(row.edition.edition_id)}/reopen`, {});
        window.location.assign(`/admin/survey/research?edition_id=${encodeURIComponent(row.edition.edition_id)}`);
        return;
      } else if (row.reportId) {
        const path = `/touch/reports/${encodeURIComponent(row.reportId)}`;
        if (action === "delete") await api.delete(path);
        else await api.post(`${path}/${action}`, {});
      } else {
        throw new Error("This entry has no saved report.");
      }
      refreshAfterChange();
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : "Unable to update report.");
    } finally {
      setBusyKey(null);
    }
  }
  const interactionsDisabled = disabled || busyKey !== null || loading;
  const selectClass = "rounded-lg border px-3 py-2 text-sm";
  const buttonClass = "rounded-lg border px-3 py-2 text-sm disabled:cursor-not-allowed disabled:opacity-50";

  return (
    <section className="space-y-4 rounded-xl border border-gray-200 bg-white p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-gray-900">Rapports de recherche et archives Touch</h2>
          <p className="mt-1 text-sm text-gray-500">Recherches par sujet. Les anciennes éditions mensuelles Touch restent accessibles via le filtre de type. Les nouveaux mensuels sont créés dans Monthly.</p>
        </div>
        <button type="button" disabled={interactionsDisabled} onClick={() => setReload(value => value + 1)} className={buttonClass}>Refresh</button>
      </div>
      <div className="flex flex-wrap gap-3">
        <select aria-label="Filter by status" value={statusFilter} onChange={event => setStatusFilter(event.target.value)} className={selectClass}>
          <option value="ACTIVE">All active statuses</option><option value="">All statuses, including archives</option>
          {Object.entries(STATUS_LABELS).map(([status, label]) => <option key={status} value={status}>{label}</option>)}
        </select>
        <select aria-label="Filter by profile" value={expertFilter} onChange={event => setExpertFilter(event.target.value)} className={selectClass}>
          <option value="">All profiles — Users and Experts</option><option value="NO_EXPERT">Without a profile</option>
          {expertIds.map(id => <option key={id} value={id}>{expertNames[id] ?? id}</option>)}
        </select>
        <select aria-label="Filter by period" value={periodFilter} onChange={event => setPeriodFilter(event.target.value)} className={selectClass}>
          <option value="">All periods</option><option value="NO_PERIOD">Without a period</option>
          {periods.map(period => <option key={period} value={period}>{period}</option>)}
        </select>
        <select aria-label="Filter by type" value={typeFilter} onChange={event => setTypeFilter(event.target.value)} className={selectClass}>
          <option value="">All types</option><option value="MONTHLY">Anciennes éditions mensuelles Touch</option><option value="STANDALONE">Recherches par sujet</option>
        </select>
      </div>
      <div className="flex flex-wrap items-center gap-3 rounded-lg bg-gray-50 p-3">
        <button type="button" disabled={interactionsDisabled || !publishable.length} className={buttonClass}
          onClick={() => setSelectedIds(current => new Set(Array.from(current).concat(publishable.map(row => row.reportId!))))}>Select publishable reports in this view ({publishable.length})</button>
        <button type="button" disabled={interactionsDisabled || !selectedIds.size} className={buttonClass} onClick={() => setSelectedIds(new Set())}>Clear selection</button>
        <button type="button" disabled={interactionsDisabled || !selectedPublishable.length} className={`${buttonClass} bg-ratecard-blue text-white`} onClick={() => void publishSelected()}>Publish selection ({selectedPublishable.length})</button>
        {bulkProgress && <span role="status" className="text-sm text-gray-600">{bulkProgress}</span>}
        <p className="w-full text-xs text-gray-500">Selection is kept across filters. Only saved, active reports awaiting publication can be selected.</p>
      </div>
      {loading && <p className="text-sm text-gray-500">Loading reports and corpora…</p>}
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {!loading && !error && <p className="text-xs text-gray-500">{visible.length} matching entries</p>}
      {!loading && !error && visible.length === 0 && <p className="text-sm text-gray-500">No matching reports or corpora.</p>}
      {!loading && visible.map(row => (
        <article key={row.key} className={`rounded-lg border p-4 ${row.type === "MONTHLY" ? "border-emerald-100 bg-emerald-50/30" : "border-blue-100 bg-blue-50/30"}`}>
          <div className="flex flex-wrap items-start justify-between gap-3">
            {row.reportId && row.report && row.status !== "ARCHIVED" && !row.report.is_published && <input type="checkbox"
              aria-label={`Select ${row.subject} for publication`} className="mt-1 h-4 w-4" disabled={interactionsDisabled}
              checked={selectedIds.has(row.reportId)} onChange={() => toggleReport(row.reportId!)} />}
            <div className="min-w-0 flex-1">
              <p className="text-xs font-medium text-gray-500">
                {row.type === "MONTHLY" ? "Ancienne édition mensuelle Touch" : "Recherche par sujet"}
                {row.expertId && ` · ${expertNames[row.expertId] ?? row.expertId}`}
                {row.period && ` · ${row.period}`}
              </p>
              <h3 className={`mt-1 font-semibold ${row.type === "MONTHLY" ? "text-emerald-900" : "text-blue-900"}`}>{row.subject}</h3>
              {row.report && row.report.subject !== row.subject && <p className="mt-1 text-sm text-gray-600">{row.report.subject}</p>}
              {!row.edition && row.report?.objective && <p className="mt-1 text-sm text-gray-600">{row.report.objective}</p>}
              <p className="mt-2 text-xs text-gray-600">
                {STATUS_LABELS[row.status] ?? row.status}
                {row.edition ? <>
                  {" · "}<span className={row.edition.proposed_count === 0 ? "font-semibold text-amber-700" : "font-semibold text-gray-900"}
                    title="Excludes dismissed sources and OUT_OF_SCOPE evaluations.">
                    {row.edition.proposed_count == null ? row.edition.status === "BUILDING" ? "Proposed corpus pending" : "Proposed corpus unavailable" : `${row.edition.proposed_count} contents proposed`}
                  </span>{` · ${row.edition.selected_count ?? 0} sources selected · ${row.edition.output_language.toUpperCase()}`}
                </> : row.report && ` · ${row.report.source_count} sources · ${(row.report.output_language ?? "").toUpperCase()}`}
              </p>
              {row.edition?.candidate_count != null && <p className="mt-1 text-xs text-gray-500">{row.edition.candidate_count} candidates retrieved before evaluation</p>}
              {row.report && <p className="mt-1 text-xs text-gray-500">{row.report.is_published ? "Published in Knowledge · " : "Not published · "}Saved {new Date(row.report.created_at).toLocaleDateString("en-GB")} · Version {row.report.version_number}</p>}
              {row.edition?.error && <p className="mt-2 text-sm text-red-700">{row.edition.error}</p>}
            </div>
            <div className="flex flex-wrap items-start gap-2">
              {row.edition?.status === "TO_REVIEW" && <Link
                href={`/admin/survey/research?edition_id=${encodeURIComponent(row.edition.edition_id)}`}
                aria-disabled={interactionsDisabled} onClick={event => { if (interactionsDisabled) event.preventDefault(); }}
                className={`rounded-lg bg-ratecard-blue px-3 py-2 text-sm text-white${interactionsDisabled ? " cursor-not-allowed opacity-50" : ""}`}>Review corpus</Link>}
              {row.edition?.status === "GENERATED" && <button type="button" disabled={interactionsDisabled} onClick={() => void manage(row, "reopen")} className={buttonClass}>Reopen corpus</button>}
              {row.reportId && <>
                <button type="button" disabled={interactionsDisabled} onClick={() => void onOpenReport(row.reportId!)} className={buttonClass}>Open report</button>
                {row.report && row.status !== "ARCHIVED" && <button type="button" disabled={interactionsDisabled}
                  onClick={() => void manage(row, row.report?.is_published ? "unpublish" : "publish")}
                  className={buttonClass}>{row.report.is_published ? "Unpublish" : "Publish"}</button>}
                <button type="button" disabled={interactionsDisabled} onClick={() => void manage(row, row.status === "ARCHIVED" ? "restore" : "archive")} className={buttonClass}>{row.status === "ARCHIVED" ? "Restore" : "Archive"}</button>
                <button type="button" disabled={interactionsDisabled} onClick={() => void manage(row, "delete")} className={`${buttonClass} border-red-200 text-red-700`}>Delete report</button>
              </>}
              {row.edition && <button type="button" disabled={interactionsDisabled || row.edition.status === "BUILDING"}
                onClick={() => void manage(row, "reset")}
                title={row.edition.status === "BUILDING" ? "Wait until preparation has finished." : "Delete the monthly corpus, source selections and linked report."}
                className={`${buttonClass} border-red-200 text-red-700 hover:bg-red-50`}>Reset corpus and report</button>}
              {busyKey === row.key && <span role="status" className="self-center text-xs text-gray-500">Updating…</span>}
            </div>
          </div>
        </article>
      ))}
      {!loading && editions.length >= 200 && <p className="text-xs text-amber-700">
        All saved reports have been loaded. Monthly corpora are limited to 200 recent editions; older monthly editions may not appear in this view.
      </p>}
    </section>
  );
}
