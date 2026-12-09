"use client";
import {referentLabel,useDossierCatalogues} from "./useDossierCatalogues";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {useEffect,useRef,useState} from "react";
import {api} from "@/lib/api";
type Job={id:string;status:string;phase:string;cursor:number;total:number;missing:string[];error?:string};
type Dossier={id:string;origin:string;title:string;status:string;angle:string;content_count:number;selected_count:number;updated_at:string;created_at?:string;last_enriched_at?:string;description?:string;merged_into_dossier_id?:string|null;universe_id?:string|null;referent_user_id?:string|null;monday_followup?:boolean};
const button="rounded-lg border px-3 py-2 text-sm disabled:opacity-50";
export default function Page(){
 const router=useRouter();
 const [creating,setCreating]=useState(false),[saving,setSaving]=useState(false),[title,setTitle]=useState(""),[description,setDescription]=useState(""),[angle,setAngle]=useState("");
 async function create(){if(saving||!title.trim())return;setSaving(true);setError("");try{const d=await api.post("/editorial/dossiers",{title:title.trim(),description,angle});router.push(`/admin/editorial/dossiers/${encodeURIComponent(d.id)}`);}catch(e){setError(e instanceof Error?e.message:String(e));setSaving(false);}}
 const [rows,setRows]=useState<Dossier[]>([]),[filter,setFilter]=useState("ACTIVE"),[busy,setBusy]=useState(false),[error,setError]=useState("");
 const [merging,setMerging]=useState(false);
 const [sourceId,setSourceId]=useState(""),[targetId,setTargetId]=useState("");
 const [mergeBusy,setMergeBusy]=useState(false),[mergeError,setMergeError]=useState("");
 const mergePending=useRef(false);
 const mergeButton=useRef<HTMLButtonElement>(null);
 const mergeSources=rows.filter(d=>!d.merged_into_dossier_id)
  .sort((a,b)=>a.title.localeCompare(b.title,"fr")||a.id.localeCompare(b.id));
 const source=mergeSources.find(d=>d.id===sourceId);
 const mergeTargets=mergeSources.filter(d=>d.status==="ACTIVE"&&d.id!==sourceId);
 const target=mergeTargets.find(d=>d.id===targetId);

 function closeMerge(){
  setMerging(false);
  setSourceId("");
  setTargetId("");
  setMergeError("");
  mergeButton.current?.focus();
 }

 async function mergeDossiers(){
  if(!source||!target||busy||mergePending.current)return;
  mergePending.current=true;
  setMergeBusy(true);
  setMergeError("");
  try{
   const result:{dossier_id:string}=await api.post(
    `/editorial/dossiers/${encodeURIComponent(source.id)}/merge`,
    {target_id:target.id},
   );
   router.push(`/admin/editorial/dossiers/${encodeURIComponent(result.dossier_id)}`);
  }catch(e){
   setMergeError(e instanceof Error?e.message:String(e));
   mergePending.current=false;
   setMergeBusy(false);
  }
 }

 const [search,setSearch]=useState(""),[sort,setSort]=useState("updated_at");
 const normalize=(v:string)=>v.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
 const {universes,referents,universeError,referentError}=useDossierCatalogues();
 const [universeFilter,setUniverseFilter]=useState(""),[referentFilter,setReferentFilter]=useState("");
 const [followupOnly,setFollowupOnly]=useState(false);
 const visible=rows.filter(d=>(filter==="ALL"||d.status===filter)&&
  (!universeFilter||(universeFilter==="unassigned"?!d.universe_id:d.universe_id===universeFilter))&&
  (!referentFilter||(referentFilter==="unassigned"?!d.referent_user_id:d.referent_user_id===referentFilter))&&
  (!followupOnly||(d.status==="ACTIVE"&&d.monday_followup&&!d.merged_into_dossier_id))&&normalize([d.title,d.description,d.angle].join(" ")).includes(normalize(search.trim()))).sort((a,b)=>{const k=sort as "updated_at"|"created_at"|"last_enriched_at";return (b[k]??"").localeCompare(a[k]??"")||a.id.localeCompare(b.id);});
 const [changing,setChanging]=useState(false);
 async function changeStatus(d:Dossier){const status=d.status==="DISMISSED"?"ACTIVE":"DISMISSED";if(changing||!window.confirm(status==="ACTIVE"?"Restaurer ce dossier comme actif ?":"Écarter ce dossier sans supprimer son corpus ?"))return;setChanging(true);setError("");try{await api.post(`/editorial/dossiers/${encodeURIComponent(d.id)}/status`,{status});await load();}catch(e){setError(String(e));}finally{setChanging(false);}}
 const [job,setJob]=useState<Job|null>(null);
 async function load(){const all:Dossier[]=[];for(let offset=0;;offset+=100){const r=await api.get(`/editorial/dossiers?limit=100&offset=${offset}`);all.push(...r.dossiers);if(r.dossiers.length<100)break;}setRows(all);}
 async function run(backfill=false){setBusy(true);setError("");try{const r=backfill?await api.post("/editorial/dossiers/backfill",{}):await api.get("/editorial/dossiers/backfill");setJob(r.job);await load();}catch(e){setError(e instanceof Error?e.message:String(e));}finally{setBusy(false);}}
 useEffect(()=>{void run();},[]);
 useEffect(()=>{if(!job||!["RUNNING","QUEUED"].includes(job.status))return;let stopped=false;let timer:ReturnType<typeof setTimeout>;async function poll(){try{const r=await api.get("/editorial/dossiers/backfill");if(stopped)return;setJob(r.job);if(r.job?.status==="COMPLETE")await load();}catch(e){if(!stopped)setError(e instanceof Error?e.message:String(e));}finally{if(!stopped)timer=setTimeout(poll,5000);}}timer=setTimeout(poll,5000);return()=>{stopped=true;clearTimeout(timer);};},[job?.id,job?.status]);
 return <div className="space-y-5"><Link href="/admin/editorial" className="text-ratecard-blue underline">Editorial</Link><div className="flex flex-wrap justify-between gap-3"><div><h1 className="text-2xl font-semibold">Dossiers éditoriaux</h1><p className="text-sm text-slate-500">Corpus cumulatifs et suivi des sujets retenus</p></div><div className="flex flex-wrap gap-2"><button className={button} disabled={saving} onClick={()=>setCreating(v=>!v)}>Créer un dossier</button><button ref={mergeButton} type="button" className={button} disabled={mergeBusy}
 aria-expanded={merging} aria-controls="dossier-list-merge"
 onClick={()=>merging?closeMerge():setMerging(true)}>Fusionner des dossiers</button><Link href="/admin/editorial/opportunities" className={button}>Opportunités</Link><button className={button} disabled={busy} onClick={()=>void run(true)}>{job&&job.status!=="COMPLETE"?"Reprendre / reconnecter":"Synchroniser les sujets retenus"}</button></div></div>{error&&<p role="alert" className="text-red-700">{error}</p>}{merging&&(
  <form id="dossier-list-merge" aria-labelledby="dossier-list-merge-title"
   className="space-y-3 rounded-xl border bg-white p-5"
   onSubmit={event=>{event.preventDefault();void mergeDossiers();}}>
   <h2 id="dossier-list-merge-title" className="text-xl font-semibold">Fusionner deux dossiers</h2>
   <div className="grid gap-3 md:grid-cols-2">
    <label className="block">
     Dossier source à archiver
     <select className="mt-1 w-full rounded border p-2" value={sourceId} required disabled={busy||mergeBusy}
      onChange={event=>{
       const next=event.target.value;
       setSourceId(next);
       if(next===targetId)setTargetId("");
       setMergeError("");
      }}>
      <option value="">Choisir le dossier source</option>
      {mergeSources.map(d=><option key={d.id} value={d.id}>{d.title} · {d.id.slice(0,8)}</option>)}
     </select>
    </label>
    <label className="block">
     Dossier principal à conserver
     <select className="mt-1 w-full rounded border p-2" value={targetId} required
      disabled={!source||busy||mergeBusy}
      onChange={event=>{setTargetId(event.target.value);setMergeError("");}}>
      <option value="">Choisir un dossier actif</option>
      {mergeTargets.map(d=><option key={d.id} value={d.id}>{d.title} · {d.id.slice(0,8)}</option>)}
     </select>
    </label>
   </div>
   {!busy&&source&&mergeTargets.length===0&&<p role="status">Aucun autre dossier actif disponible.</p>}
   {source&&target&&<p className="text-sm text-slate-700">
    <strong>{source.title}</strong> sera archivé. Son corpus, ses recherches et ses propositions rejoindront
    {" "}<strong>{target.title}</strong>. En cas de doublon, la décision de sélection du dossier principal prime.
   </p>}
   {mergeError&&<p role="alert" className="text-red-700">{mergeError}</p>}
   <div className="flex flex-wrap gap-2">
    <button type="submit" className={button} disabled={!source||!target||busy||mergeBusy}>
     {mergeBusy?"Fusion en cours…":"Confirmer la fusion"}
    </button>
    <button type="button" className={button} disabled={mergeBusy} onClick={closeMerge}>Annuler</button>
   </div>
  </form>
 )}{creating&&<form className="rounded-xl border bg-white p-5 space-y-3" onSubmit={e=>{e.preventDefault();void create();}}><h2 className="text-xl font-semibold">Nouveau dossier</h2><label className="block">Titre<input required maxLength={500} disabled={saving} className="w-full rounded border p-2" value={title} onChange={e=>setTitle(e.target.value)}/></label><label className="block">Description<textarea maxLength={20000} disabled={saving} className="w-full rounded border p-2" value={description} onChange={e=>setDescription(e.target.value)}/></label><label className="block">Angle analytique<textarea maxLength={20000} disabled={saving} className="w-full rounded border p-2" value={angle} onChange={e=>setAngle(e.target.value)}/></label><p className="text-sm text-slate-500">Le dossier sera créé actif, avec un corpus vide.</p><div className="flex gap-2"><button type="submit" className={button} disabled={saving||!title.trim()}>{saving?"Création…":"Créer"}</button><button type="button" className={button} disabled={saving} onClick={()=>setCreating(false)}>Annuler</button></div></form>}{job&&<section className="rounded-xl border bg-white p-4 space-y-2"><p className="font-semibold">Synchronisation · {job.status}</p><p>{job.cursor} / {job.total} étapes · {job.phase}</p><progress className="w-full" max={Math.max(1,job.total)} value={job.cursor}/>{job.error&&<p className="text-red-700">{job.error}</p>}<p className="text-sm text-slate-500">Tu peux quitter cette page. En cas d’interruption serveur, utilise Reprendre / reconnecter.</p>{job.missing.length>0&&<p>{job.missing.length} sujets introuvables</p>}</section>}{busy&&<p>Traitement en cours…</p>}<div className="flex flex-wrap gap-2"><input aria-label="Rechercher un dossier" className="rounded border p-2 flex-1" placeholder="Titre, description, angle…" value={search} onChange={e=>setSearch(e.target.value)}/><select aria-label="Trier les dossiers" className="rounded border p-2" value={sort} onChange={e=>setSort(e.target.value)}><option value="updated_at">Dernière modification</option><option value="created_at">Création</option><option value="last_enriched_at">Dernier enrichissement</option></select></div><div className="flex flex-wrap gap-3">
 <select aria-label="Filtrer par univers" className="rounded border p-2" value={universeFilter} onChange={e=>setUniverseFilter(e.target.value)}>
  <option value="">Tous les univers</option><option value="unassigned">Sans univers</option>
  {universes?.map(item=><option key={item.id_universe} value={item.id_universe}>{item.label}</option>)}
 </select>
 <select aria-label="Filtrer par référent" className="rounded border p-2" value={referentFilter} onChange={e=>setReferentFilter(e.target.value)}>
  <option value="">Tous les référents</option><option value="unassigned">Sans référent</option>
  {referents?.map(item=><option key={item.ID_USER} value={item.ID_USER}>{referentLabel(item)}</option>)}
 </select>
 <label className="self-center"><input type="checkbox" checked={followupOnly} onChange={e=>setFollowupOnly(e.target.checked)}/> Suivis le lundi</label>
 </div>{(universeError||referentError)&&<p role="status" className="text-sm text-red-700">{[universeError,referentError].filter(Boolean).join(" ")}</p>}<p className="text-sm text-slate-500">{visible.length} dossier(s)</p><div className="flex flex-wrap gap-2">{["ACTIVE","PAUSED","ARCHIVED","DISMISSED","ALL"].map(s=><button key={s} className={`${button} ${filter===s?"bg-blue-50 font-semibold":""}`} onClick={()=>setFilter(s)}>{({ACTIVE:"Actifs",PAUSED:"En pause",ARCHIVED:"Archivés",DISMISSED:"Écartés",ALL:"Tous"})[s as "ACTIVE"]} · {rows.filter(d=>s==="ALL"||d.status===s).length}</button>)}</div><div className="grid gap-3 md:grid-cols-2">{visible.map(d=><div key={d.id} className="rounded-xl border bg-white p-5"><Link href={`/admin/editorial/dossiers/${d.id}`} className="block hover:text-ratecard-blue"><h2 className="font-semibold">{d.title}</h2><p className="mt-2 text-sm text-slate-600">{d.angle}</p><p className="mt-3 text-sm">{d.selected_count} sélectionnés / {d.content_count} contenus · {d.merged_into_dossier_id?"Fusionné":d.status} · {d.origin==="MANUAL"?"Manuel":"Weekly Review"}</p><p className="mt-1 text-sm text-slate-600">{[
  universes?.find(item=>item.id_universe===d.universe_id)?.label ?? (d.universe_id?"Univers renseigné":undefined),
  d.referent_user_id ? (referents?.find(item=>item.ID_USER===d.referent_user_id)?.DISPLAY_NAME ||
    referents?.find(item=>item.ID_USER===d.referent_user_id)?.NAME || "Référent renseigné") : undefined,
  d.status==="ACTIVE"&&d.monday_followup&&!d.merged_into_dossier_id ? "Suivi du lundi" : undefined,
 ].filter(Boolean).join(" · ")}</p><p className="text-xs text-slate-500">Actualisé : {d.updated_at}</p></Link>{d.merged_into_dossier_id?<Link href={`/admin/editorial/dossiers/${encodeURIComponent(d.merged_into_dossier_id)}`} className={`${button} mt-3 inline-block`}>Ouvrir le dossier principal</Link>:<button className={`${button} mt-3`} disabled={changing||busy} onClick={()=>void changeStatus(d)}>{d.status==="DISMISSED"?"Restaurer":"Dismiss"}</button>}</div>)}</div></div>;
}
