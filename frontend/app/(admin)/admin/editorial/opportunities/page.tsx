"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

type MasterDossier = {id:string;title:string;status:string;merged_into_dossier_id?:string|null};
type DraftMaster = {title:string;description:string;angle:string};
type Destination = {dossier_id:string} | {new_dossier:DraftMaster};

type Decision = "PENDING" | "RETAINED" | "DEFERRED" | "DISMISSED";

type Dossier = {
  topic_id: string;
  decision_status: Decision;
  carried_forward?: boolean;
  title: string;
  status: "ready" | "watch" | "new";
  development: string;
  angle: string;
  evidence: string;
  missing: string;
  content_count: number;
  domain_count: number;
  weeks: { start: string; count: number }[];
  contents: { id: string; title: string; source_url?: string | null }[];
};

type Review = {
  previous_review_id?: string | null;
  previous_review_end?: string | null;
  id: string;
  start: string;
  end: string;
  weeks: number;
  edition_count: number;
  topic_count: number;
  days_without_editions: string[];
  dossiers: Dossier[];
};

type HistoryEntry = { id: string; start: string; end: string; created_at: string; dossier_count: number };
type Comparison = {
  changes: {
    title: string;
    kind: "new" | "updated" | "stable" | "merged";
    status: Dossier["status"];
    previous: { title: string; status: Dossier["status"]; match: string }[];
    added: { id: string; title: string; new_to_window: boolean }[];
    removed_from_dossier: number;
    development: string;
  }[];
  unmatched: {
    title: string;
    status: Dossier["status"];
    match: string;
    still_in_corpus: number;
    outside_current_corpus: number;
  }[];
};

const categories = [
  { id: "ready", label: "Prêts pour analyse" },
  { id: "watch", label: "À suivre" },
  { id: "new", label: "Nouveaux signaux" },
] as const;

const changeLabels = {
  new: "Nouvelle suggestion",
  updated: "Dossier mis à jour",
  stable: "Dossier stable",
  merged: "Regroupement proposé",
};

function statusLabel(status: Dossier["status"]) {
  return { ready: "Prêt pour analyse", watch: "À suivre", new: "Nouveau signal" }[status];
}

function sourceUrl(value?: string | null) {
  try {
    const url = new URL(value ?? "");
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : undefined;
  } catch {
    return undefined;
  }
}

