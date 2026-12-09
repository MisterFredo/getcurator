"use client";

import Link from "next/link";
import {useEffect,useRef,useState} from "react";
import {api} from "@/lib/api";

const statuses = {
  ANNOUNCED: "Annoncé", TESTING: "En test", ACTIVE: "Actif", RESTRICTED: "Restreint",
  REFUSED: "Refus explicite", WITHDRAWN: "Retiré", UNCONFIRMED: "À confirmer",
};
type Status = keyof typeof statuses;
type Event = {
  id:string; actor:string; scope:string; label:string; status:Status; event_date:string|null;
  reported_at:string; plot_date:string; late:boolean; source_ids:string[];
};
type Source = {id:string;title:string;url?:string|null;published:string};
type BriefEdition = {id:string;start:string;end:string;status:"DRAFT"|"VALIDATED"};
type Edition = BriefEdition & {
  revision:number;baseline?:{id:string;end:string;closing:Event[]}|null;
  closing:Event[];sources:Source[];events:Event[];summary?:string[]|null;
};

const button = "rounded-lg border px-3 py-2 text-sm disabled:opacity-50";
const field = "w-full rounded border p-2";
const dateFormatter = new Intl.DateTimeFormat("fr-FR",{day:"numeric",month:"short",year:"numeric",timeZone:"UTC"});
const day = (value:string) => dateFormatter.format(new Date(value+"T00:00:00Z"));
const laneKey = (event:Event) => JSON.stringify([event.actor.toLocaleLowerCase("fr"),event.scope.toLocaleLowerCase("fr")]);
const labelFor = (event?:Event) => event ? statuses[event.status] : "Non documenté";

