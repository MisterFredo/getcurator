"use client";

import Link from "next/link";
import { api } from "@/lib/api";
import EditorialBulk from "@/components/admin/editorial/EditorialBulk";
import { useEffect, useRef, useState } from "react";
import {
  listDailyEditions, readDailyEdition, readDailyJob, refreshDailyJob, startDailyJob,
} from "@/lib/editorial";
import type { DailyJob, Edition, EditionSummary, Topic } from "@/lib/editorial";

const panel = "rounded-xl border border-slate-200 bg-white p-5";
const button = "rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:opacity-50";
const activeStatuses = new Set(["starting", "queued", "pending", "in_progress", "running"]);
const errorMessage = (error: unknown) => error instanceof Error ? error.message : "Une erreur est survenue.";

function yesterdayInParis() {
  const today = new Intl.DateTimeFormat("fr-CA", { timeZone: "Europe/Paris" }).format(new Date());
  const date = new Date(`${today}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() - 1);
  return date.toISOString().slice(0, 10);
}

const monthFormat = new Intl.DateTimeFormat("fr-FR", {
  month: "long", year: "numeric", timeZone: "UTC",
});

function safeSourceUrl(value?: string | null) {
  try {
    const url = new URL(value ?? "");
    return ["http:", "https:"].includes(url.protocol) ? url.href : undefined;
  } catch {
    return undefined;
  }
}

async function loadEditionsForDate(day: string): Promise<EditionSummary[]> {
  const items = new Map<string, EditionSummary>();
  let offset = 0;
  for (;;) {
    const response = await api.get(
      `/editorial/daily-editions?date=${encodeURIComponent(day)}&limit=100&offset=${offset}`,
    );
    if (!Array.isArray(response?.editions)) {
      throw new Error("Réponse invalide lors du chargement des éditions.");
    }
    const editions = response.editions as EditionSummary[];
    for (const item of editions) items.set(item.edition_id, item);
    if (editions.length < 100) return Array.from(items.values());
    offset += 100;
  }
}

function Calendar({ history, date, onSelect, selected, toggle, lastDay }: {
  history: EditionSummary[];
  date: string;
  onSelect: (day: string) => void;
  selected: string[];
  toggle: (day: string) => void;
  lastDay: string;
}) {
  const days = new Map<string, EditionSummary[]>();
  for (const item of history) {
    const editions = days.get(item.date) ?? [];
    editions.push(item);
    days.set(item.date, editions);
  }
  const monthKeys = new Set<string>();
  if (date) monthKeys.add(date.slice(0, 7));
  days.forEach((_, day) => monthKeys.add(day.slice(0, 7)));
  const months = Array.from(monthKeys).sort().reverse();

  return months.map(month => {
    const first = new Date(`${month}-01T00:00:00Z`);
    const offset = (first.getUTCDay() + 6) % 7;
    const length = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate();
    return (
      <section key={month} className="space-y-2">
        <h3 className="font-semibold capitalize">{monthFormat.format(first)}</h3>
        <div className="grid grid-cols-7 gap-1">
          {["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"].map(label =>
            <div key={label} className="text-center text-xs text-slate-600">{label}</div>
          )}
          {Array.from({ length: offset }, (_, index) => <div key={index} />)}
          {Array.from({ length }, (_, index) => {
            const day = `${month}-${String(index + 1).padStart(2, "0")}`;
            const count = days.get(day)?.length ?? 0;
            return (
              <div key={day} className="relative">
              <button type="button" aria-pressed={date === day}
                aria-label={`${day} · ${count} éditions chargées`}
                onClick={() => onSelect(day)}
                className={`flex w-full min-h-12 flex-col items-center rounded border py-1 text-sm ${count ? "bg-blue-50 font-semibold text-ratecard-blue" : "text-slate-500"} ${date === day ? "border-ratecard-blue" : "border-slate-200"}`}>
                {index + 1}
                {count > 0 && <span className="text-xs">{count} éd.</span>}
              </button>
              {lastDay && day <= lastDay && <input type="checkbox"
                className="absolute right-1 top-1"
                aria-label={`Inclure le ${day} dans le lot`}
                checked={selected.includes(day)} onChange={() => toggle(day)} />}
              </div>
            );
          })}
        </div>
      </section>
    );
  });
}

export default function EditorialPage() {
  const [date, setDate] = useState("");
  const [lastDay, setLastDay] = useState("");
  const [selectedDates, setSelectedDates] = useState<string[]>([]);
  const [job, setJob] = useState<DailyJob>();
  const [history, setHistory] = useState<EditionSummary[]>([]);
  const [pages, setPages] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [dayEditions, setDayEditions] = useState<{
    date: string; items: EditionSummary[]; loading: boolean; error: string;
  }>({ date: "", items: [], loading: false, error: "" });
  const [edition, setEdition] = useState<Edition>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const lock = useRef(false);
  const detailRequest = useRef(0);
  const pendingIds = useRef(new Map<string, string>());
  const active = activeStatuses.has(job?.status.toLowerCase() ?? "");

  useEffect(() => {
    const yesterday = yesterdayInParis();
    setLastDay(yesterday);
    setDate(yesterday);
    const id = new URLSearchParams(window.location.search).get("job");
    if (id) void readDailyJob(id).then(item => {
      setJob(item);
      if (item.date) setDate(item.date);
    }).catch(err => setError(errorMessage(err)));
  }, []);

  useEffect(() => {
    let stopped = false;
    setHistoryLoading(true);
    const offsets = Array.from({ length: pages }, (_, index) => index * 100);
    void Promise.all(offsets.map(listDailyEditions)).then(results => {
      if (stopped) return;
      const items = new Map<string, EditionSummary>();
      for (const page of results) {
        for (const item of page) items.set(item.edition_id, item);
      }
      setHistory(Array.from(items.values()));
      setHasMore(results[results.length - 1].length === 100);
    }).catch(err => {
      if (!stopped) setError(errorMessage(err));
    }).finally(() => {
      if (!stopped) setHistoryLoading(false);
    });
    return () => { stopped = true; };
  }, [pages, revision]);

  useEffect(() => {
    if (!date) return;
    let stopped = false;
    setDayEditions({ date, items: [], loading: true, error: "" });
    void loadEditionsForDate(date).then(items => {
      if (!stopped) setDayEditions({ date, items, loading: false, error: "" });
    }).catch(err => {
      if (!stopped) setDayEditions({ date, items: [], loading: false, error: errorMessage(err) });
    });
    return () => { stopped = true; };
  }, [date, revision]);

  useEffect(() => {
    if (!job?.job_id || !active || busy) return;
    const id = job.job_id;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const next = await refreshDailyJob(id);
        if (stopped) return;
        setJob(next);
        setRevision(value => value + 1);
        if (activeStatuses.has(next.status.toLowerCase())) timer = setTimeout(poll, 8000);
      } catch (err) {
        if (!stopped) setError(errorMessage(err));
      }
    }
    timer = setTimeout(poll, 8000);
    return () => { stopped = true; clearTimeout(timer); };
  }, [job?.job_id, active, busy]);

  async function act(action: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try { await action(); }
    catch (err) { setError(errorMessage(err)); }
    finally { lock.current = false; setBusy(false); }
  }

  async function generate() {
    const key = `editorial-pending:${date}`;
    let id = pendingIds.current.get(date);
    try { id ??= localStorage.getItem(key) ?? undefined; } catch { /* Storage is optional. */ }
    id ??= crypto.randomUUID();
    pendingIds.current.set(date, id);
    try { localStorage.setItem(key, id); } catch { /* Storage is optional. */ }
    const next = await startDailyJob(date, id);
    pendingIds.current.delete(date);
    try { localStorage.removeItem(key); } catch { /* Storage is optional. */ }
    const url = new URL(window.location.href);
    url.searchParams.set("job", next.job_id);
    window.history.replaceState(null, "", url);
    setJob(next);
    setRevision(value => value + 1);
  }

  function selectDate(day: string) {
    detailRequest.current++;
    setEdition(undefined);
    setDate(day);
  }

  async function openEdition(id: string) {
    const token = ++detailRequest.current;
    setEdition(undefined);
    setError("");
    try {
      const item = await readDailyEdition(id);
      if (token === detailRequest.current) setEdition(item);
    } catch (err) {
      if (token === detailRequest.current) setError(errorMessage(err));
    }
  }

  const articles = new Map(edition?.contents.map(item => [item.id_content, item]));
  const unassigned = edition?.unassigned_content_ids ?? [];
  const dayReady = dayEditions.date === date && !dayEditions.loading;
  const selectedEditions = dayEditions.date === date ? dayEditions.items : [];
  const calendarHistory = dayReady && !dayEditions.error
    ? [...history.filter(item => item.date !== date), ...selectedEditions]
    : history;

  function renderArticle(id: string) {
    const article = articles.get(id);
    const url = safeSourceUrl(article?.source_url);
    const title = article?.title?.trim() || article?.source_title?.trim() || "Contenu sans titre";
    return (
      <li key={id}>
        <Link href={`/admin/content/edit/${encodeURIComponent(id)}`}
          className="text-ratecard-blue underline" target="_blank" rel="noopener noreferrer">
          {title}
        </Link>
        {url && <a href={url} target="_blank" rel="noopener noreferrer"
          className="ml-2 text-ratecard-blue underline">Voir la source</a>}
      </li>
    );
  }

  function renderTopic(topic: Topic, rank: number) {
    return (
      <li key={rank} className="space-y-1 py-3">
        <h4 className="font-semibold">{rank + 1}. {topic.title}</h4>
        <p>{topic.summary}</p>
        {topic.relevance_reason && <p className="text-sm text-slate-600">{topic.relevance_reason}</p>}
        <details className="text-sm">
          <summary className="cursor-pointer">{topic.id_contents.length} contenus associés</summary>
          <ul className="list-disc pl-5">
            {topic.id_contents.map(renderArticle)}
          </ul>
        </details>
      </li>
    );
  }

  return (
    <div className="space-y-5 text-slate-900">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">Editorial</h1>
        <div className="flex gap-2"><Link href="/admin/editorial/opportunities" className={button}>Opportunités</Link><Link href="/admin/editorial/dossiers" className={button}>Dossiers</Link></div>
      </div>
      <section className={panel}>
        <div className="flex flex-wrap items-end gap-3">
          <label className="grid gap-1 text-sm">Date de l’édition
            <input type="date" className={button} value={date} disabled={busy} onChange={event => selectDate(event.target.value)} />
          </label>
          <button className="rounded-lg bg-ratecard-blue px-4 py-2 text-sm text-white disabled:opacity-50" disabled={busy || active || !date} onClick={() => void act(generate)}>
            Générer le Quotidien
          </button>
          {job && <button className={button} disabled={busy} onClick={() => void act(async () => {
            setJob(await refreshDailyJob(job.job_id));
            setRevision(value => value + 1);
          })}>Actualiser le suivi</button>}
        </div>
        {error && <p className="mt-3 text-sm text-red-700" role="alert">{error}</p>}
        {job && <div className="mt-4 text-sm">
          <p className="font-semibold">Génération · {job.status}</p>
          <ul>{job.universes.map(item => <li key={item.universe_id}>{item.universe_label} · {item.status}{item.error && ` · ${item.error}`}</li>)}</ul>
        </div>}
      </section>
      <section className={panel}>
        <h2 className="mb-3 font-semibold">Productions quotidiennes</h2>
        <div className="space-y-5">
          <EditorialBulk dates={selectedDates} onUpdate={() => setRevision(value => value + 1)} />
          <Calendar history={calendarHistory} date={date} onSelect={selectDate} selected={selectedDates}
            lastDay={lastDay} toggle={day => setSelectedDates(current =>
              current.includes(day) ? current.filter(item => item !== day) : [...current, day]
            )} />
          {selectedDates.length > 0 && <button className={button} onClick={() => setSelectedDates([])}>
            Effacer la sélection
          </button>}
          {historyLoading && <p role="status" className="text-sm">Chargement du calendrier…</p>}
          {hasMore && <button className={button} disabled={historyLoading}
            onClick={() => setPages(value => value + 1)}>Charger les éditions plus anciennes</button>}
        </div>
        {date && <div className="mt-5 border-t pt-4">
          <h3 className="mb-2 font-semibold">Éditions du {date}</h3>
          {!dayReady ? <p role="status" className="text-sm text-slate-600">Chargement des éditions du {date}…</p> :
            dayEditions.error ? <div role="alert" className="space-y-2 text-sm text-red-700">
              <p>{dayEditions.error}</p>
              <button type="button" className={button} onClick={() => setRevision(value => value + 1)}>Réessayer</button>
            </div> : selectedEditions.length > 0 ?
            <ul className="space-y-2">{selectedEditions.map(item => <li key={item.edition_id}>
              <button className={button} onClick={() => void openEdition(item.edition_id)}>{item.universe_label} · {item.content_count} contenus traités</button>
            </li>)}</ul> : <p className="text-sm text-slate-600">Aucune édition terminée pour cette date.</p>}
        </div>}
      </section>
      {edition && <>
        <section className={panel}>
          <h2 className="font-semibold">Relevé de pertinence · {edition.universe_label} · {edition.date}</h2>
          <p className="text-sm">{edition.content_count} contenus traités</p>
          {unassigned.length > 0 && <details className="mt-3 rounded border border-amber-200 bg-amber-50 p-3">
            <summary className="cursor-pointer font-medium">
              {unassigned.length} contenus à classer sur {edition.content_count}
            </summary>
            <ul className="mt-2 list-disc pl-5">{unassigned.map(renderArticle)}</ul>
          </details>}
          <ol className="divide-y">{edition.topics.slice(0, 3).map(renderTopic)}</ol>
          {edition.topics.length > 3 && <details>
            <summary className="cursor-pointer text-sm">Voir les {edition.topics.length - 3} autres sujets</summary>
            <ol className="divide-y">{edition.topics.slice(3).map((topic, index) => renderTopic(topic, index + 3))}</ol>
          </details>}
        </section>
        <section className={panel}>
          <h2 className="font-semibold">Aperçu public</h2>
          {edition.preview_blocked ? <p className="mt-2 text-sm text-amber-800">
            Aperçu suspendu. Des contenus restent à classer dans le relevé.
          </p> : (["a_retenir", "by_the_way"] as const).map(key => <div className="mt-4" key={key}>
            <h3 className="font-semibold">{key === "a_retenir" ? "À retenir" : "By the way"}</h3>
            {edition.preview[key].length === 0 ? <p className="text-sm text-slate-600">Aucun sujet sélectionné.</p> :
              <ul className="space-y-2">{edition.preview[key].map((topic, index) => <li key={index}><strong>{topic.title}</strong><p>{topic.summary}</p></li>)}</ul>}
          </div>)}
        </section>
      </>}
    </div>
  );
}