const path = "/editorial/weekly-reviews";
const button = "rounded-lg border border-slate-300 px-3 py-2 text-sm disabled:opacity-50";
const primary = "rounded-lg bg-ratecard-blue px-4 py-2 text-sm text-white disabled:opacity-50";
const panel = "rounded-xl border border-slate-200 bg-white p-4";
const statusColors = { ready: "bg-emerald-50 text-emerald-800", watch: "bg-amber-50 text-amber-800", new: "bg-blue-50 text-blue-800" };
const message = (error: unknown) => error instanceof Error ? error.message : "Une erreur est survenue.";
function shift(day: string, n: number) {
  const d = new Date(day + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}
function lastSunday() {
  const parts = new Intl.DateTimeFormat("en-CA", {timeZone: "Europe/Paris", year: "numeric", month: "2-digit", day: "2-digit"}).formatToParts(new Date());
  const part = (type: string) => parts.find(p => p.type === type)?.value;
  const today = `${part("year")}-${part("month")}-${part("day")}`;
  return shift(today, -(new Date(today + "T00:00:00Z").getUTCDay() || 7));
}
function formatDay(day: string) {
  return new Intl.DateTimeFormat("fr-FR", {day:"numeric", month:"short", year:"numeric", timeZone:"UTC"}).format(new Date(day + "T00:00:00Z"));
}
function Bars({weeks}: {weeks: Dossier["weeks"]}) {
  const max = Math.max(1, ...weeks.map(w => w.count));
  return <div className="flex items-end gap-2" aria-label="Nombre de contenus par semaine">
    {weeks.map((w,i) => <div key={w.start} className="flex min-w-8 flex-1 flex-col items-center gap-1 text-xs">
      <span>{w.count}</span><div className="flex h-12 w-full items-end justify-center"><div className={`w-full max-w-12 rounded-t ${i === weeks.length-1 ? "bg-ratecard-blue" : "bg-slate-300"}`} style={{height: `${Math.max(3, w.count/max*100)}%`}} /></div>
      <span className="text-slate-500">{w.start.slice(8)}/{w.start.slice(5,7)}</span>
    </div>)}
  </div>;
}
export default function WeeklyReviewPage() {
  const [history,setHistory] = useState<HistoryEntry[]>([]);
  const [review,setReview] = useState<Review>();
  const [comparison,setComparison] = useState<Comparison>();
  const [comparisonError,setComparisonError] = useState("");
  const [busy,setBusy] = useState(true);
  const [error,setError] = useState("");
  const [notice,setNotice] = useState("");
  const [target,setTarget] = useState("");
  const [weekEnd,setWeekEnd] = useState("");
  const [availableFrom,setAvailableFrom] = useState("2026-10-26");
  const [filter,setFilter] = useState<"all"|Dossier["status"]>("all");
  const [decisionFilter,setDecisionFilter] = useState<Decision>("PENDING");
  const [search,setSearch] = useState("");
  const [selected,setSelected] = useState(0);
  const [offset,setOffset] = useState(0);
  const [hasMore,setHasMore] = useState(false);
  const lock = useRef(false);
  const request = useRef(0);
  function display(next: Review) {
    setReview(next); setDecisionFilter("PENDING"); setFilter("all"); setSearch("");
    const first = next.dossiers.findIndex(d => d.status === "ready");
    setSelected(first < 0 ? 0 : first);
  }
  async function loadHistory(pageOffset = 0) {
    const result = await api.get(`${path}?limit=50&offset=${pageOffset}`);
    const items = result.reviews as HistoryEntry[];
    setHistory(items); setOffset(pageOffset); setHasMore(items.length === 50);
    return items;
  }
  useEffect(() => {
    let active = true;
    const end = lastSunday(); setTarget(end); setWeekEnd(end);
    async function init() {
      try {
        const result = await api.get(`${path}?limit=50&offset=0`);
        if (!active) return;
        const items = result.reviews as HistoryEntry[];
        setHistory(items); setHasMore(items.length === 50);
        if (items[0]) {
          const next: Review = await api.get(`${path}/${encodeURIComponent(items[0].id)}`);
          if (active) display(next);
        }
      } catch (e) { if (active) setError(message(e)); }
      finally { if (active) setBusy(false); }
    }
    void init(); return () => {active = false;};
  }, []);
  useEffect(() => {
    const token = ++request.current;
    setComparison(undefined); setComparisonError("");
    if (!review?.previous_review_id) return;
    const params = new URLSearchParams({previous_id:review.previous_review_id,current_id:review.id});
    void api.get(`${path}/compare?${params}`).then(result => {
      if (request.current === token) setComparison(result as Comparison);
    }).catch(e => {if (request.current === token) setComparisonError(message(e));});
    return () => {request.current++;};
  }, [review?.id, review?.previous_review_id]);
  async function act(fn: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError(""); setNotice("");
    try {await fn();} catch(e) {setError(message(e));}
    finally {lock.current = false; setBusy(false);}
  }
  async function generate(end: string) {
    if (!end || !availableFrom || availableFrom > end || new Date(end+"T00:00:00Z").getUTCDay() !== 0 || new Date(availableFrom+"T00:00:00Z").getUTCDay() !== 1 || end > target) {
      setError("Choisis un dimanche terminé et un lundi de début de couverture antérieur."); return;
    }
    await act(async () => {
      const next: Review = await api.post(path,{week_end:end,available_from:availableFrom});
      display(next); setNotice("Revue enregistrée.");
      try {await loadHistory();} catch(e) {setError("Revue enregistrée, historique non actualisé : " + message(e));}
    });
  }
  const [retaining, setRetaining] = useState("");
  const [retainedDossier, setRetainedDossier] = useState("");
  async function decide(d: Dossier, status: Decision, destination?: Destination) {
    if (!review) return;
    const reason = status === "DEFERRED" ? window.prompt("Qu’est-ce qui manque pour reprendre cette opportunité ?", "") : undefined;
    if (reason === null) return;
    if (status === "DISMISSED" && !window.confirm("Écarter définitivement cette opportunité ?")) return;
    await act(async () => {
      const next: Review & {retained_dossier_id?: string} = await api.post(
        `${path}/${encodeURIComponent(review.id)}/topics/${encodeURIComponent(d.topic_id)}/decision`,
        {status, reason:reason?.trim().slice(0,2000), ...destination},
      );
      setReview(next);
      setRetaining("");
      setRetainedDossier(next.retained_dossier_id ?? "");
      setNotice(status === "RETAINED" ? "Opportunité rattachée." : "Décision enregistrée.");
    });
  }
  const latest = history[0];
  const rows = (review?.dossiers ?? []).map((d,index)=>({d,index})).filter(({d}) => (d.decision_status ?? "PENDING") === decisionFilter && (filter === "all" || d.status === filter) && `${d.title} ${d.angle} ${d.development}`.toLocaleLowerCase("fr").includes(search.toLocaleLowerCase("fr"))).sort((a,b)=>categories.findIndex(c=>c.id===a.d.status)-categories.findIndex(c=>c.id===b.d.status));
  const selectedIndex = rows.some(r=>r.index===selected) ? selected : rows[0]?.index;
  const dossier = selectedIndex === undefined ? undefined : review?.dossiers[selectedIndex];
  // The comparison endpoint emits changes in current dossier order.
  const change = selectedIndex === undefined ? undefined : comparison?.changes[selectedIndex];
  const windowStart = target && availableFrom ? (shift(target,-27)>availableFrom ? shift(target,-27):availableFrom) : "";
  return <div className="space-y-5 text-slate-900">
    <Link href="/admin/editorial" className="text-sm text-ratecard-blue underline">← Retour à Editorial</Link>
    <Link href="/admin/editorial/opportunities/monday" className="text-sm text-ratecard-blue underline">Ouvrir la file du lundi</Link>
    <Link href="/admin/editorial/dossiers" className="text-sm text-ratecard-blue underline">Ouvrir les dossiers permanents</Link>
    <header className="flex flex-wrap items-center justify-between gap-3"><div><h1 className="text-2xl font-semibold">Opportunités d’analyse</h1><p className="text-sm text-slate-500">Dossiers détectés sur quatre semaines glissantes</p></div><button className={button} disabled={busy} onClick={()=>void act(async()=>{const items=await loadHistory(); if(items[0]) display(await api.get(`${path}/${encodeURIComponent(items[0].id)}`));})}>Actualiser</button></header>
    {notice==="Opportunité rattachée."&&retainedDossier&&<Link className="text-sm text-ratecard-blue underline"
      href={`/admin/editorial/dossiers/${encodeURIComponent(retainedDossier)}`}>Ouvrir le dossier maître</Link>}
    <section className={panel}>
      <div className="flex flex-wrap items-center justify-between gap-3"><div><h2 className="font-semibold">Dernière semaine terminée {target && `· ${formatDay(target)}`}</h2><p className="text-sm text-slate-600">{windowStart && `Fenêtre prévue : ${formatDay(windowStart)} – ${formatDay(target)}. `}Générer après la fin du Cron Editorial.</p></div><button className={primary} disabled={busy||!target||!availableFrom} onClick={()=>void generate(target)}>{latest?.end===target && offset===0 ? "Régénérer la revue" : "Générer la revue"}</button></div>
      <details className="mt-3 text-sm"><summary className="cursor-pointer text-slate-600">Historique et paramètres avancés</summary><div className="mt-3 space-y-3 border-t pt-3">
        <div className="flex flex-wrap items-end gap-3"><label className="grid gap-1">Dimanche de clôture<input type="date" className={button} value={weekEnd} max={target} disabled={busy} onChange={e=>setWeekEnd(e.target.value)}/></label><label className="grid gap-1">Premier lundi couvert<input type="date" className={button} value={availableFrom} disabled={busy} onChange={e=>setAvailableFrom(e.target.value)}/></label><button className={button} disabled={busy} onClick={()=>void generate(weekEnd)}>Générer cette période</button></div>
        <div className="max-h-64 overflow-auto divide-y">{history.map(h=><button key={h.id} disabled={busy} className={`flex w-full justify-between gap-2 p-2 text-left ${review?.id===h.id?"bg-blue-50":"hover:bg-slate-50"}`} onClick={()=>void act(async()=>display(await api.get(`${path}/${encodeURIComponent(h.id)}`)))}><span>{formatDay(h.end)} · {h.dossier_count} dossiers</span><span className="text-xs text-slate-500">{h.created_at.slice(0,19)}</span></button>)}</div>
        <div className="flex gap-2"><button className={button} disabled={busy||!offset} onClick={()=>void act(async()=>{await loadHistory(Math.max(0,offset-50));})}>Plus récentes</button><button className={button} disabled={busy||!hasMore} onClick={()=>void act(async()=>{await loadHistory(offset+50);})}>Plus anciennes</button></div>
      </div></details>
    </section>
    {busy&&<p role="status" className="text-sm text-slate-600">Chargement ou génération en cours…</p>}{error&&<p role="alert" className="text-sm text-red-700">{error}</p>}{notice&&<p role="status" className="text-sm text-emerald-700">{notice}</p>}
    {!review&&!busy&&<p className={panel}>Aucune revue affichée. Génère une revue ou ouvre une revue enregistrée.</p>}
    {review&&<>
      <section className={panel}><h2 className="font-semibold">Revue du {formatDay(review.end)}</h2><p className="text-sm text-slate-600">{formatDay(review.start)} – {formatDay(review.end)} · {review.weeks}/4 semaines · {review.edition_count} Editorial · {review.topic_count} sujets candidats</p>{review.previous_review_end&&<p className="text-xs text-slate-500">Référence : {formatDay(review.previous_review_end)}</p>}{comparisonError&&<p className="text-xs text-amber-800">Comparaison indisponible : {comparisonError}</p>}{review.days_without_editions.length>0&&<details className="mt-2 text-sm text-amber-800"><summary>{review.days_without_editions.length} jours sans édition terminée</summary>{review.days_without_editions.join(", ")}</details>}</section>
      <div className="flex flex-wrap gap-2">{([['PENDING','À examiner'],['RETAINED','Retenus'],['DEFERRED','En attente'],['DISMISSED','Écartés']] as const).map(([id,label])=><button key={id} aria-pressed={decisionFilter===id} className={`${button} ${decisionFilter===id?"bg-blue-50 font-semibold":""}`} onClick={()=>setDecisionFilter(id)}>{label} · {review.dossiers.filter(d=>(d.decision_status??"PENDING")===id).length}</button>)}</div>
      <div className="grid grid-cols-3 gap-3">{categories.map(c=><button key={c.id} aria-pressed={filter===c.id} onClick={()=>setFilter(filter===c.id?"all":c.id)} className={`${panel} text-left ${filter===c.id?"ring-2 ring-ratecard-blue":""}`}><span className="block text-2xl font-semibold">{review.dossiers.filter(d=>d.status===c.id && (d.decision_status??"PENDING")===decisionFilter).length}</span><span className="text-sm">{c.label}</span></button>)}</div>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <section className={`${panel} space-y-3`}><input aria-label="Rechercher un dossier" placeholder="Rechercher un dossier…" className="w-full rounded-lg border px-3 py-2 text-sm" value={search} onChange={e=>setSearch(e.target.value)}/><div className="flex flex-wrap gap-1">{(["all","ready","watch","new"] as const).map(s=><button key={s} aria-pressed={filter===s} className={`${button} ${filter===s?"bg-slate-100 font-semibold":""}`} onClick={()=>setFilter(s)}>{s==="all"?"Tous":statusLabel(s)}</button>)}</div><p className="text-xs text-slate-500">{rows.length} dossiers</p><div className="divide-y">{rows.map(({d,index})=><button key={index} aria-pressed={selectedIndex===index} onClick={()=>setSelected(index)} className={`w-full rounded p-3 text-left ${selectedIndex===index?"bg-blue-50":"hover:bg-slate-50"}`}><div className="font-medium text-ratecard-blue">{d.title}</div><div className="mt-2 flex flex-wrap items-center gap-2 text-xs"><span className={`rounded px-2 py-1 ${statusColors[d.status]}`}>{statusLabel(d.status)}</span><span>{d.content_count} contenus</span>{comparison?.changes[index]&&<span className="text-slate-600">{changeLabels[comparison.changes[index].kind]}</span>}</div><div className="mt-2 flex items-center gap-1" aria-label="Contenus par semaine">{d.weeks.map(w=><span key={w.start} className="rounded bg-slate-100 px-2 py-1 text-xs" title={w.start}>{w.count}</span>)}</div></button>)}</div></section>
        <section className={`${panel} space-y-4 xl:sticky xl:top-4`}>{dossier?<><div><span className={`rounded px-2 py-1 text-xs ${statusColors[dossier.status]}`}>{statusLabel(dossier.status)}</span><h2 className="mt-2 text-xl font-semibold">{dossier.title}</h2><p className="text-sm text-slate-500">{dossier.content_count} contenus distincts · {dossier.domain_count} domaines visibles</p></div><div className="flex flex-wrap gap-2">{dossier.decision_status!=="RETAINED"&&<button className={button} disabled={busy} onClick={()=>setRetaining(`${review.id}:${dossier.topic_id}`)}>Retenir</button>}{dossier.decision_status!=="DEFERRED"&&<button className={button} disabled={busy}
          onClick={()=>void decide(dossier,"DEFERRED")}>Mettre de côté</button>}{dossier.decision_status!=="DISMISSED"&&<button className={button} disabled={busy} onClick={()=>void decide(dossier,"DISMISSED")}>Écarter définitivement</button>}{dossier.decision_status!=="PENDING"&&<button className={button} disabled={busy} onClick={()=>void decide(dossier,"PENDING")}>Restaurer</button>}</div>{retaining===`${review.id}:${dossier.topic_id}`&&<RetainOpportunity
          key={retaining} busy={busy} url={`${path}/${encodeURIComponent(review.id)}/topics/${encodeURIComponent(dossier.topic_id)}`}
          onCancel={()=>setRetaining("")} onConfirm={destination=>void decide(dossier,"RETAINED",destination)}/>}
          {dossier.carried_forward&&<p className="text-sm text-amber-800">Dossier conservé · enrichissement à confirmer</p>}<div className="rounded-lg bg-slate-50 p-3"><h3 className="text-sm font-semibold">Angle d’analyse proposé</h3><p className="mt-1">{dossier.angle||"Non renseigné"}</p></div><Bars weeks={dossier.weeks}/><div><h3 className="font-semibold">Cette semaine</h3><p className="text-sm">{dossier.development}</p></div>{change&&<details className="rounded border p-3 text-sm"><summary className="cursor-pointer font-medium">{changeLabels[change.kind]} · {change.added.length} contenus rattachés</summary><p className="mt-2">{change.removed_from_dossier} contenus retirés du dossier.</p>{change.previous.map((p,i)=><p key={i}>Avant : {p.title} · {statusLabel(p.status)}{p.match==="title"?" (titre seulement)":""}</p>)}<ul className="mt-2 space-y-1">{change.added.map(c=><li key={c.id}><Link className="underline" href={`/admin/content/edit/${encodeURIComponent(c.id)}`}>{c.title||"Ouvrir le contenu"}</Link> · {c.new_to_window?"Nouveau dans le corpus":"Déjà dans le corpus"}</li>)}</ul></details>}<div><h3 className="font-semibold">Matière disponible</h3><p className="text-sm">{dossier.evidence||"Non renseignée"}</p></div><div><h3 className="font-semibold">À vérifier</h3><p className="text-sm">{dossier.missing||"Non renseigné"}</p></div><details className="border-t pt-3 text-sm"><summary className="cursor-pointer font-semibold text-ratecard-blue">Voir les {dossier.contents.length} contenus associés</summary><ul className="mt-2 max-h-80 space-y-2 overflow-auto">{dossier.contents.map(c=><li key={c.id}><Link className="underline" target="_blank" rel="noopener noreferrer" href={`/admin/content/edit/${encodeURIComponent(c.id)}`}>{c.title||"Ouvrir le contenu"}</Link>{sourceUrl(c.source_url)&&<a className="ml-2 text-ratecard-blue underline" href={sourceUrl(c.source_url)} target="_blank" rel="noopener noreferrer">Source ↗</a>}</li>)}</ul></details></>:<p className="text-sm text-slate-500">Aucun dossier correspondant.</p>}</section>
      </div>
      {!!comparison?.unmatched.length&&<details className={panel}><summary className="cursor-pointer text-sm font-medium">{comparison.unmatched.length} anciens dossiers sans correspondance confirmée</summary><ul className="mt-2 space-y-2 text-sm">{comparison.unmatched.map((d,i)=><li key={i}>{d.title} · {d.still_in_corpus} contenus encore présents · {d.outside_current_corpus} sortis de la fenêtre{d.match==="ambiguous"?" · rapprochement ambigu":""}</li>)}</ul></details>}
    </>}
  </div>;
}

function RetainOpportunity({url,busy,onCancel,onConfirm}:{
  url:string; busy:boolean; onCancel:()=>void; onConfirm:(destination:Destination)=>void;
}) {
  const [masters,setMasters] = useState<MasterDossier[]>();
  const [loadingError,setLoadingError] = useState("");
  const [loadingAttempt,setLoadingAttempt] = useState(0);
  const [suggestionError,setSuggestionError] = useState("");
  const [suggesting,setSuggesting] = useState(false);
  const [reason,setReason] = useState("");
  const [mode,setMode] = useState<"existing"|"new">("existing");
  const [target,setTarget] = useState("");
  const [draft,setDraft] = useState<DraftMaster>({title:"",description:"",angle:""});

  useEffect(()=>{
    let active=true;
    async function load(){
      const all:MasterDossier[]=[];
      for(let offset=0;active;offset+=100){
        const {dossiers}: {dossiers:MasterDossier[]} = await api.get(`/editorial/dossiers?limit=100&offset=${offset}`);
        all.push(...dossiers.filter(d=>d.status==="ACTIVE"&&!d.merged_into_dossier_id));
        if(dossiers.length<100)break;
      }
      if(active)setMasters(all.sort((a,b)=>a.title.localeCompare(b.title,"fr")||a.id.localeCompare(b.id)));
    }
    void load().catch(e=>{if(active)setLoadingError(message(e));});
    return()=>{active=false;};
  },[loadingAttempt]);

  async function suggest(){
    setSuggesting(true);
    setSuggestionError("");
    setReason("");
    try{
      const result: DraftMaster & {dossier_id:string|null; reason:string} = await api.post(`${url}/dossier-suggestion`,{});
      setReason(result.reason);
      if(result.dossier_id){
        if(!masters?.some(d=>d.id===result.dossier_id))throw new Error("Ce dossier n’est plus disponible dans la liste.");
        setTarget(result.dossier_id);
        setMode("existing");
      }else{
        setDraft({title:result.title.slice(0,500),description:result.description.slice(0,20000),angle:result.angle.slice(0,20000)});
        setMode("new");
      }
    }catch(e){setSuggestionError(message(e));}
    finally{setSuggesting(false);}
  }

  const disabled=busy||suggesting;
  const canRetain=mode==="existing"?!!target:!!draft.title.trim();
  return <form className="space-y-3 rounded-lg border p-3" onSubmit={event=>{
    event.preventDefault();
    if(disabled||!canRetain)return;
    onConfirm(mode==="existing"?{dossier_id:target}:{new_dossier:draft});
  }}>
    <h3 className="font-semibold">Retenir dans un dossier maître</h3>
    <button className={button} type="button" disabled={disabled||!masters} onClick={()=>void suggest()}>
      {suggesting?"Recherche du rattachement…":"Suggérer un dossier avec l’IA"}
    </button>
    {reason&&<p className="text-sm">{reason}</p>}
    {suggestionError&&<p role="alert" className="text-red-700">{suggestionError}</p>}
    <fieldset disabled={disabled} className="flex flex-wrap gap-3">
      <legend className="sr-only">Destination</legend>
      <label><input type="radio" checked={mode==="existing"} onChange={()=>setMode("existing")}/> Dossier existant</label>
      <label><input type="radio" checked={mode==="new"} onChange={()=>setMode("new")}/> Créer un dossier maître</label>
    </fieldset>
    {mode==="existing" ? (
      <label className="block">Dossier maître actif
        <select className="block w-full rounded border p-2" value={target} onChange={e=>setTarget(e.target.value)}
          disabled={disabled||!masters} required>
          <option value="">{masters?"Choisir un dossier":"Chargement…"}</option>
          {masters?.map(d=><option key={d.id} value={d.id}>{d.title} · {d.id.slice(0,8)}</option>)}
        </select>
      </label>
    ) : (
      <fieldset disabled={disabled} className="space-y-2">
        <label className="block">Titre<input required maxLength={500} className="block w-full rounded border p-2"
          value={draft.title} onChange={e=>setDraft({...draft,title:e.target.value})}/></label>
        <label className="block">Périmètre<textarea maxLength={20000} className="block w-full rounded border p-2"
          value={draft.description} onChange={e=>setDraft({...draft,description:e.target.value})}/></label>
        <label className="block">Question de suivi<textarea maxLength={20000} className="block w-full rounded border p-2"
          value={draft.angle} onChange={e=>setDraft({...draft,angle:e.target.value})}/></label>
      </fieldset>
    )}
    {loadingError&&<p role="alert" className="text-red-700">{loadingError} <button type="button" className={button}
      onClick={()=>{setLoadingError("");setLoadingAttempt(value=>value+1);}}>Recharger les dossiers</button></p>}
    <div className="flex gap-2">
      <button type="submit" className={button} disabled={disabled||!canRetain}>Retenir l’opportunité</button>
      <button type="button" className={button} disabled={disabled} onClick={onCancel}>Annuler</button>
    </div>
  </form>;
}
