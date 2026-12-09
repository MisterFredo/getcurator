"use client";

import Link from "next/link";
import {useEffect,useState} from "react";
import {api} from "@/lib/api";

type Entry = {dossier_id:string;dossier_title:string;title:string;status:string;proposal_id?:string;
  excerpt?:string;author_name?:string;review_id?:string;week?:string;proposed_at?:string|null;written_at?:string|null};
type Board = {articles:Entry[];weekly_suggestions:Entry[]};

const tabs = [
  {id:"proposed",label:"Proposés",statuses:["PENDING","RETAINED"]},
  {id:"waiting",label:"En attente",statuses:["DEFERRED"]},
  {id:"drafts",label:"À relire",statuses:["DRAFT"]},
  {id:"written",label:"Écrits",statuses:["VALIDATED","PRODUCED"]},
];

const parisDate = new Intl.DateTimeFormat("fr-FR", {
  day:"numeric",month:"short",year:"numeric",timeZone:"Europe/Paris",
});

function displayDate(value?:string|null) {
  if(!value)return null;
  const parsed=new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parisDate.format(parsed);
}

function destination(item:Entry) {
  if(item.status==="PENDING"&&!item.review_id)
    return `/admin/editorial/dossiers/${encodeURIComponent(item.dossier_id)}?tab=proposals`;
  if(item.review_id)return `/admin/editorial/opportunities/monday?review=${encodeURIComponent(item.review_id)}`;
  return `/admin/editorial/dossiers/${encodeURIComponent(item.dossier_id)}?article=${encodeURIComponent(item.proposal_id??"")}`;
}

export default function Page(){
  const [board,setBoard]=useState<Board>();
  const [error,setError]=useState("");
  const [attempt,setAttempt]=useState(0);
  const [tab,setTab]=useState(tabs[0].id);
  const [search,setSearch]=useState("");
  useEffect(()=>{
    let active=true;
    void api.get("/editorial/articles").then((result:Board)=>{
      if(active){setBoard(result);setError("");}
    }).catch((e:unknown)=>{if(active)setError(String(e));});
    return()=>{active=false;};
  },[attempt]);

  const entries=[...(board?.weekly_suggestions??[]),...(board?.articles??[])];
  const visible=entries.filter(item=>tabs.find(group=>group.id===tab)?.statuses.includes(item.status)
    && `${item.title} ${item.dossier_title} ${item.author_name??""} ${item.excerpt??""}`.toLocaleLowerCase("fr")
      .includes(search.trim().toLocaleLowerCase("fr")));

  return <main className="space-y-4">
    <Link href="/admin/editorial/opportunities/monday" className="text-sm text-ratecard-blue underline">← File du lundi</Link>
    <h1 className="text-2xl font-semibold">Panneau de rédaction</h1>
    <button className="rounded border px-3 py-2 text-sm" onClick={()=>setAttempt(value=>value+1)}>Actualiser</button>
    <div className="flex flex-wrap gap-2">
      {tabs.map(group=><button type="button" className="rounded border px-3 py-2 text-sm aria-pressed:bg-slate-100"
        key={group.id} aria-pressed={tab===group.id} onClick={()=>setTab(group.id)}>
        {group.label} · {entries.filter(item=>group.statuses.includes(item.status)).length}
      </button>)}
    </div>
    <input className="w-full rounded border p-2" aria-label="Rechercher un article" placeholder="Rechercher un article, un dossier ou un référent"
      value={search} onChange={event=>setSearch(event.target.value)}/>
    {error&&<p role="alert" className="text-red-700">{error}</p>}
    {!board&&!error&&<p role="status">Chargement…</p>}
    {board&&visible.length===0&&<p>Aucun article dans cette vue.</p>}
    {visible.map(item=><article key={item.proposal_id??`${item.week}:${item.dossier_id}`} className="space-y-1 rounded-xl border bg-white p-4">
      <Link href={destination(item)} className="font-semibold underline">{item.title}</Link>
      {item.excerpt&&<p className="text-sm">{item.excerpt}</p>}
      <p className="text-sm text-slate-600">{[item.dossier_title,item.author_name,
        item.status==="RETAINED"?"À rédiger":""].filter(Boolean).join(" · ")}</p>
      <dl className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-slate-600">
        <div className="flex gap-1">
          <dt className="font-medium">Apparu le</dt>
          <dd>{displayDate(item.proposed_at) ?? (item.week ? `Revue du ${displayDate(item.week) ?? item.week}` : "Date indisponible")}</dd>
        </div>
        <div className="flex gap-1">
          <dt className="font-medium">{item.status==="DRAFT"&&item.written_at?"Dernière validation":"Écrit le"}</dt>
          <dd>{displayDate(item.written_at) ?? ((item.status==="VALIDATED"||item.status==="PRODUCED")?"Date indisponible":"—")}</dd>
        </div>
      </dl>
    </article>)}
  </main>;
}
