"use client";

import Link from "next/link";
import {useEffect, useRef, useState} from "react";
import {api} from "@/lib/api";

type Review = {id:string;end:string};
type Dossier = {id:string;title:string;status:string;merged_into_dossier_id?:string|null};
type Decision = "ACCEPTED"|"DEFERRED"|"DISMISSED";
type Route = {
  id:string;title:string;status:string;dossier_id:string|null;dossier_title?:string;
  description?:string;dossier_angle?:string;reason?:string;content_ids:string[];
};
type Article = {
  dossier_id:string;dossier_title:string;title:string;angle:string;why_now:string;
  opportunity_ids:string[];content_ids:string[];status:string;proposal_id?:string;draft_status?:string;draft_error?:string;
  brief:{reader:string;thesis:string;implications:string};
};
type Queue = {
  week:string;status:string;error?:string;routes:Route[];articles:Article[];
  additions:{dossier_id:string;title:string;new_content_count:number;opportunity_count:number}[];
};

const button="rounded-lg border px-3 py-2 text-sm disabled:opacity-50";
const field="block w-full rounded border p-2";
const labels:Record<string,string>={PENDING:"À examiner",ACCEPTED:"Accepté",DEFERRED:"En attente",DISMISSED:"Écarté"};
const dossierLink=(id:string)=>`/admin/editorial/dossiers/${encodeURIComponent(id)}`;