export default function DossierTimeFrame({path,active}:{path:string;active:boolean}) {
  const url = path+"/timeframes";
  const [list,setList] = useState<BriefEdition[]>();
  const [edition,setEdition] = useState<Edition>();
  const [edits,setEdits] = useState<Event[]>([]);
  const [excluded,setExcluded] = useState<string[]>([]);
  const [start,setStart] = useState("");
  const [end,setEnd] = useState("");
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState("");
  const [focus,setFocus] = useState("");
  const pending = useRef(false);

  useEffect(()=>{
    let mounted=true;
    void api.get(url).then(({editions}:{editions:BriefEdition[]})=>{
      if(mounted)setList(editions);
    }).catch((e:unknown)=>{if(mounted)setError(String(e));});
    return ()=>{mounted=false;};
  },[url]);

  function apply(next:Edition) {
    setEdition(next);
    setEdits(next.events);
    setExcluded([]);
    setFocus("");
    setList(previous=>[next,...(previous??[]).filter(item=>item.id!==next.id)]
      .sort((a,b)=>b.end.localeCompare(a.end)||b.start.localeCompare(a.start)));
  }

  async function change(work:()=>Promise<Edition>) {
    if(pending.current)return;
    pending.current=true;setBusy(true);setError("");
    try{apply(await work());}catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{pending.current=false;setBusy(false);}
  }

  function edit(id:string,patch:Partial<Event>) {
    setEdits(previous=>previous.map(event=>event.id===id?{...event,...patch}:event));
  }

  const editable=active&&edition?.status==="DRAFT";
  const focused=edition?.events.find(event=>event.id===focus);
  return <section className="space-y-5">
    <h2 className="text-xl font-semibold">Time Frame</h2>
    {error&&<p role="alert" className="text-red-700">{error}</p>}
    {active&&<form className="flex flex-wrap items-end gap-3 rounded-xl border bg-white p-4" onSubmit={event=>{
      event.preventDefault();
      if(start&&end&&start<=end)void change(()=>api.post(url,{start,end}));
    }}>
      <label className="block">Du<input className={field} type="date" required disabled={busy} value={start}
        onChange={event=>setStart(event.target.value)}/></label>
      <label className="block">Au<input className={field} type="date" required min={start||undefined} disabled={busy}
        value={end} onChange={event=>setEnd(event.target.value)}/></label>
      <button className={button} disabled={busy||!start||!end||start>end}>Préparer l’édition</button>
    </form>}
    {!list&&!error&&<p role="status">Chargement des éditions…</p>}
    {busy&&<p role="status">Traitement en cours…</p>}
    {list&&list.length>0&&<label className="block">Éditions du dossier
      <select className={field} disabled={busy} value={edition?.id??""} onChange={event=>{
        const id=event.target.value;
        if(id)void change(()=>api.get(`${url}/${encodeURIComponent(id)}`));
      }}>
        <option value="" disabled>Choisir une édition</option>
        {list.map(item=><option key={item.id} value={item.id}>
          {day(item.start)} – {day(item.end)} · {item.status==="VALIDATED"?"Validée":"À relire"}
        </option>)}
      </select>
    </label>}
    {edition&&<>
      {edition.summary&&<p className="rounded-lg bg-blue-50 p-4 font-medium">{edition.summary.join(" ")}</p>}
      <p className="text-sm text-slate-600">
        {edition.baseline ? `Référence : édition validée clôturée le ${day(edition.baseline.end)}.`
                          : "Première lecture : aucun état antérieur enregistré."}
        {" "}{edition.sources.length} sources datées dans le corpus sélectionné.
        {editable&&" La frise affiche la dernière version enregistrée."}
      </p>
      <Timeline edition={edition} focus={focus} setFocus={setFocus}/>
      {focused&&<section aria-live="polite" className="space-y-2 rounded-xl border bg-white p-4">
        <h3 className="font-semibold">{focused.actor} · {focused.label}</h3>
        <p>{focused.event_date?`Événement du ${day(focused.event_date)}`:`Signalé le ${day(focused.reported_at)}`}
          {focused.late&&` · Documenté le ${day(focused.reported_at)}`}</p>
        <ul className="list-disc space-y-1 pl-5">
          {edition.sources.filter(source=>focused.source_ids.includes(source.id)).map(source=><li key={source.id}>
            <Link href={`/admin/content/edit/${encodeURIComponent(source.id)}`} className="underline">{source.title||source.id}</Link>
            {source.url&&/^https?:\/\//i.test(source.url)&&<a href={source.url} target="_blank" rel="noreferrer" className="ml-2 underline">Source</a>}
          </li>)}
        </ul>
      </section>}
      {editable&&<section className="space-y-3 rounded-xl border bg-white p-4">
        <h3 className="font-semibold">Événements à valider</h3>
        {edits.length===0&&<p>Aucun événement retenu pour cette période.</p>}
        {edits.map(event=><details key={event.id} className="rounded border p-3">
          <summary className="cursor-pointer">{excluded.includes(event.id)?"Écarté · ":""}{event.actor} · {event.label}</summary>
          <fieldset disabled={busy} className="mt-2 grid gap-2 sm:grid-cols-2">
            <label className="sm:col-span-2"><input type="checkbox" checked={!excluded.includes(event.id)}
              onChange={e=>setExcluded(previous=>e.target.checked?previous.filter(id=>id!==event.id):[...previous,event.id])}/> Retenir cet événement</label>
            <label>Acteur<input className={field} maxLength={150} value={event.actor} onChange={e=>edit(event.id,{actor:e.target.value})}/></label>
            <label>Marché ou usage<input className={field} maxLength={180} value={event.scope} onChange={e=>edit(event.id,{scope:e.target.value})}/></label>
            <label className="sm:col-span-2">Changement observé<input className={field} maxLength={220} value={event.label}
              onChange={e=>edit(event.id,{label:e.target.value})}/></label>
            <label>Statut<select className={field} value={event.status} onChange={e=>edit(event.id,{status:e.target.value as Status})}>
              {(Object.keys(statuses) as Status[]).map(status=><option key={status} value={status}>{statuses[status]}</option>)}
            </select></label>
            <label>Date de l’événement<input className={field} type="date" value={event.event_date??""}
              onChange={e=>edit(event.id,{event_date:e.target.value||null})}/></label>
            <label className="sm:col-span-2">Sources (sélection multiple)
              <select className={field} multiple size={4} value={event.source_ids} onChange={e=>edit(event.id,{
                source_ids:Array.from(e.target.selectedOptions).map(option=>option.value),
              })}>
                {edition.sources.map(source=><option key={source.id} value={source.id}>{day(source.published)} · {source.title||source.id}</option>)}
              </select>
            </label>
          </fieldset>
        </details>)}
        <div className="flex flex-wrap gap-2">
          {[false,true].map(validate=><button type="button" className={button} disabled={busy} key={String(validate)}
            onClick={()=>void change(()=>api.post(`${url}/${encodeURIComponent(edition.id)}`,{
              revision:edition.revision,events:edits.filter(event=>!excluded.includes(event.id)),validate,
            }))}>{validate?"Valider l’édition":"Enregistrer la sélection"}</button>)}
        </div>
      </section>}
    </>}
  </section>;
}

function Timeline({edition,focus,setFocus}:{edition:Edition;focus:string;setFocus:(id:string)=>void}) {
  const opening=edition.baseline?.closing??[];
  const byLane=new Map<string,Event>();
  for(const event of [...opening,...edition.events]) byLane.set(laneKey(event),event);
  const lanes=Array.from(byLane.values()).sort((a,b)=>a.actor.localeCompare(b.actor,"fr")||a.scope.localeCompare(b.scope,"fr"));
  const span=Date.parse(edition.end)-Date.parse(edition.start);
  function offset(value:string) {
    return span===0?50:Math.min(96,Math.max(4,4+92*(Date.parse(value)-Date.parse(edition.start))/span));
  }
  if(!lanes.length)return <p className="rounded-lg border p-4">Aucun état ni événement à afficher.</p>;
  return <div className="overflow-x-auto rounded-xl border bg-white p-4">
    <div className="min-w-[700px]">
      <div className="grid grid-cols-[150px_minmax(300px,1fr)_130px] gap-3 border-b pb-2 text-xs font-semibold">
        <span>État de départ</span>
        <div className="flex justify-between"><span>{day(edition.start)}</span><span>{day(edition.end)}</span></div>
        <span>État à la clôture</span>
      </div>
      {lanes.map(lane=>{
        const key=laneKey(lane);
        const before=opening.find(event=>laneKey(event)===key);
        const after=edition.closing.find(event=>laneKey(event)===key);
        const events=edition.events.filter(event=>laneKey(event)===key);
        return <div key={key} className="grid grid-cols-[150px_minmax(300px,1fr)_130px] items-center gap-3 border-b py-3 last:border-none">
          <div className="text-sm"><strong>{lane.actor}</strong>{lane.scope&&<p>{lane.scope}</p>}<p className="text-slate-600">{labelFor(before)}</p></div>
          <div className="relative min-h-8 border-l border-r px-1">
            {events.length===0&&<div className="mt-4 border-t border-slate-300"/>}
            {events.map(event=><div key={event.id} className="relative h-8">
              <div className="absolute inset-x-0 top-4 border-t border-slate-300"/>
              <button type="button" className={`absolute top-1 -translate-x-1/2 rounded-full border px-2 py-0.5 text-xs ${focus===event.id?"bg-ratecard-blue text-white":"bg-blue-50"}`}
                style={{left:`${offset(event.plot_date)}%`}} aria-pressed={focus===event.id}
                title={event.label} aria-label={`${event.actor}, ${event.label}, ${day(event.plot_date)}`}
                onClick={()=>setFocus(event.id)}>{statuses[event.status]}{event.late?" · tardif":""}</button>
            </div>)}
          </div>
          <p className={`text-sm ${before?.status!==after?.status?"font-semibold text-ratecard-blue":""}`}>{labelFor(after)}</p>
        </div>;
      })}
    </div>
  </div>;
}