export default function Page(){
  const [reviews,setReviews]=useState<Review[]>([]);
  const [review,setReview]=useState("");
  const [masters,setMasters]=useState<Dossier[]>([]);
  const [queue,setQueue]=useState<Queue>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const pending=useRef(false);
  const path=review?`/editorial/weekly-reviews/${encodeURIComponent(review)}/monday`:"";

  useEffect(()=>{
    let active=true;
    async function init(){
      const result:{reviews:Review[]}=await api.get("/editorial/weekly-reviews?limit=50&offset=0");
      if(active){
        const requested=new URLSearchParams(window.location.search).get("review");
        setReviews(requested&&!result.reviews.some(item=>item.id===requested)
          ? [...result.reviews,{id:requested,end:"Revue sélectionnée"}] : result.reviews);
        setReview(requested||result.reviews[0]?.id||"");
      }
      const all:Dossier[]=[];
      for(let offset=0;active;offset+=100){
        const {dossiers}:{dossiers:Dossier[]}=await api.get(`/editorial/dossiers?limit=100&offset=${offset}`);
        all.push(...dossiers.filter(d=>d.status==="ACTIVE"&&!d.merged_into_dossier_id));
        if(dossiers.length<100)break;
      }
      if(active)setMasters(all.sort((a,b)=>a.title.localeCompare(b.title,"fr")));
    }
    void init().catch((e:unknown)=>{if(active)setError(String(e));});
    return()=>{active=false;};
  },[]);

  const preparing=queue?.status==="RUNNING"||queue?.status==="QUEUED";
  useEffect(()=>{
    if(!path)return;
    let active=true;
    let timer:ReturnType<typeof setTimeout>;
    async function refresh(){
      try{
        const next:Queue=await api.get(path);
        if(!active)return;
        setQueue(next);
        if(next.status==="RUNNING"||next.status==="QUEUED")timer=setTimeout(refresh,4000);
      }catch(e){if(active)setError(String(e));}
    }
    void refresh();
    return()=>{active=false;clearTimeout(timer);};
  },[path,preparing]);

  async function post(url:string,payload:object){
    if(pending.current)return;
    pending.current=true;
    setBusy(true);setError("");
    try{setQueue(await api.post(url,payload));}
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{pending.current=false;setBusy(false);}
  }
  function decide(kind:"route"|"article",id:string,status:Decision,extra:object={}){
    if(status==="DISMISSED"&&!window.confirm("Écarter cette suggestion ?"))return;
    void post(`${path}/${kind}/${encodeURIComponent(id)}`,{status,...extra});
  }

  return <main className="space-y-5">
    <Link href="/admin/editorial/opportunities" className="text-sm text-ratecard-blue underline">← Opportunités</Link>
    <h1 className="text-2xl font-semibold">File du lundi</h1>
    <Link href="/admin/editorial/articles" className="text-ratecard-blue underline">Panneau de rédaction</Link>
    <label className="block">Revue de référence
      <select className={field} disabled={busy} value={review} onChange={event=>{
        setQueue(undefined);setError("");setReview(event.target.value);
      }}>
        <option value="">Choisir une revue</option>
        {reviews.map(item=><option key={item.id} value={item.id}>{item.end}</option>)}
      </select>
    </label>
    {error&&<p role="alert" className="text-red-700">{error}</p>}
    {queue?.error&&<p role="alert" className="text-red-700">{queue.error}</p>}
    {path&&queue?.status!=="COMPLETED"&&<button className={button} disabled={busy} onClick={()=>void post(path,{})}>
      {preparing?"Reprendre / reconnecter":queue?.status==="FAILED"?"Reprendre la préparation":"Préparer la file à blanc"}
    </button>}
    {preparing&&<p role="status">Préparation en cours…</p>}
    {queue?.status==="COMPLETED"&&<>
      <section className="space-y-2">
        <h2 className="text-lg font-semibold">Dossiers alimentés ou à alimenter</h2>
        {queue.additions.length===0&&<p>Aucun apport sur les dossiers actifs suivis.</p>}
        {queue.additions.map(d=><p key={d.dossier_id}>
          <Link className="underline" href={dossierLink(d.dossier_id)}>{d.title}</Link>
          {" · "}{d.new_content_count} nouveaux contenus · {d.opportunity_count} opportunités liées ou suggérées
        </p>)}
      </section>
      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Rattachements d’opportunités</h2>
        {!queue.routes.some(item=>item.status!=="ACCEPTED")&&<p>Aucun rattachement à examiner.</p>}
        {queue.routes.filter(item=>item.status!=="ACCEPTED").map(item=><RoutingCard
          key={`${queue.week}:${item.id}:${item.status}`} item={item} masters={masters} busy={busy}
          onDecision={(status,extras)=>decide("route",item.id,status,extras)}/>)}
      </section>
      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Propositions d’articles</h2>
        {queue.articles.length===0&&<p>Aucun angle proposé pour cette semaine.</p>}
        {queue.articles.map(item=><ArticleCard key={`${queue.week}:${item.dossier_id}:${item.status}`}
          item={item} routes={queue.routes} busy={busy}
          onDecision={(status,extras)=>decide("article",item.dossier_id,status,extras)}/>)}
      </section>
    </>}
  </main>;
}

function RoutingCard({item,masters,busy,onDecision}:{
  item:Route;masters:Dossier[];busy:boolean;onDecision:(status:Decision,extra?:object)=>void;
}){
  const [target,setTarget]=useState(item.dossier_id??"new");
  const [title,setTitle]=useState(item.dossier_id?"":item.dossier_title??"");
  const [description,setDescription]=useState(item.description??"");
  const [angle,setAngle]=useState(item.dossier_angle??"");
  return <article className="space-y-2 rounded-xl border bg-white p-4">
    <h3 className="font-semibold">{item.title}</h3>
    <p className="text-sm text-slate-600">{item.content_ids.length} contenus · {labels[item.status]}</p>
    {item.reason&&<p>{item.reason}</p>}
    <label className="block">Destination
      <select className={field} disabled={busy} value={target} onChange={e=>setTarget(e.target.value)}>
        <option value="new">Créer un dossier maître</option>
        {target!=="new"&&!masters.some(d=>d.id===target)&&<option value={target}>{item.dossier_title??target}</option>}
        {masters.map(d=><option key={d.id} value={d.id}>{d.title}</option>)}
      </select>
    </label>
    {target==="new"&&<>
      <label className="block">Titre<input className={field} disabled={busy} maxLength={500} value={title} onChange={e=>setTitle(e.target.value)}/></label>
      <label className="block">Périmètre<textarea className={field} disabled={busy} maxLength={20000} value={description} onChange={e=>setDescription(e.target.value)}/></label>
      <label className="block">Question de suivi<textarea className={field} disabled={busy} maxLength={20000} value={angle} onChange={e=>setAngle(e.target.value)}/></label>
    </>}
    <div className="flex flex-wrap gap-2">
      <button className={button} disabled={busy||(target==="new"&&!title.trim())}
        onClick={()=>onDecision("ACCEPTED",target==="new"?{new_dossier:{title,description,angle}}:{dossier_id:target})}>Confirmer le rattachement</button>
      {item.status!=="DEFERRED"&&<button className={button} disabled={busy} onClick={()=>onDecision("DEFERRED")}>Mettre de côté</button>}
      {item.status!=="DISMISSED"&&<button className={button} disabled={busy} onClick={()=>onDecision("DISMISSED")}>Écarter</button>}
    </div>
  </article>;
}

function ArticleCard({item,routes,busy,onDecision}:{
  item:Article;routes:Route[];busy:boolean;onDecision:(status:Decision,extra?:object)=>void;
}){
  const [chosen,setChosen]=useState(item.opportunity_ids);
  const routed=routes.filter(route=>item.opportunity_ids.includes(route.id));
  const unconfirmed=chosen.some(id=>!routes.some(route=>route.id===id&&route.status==="ACCEPTED"&&route.dossier_id===item.dossier_id));
  return <article className="space-y-2 rounded-xl border bg-white p-4">
    <p className="text-sm"><Link className="underline" href={dossierLink(item.dossier_id)}>{item.dossier_title}</Link> · {labels[item.status]}</p>
    <h3 className="font-semibold">{item.title}</h3>
    <p>{item.angle}</p><p className="text-sm">{item.why_now} · {item.content_ids.length} contenus proposés</p>
    <dl className="text-sm">
      <dt className="font-medium">Lecteur visé</dt><dd>{item.brief.reader}</dd>
      <dt className="font-medium">Thèse</dt><dd>{item.brief.thesis}</dd>
      <dt className="font-medium">Implications</dt><dd>{item.brief.implications}</dd>
    </dl>
    {item.status==="ACCEPTED"&&item.proposal_id&&<div className="space-y-2">
      {item.draft_error&&<p role="status" className="text-red-700">{item.draft_error}</p>}
      <Link href={`${dossierLink(item.dossier_id)}?article=${encodeURIComponent(item.proposal_id)}`} className="underline">Ouvrir l’article</Link>
      {item.draft_status!=="COMPLETED"&&<button className={`${button} ml-3`} disabled={busy}
        onClick={()=>onDecision("ACCEPTED")}>Reprendre la rédaction</button>}
    </div>}
    {item.status!=="ACCEPTED"&&<>
      {routed.length>0&&<fieldset disabled={busy}>
        <legend className="font-medium">Opportunités à exploiter</legend>
        {routed.map(route=><label key={route.id} className="block text-sm">
          <input type="checkbox" checked={chosen.includes(route.id)} onChange={e=>{
            setChosen(e.target.checked?[...chosen,route.id]:chosen.filter(id=>id!==route.id));
          }}/> {route.title} · {route.content_ids.length} contenus
        </label>)}
      </fieldset>}
      {unconfirmed&&<p className="text-sm text-slate-600">Confirme le rattachement des opportunités cochées à ce dossier.</p>}
      <div className="flex flex-wrap gap-2">
        <button className={button} disabled={busy||unconfirmed}
          onClick={()=>onDecision("ACCEPTED",{opportunity_ids:chosen})}>Retenir et lancer la rédaction</button>
        {item.status!=="DEFERRED"&&<button className={button} disabled={busy} onClick={()=>onDecision("DEFERRED")}>Mettre de côté</button>}
        {item.status!=="DISMISSED"&&<button className={button} disabled={busy} onClick={()=>onDecision("DISMISSED")}>Écarter</button>}
      </div>
    </>}
  </article>;
}
