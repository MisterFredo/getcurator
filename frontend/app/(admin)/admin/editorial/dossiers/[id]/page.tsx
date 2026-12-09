"use client";
import {referentLabel,useDossierCatalogues} from "../useDossierCatalogues";
import DossierTimeFrame from "./DossierTimeFrame";
import DossierArticles from "./DossierArticles";
import DossierMerge from "./DossierMerge";
import DossierDocuments from "@/components/admin/editorial/DossierDocuments";
import DossierResearch from "@/components/admin/editorial/DossierResearch";
import DossierProposals from "@/components/admin/editorial/DossierProposals";
import Link from "next/link";
import {useParams} from "next/navigation";
import {useEffect,useState} from "react";
import {api} from "@/lib/api";
type Content={id:string;title:string;source_url?:string;status:string;created_at:string;origin:string};
type Dossier={id:string;origin:string;title:string;description:string|null;angle:string|null;status:string;merged_into_dossier_id?:string|null;universe_id?:string|null;referent_user_id?:string|null;monday_followup?:boolean;contents:Content[]};
const button="rounded-lg border px-3 py-2 text-sm disabled:opacity-50", field="w-full rounded border p-2";
export default function Page() {
 const {id}=useParams<{id:string}>();
 return <DossierPage key={id} id={id}/>;
}

function DossierPage({id}:{id:string}) {
 const path=`/editorial/dossiers/${encodeURIComponent(id)}`;const [d,setD]=useState<Dossier>(),[busy,setBusy]=useState(false),[error,setError]=useState(""),[filter,setFilter]=useState("SELECTED"),[tab,setTab]=useState("overview");
 useEffect(()=>{let active=true;void api.get(path).then(r=>{if(active)setD(r);}).catch(e=>{if(active)setError(String(e));});return()=>{active=false;};},[path]);
 async function run(url:string,payload:object){setBusy(true);setError("");try{setD(await api.post(url,payload));}catch(e){setError(e instanceof Error?e.message:String(e));}finally{setBusy(false);}}
 const [proposalRefresh,setProposalRefresh]=useState(0);
 const [initialArticle,setInitialArticle]=useState("");
 useEffect(()=>{
  const params=new URLSearchParams(window.location.search);
  const article=params.get("article");
  if(article){setInitialArticle(article);setTab("articles");}
  else if(params.get("tab")==="proposals")setTab("proposals");
 },[]);
 const mergedInto=d?.merged_into_dossier_id;
 const {universes,referents,universeError,referentError}=useDossierCatalogues();
 return <div className="space-y-5"><Link href="/admin/editorial/dossiers" className="text-ratecard-blue underline">← Dossiers</Link>{error&&<p role="alert" className="text-red-700">{error}</p>}{!d?<p>Chargement…</p>:<><h1 className="text-2xl font-semibold">{d.title}</h1><p className="text-sm text-slate-500">Origine : {d.origin==="MANUAL"?"Création manuelle":"Weekly Review"}</p><div className="flex gap-2 items-center"><span>Statut : {d.status}</span>{!mergedInto&&<button className={button} disabled={busy} onClick={()=>{const status=d.status==="DISMISSED"?"ACTIVE":"DISMISSED";if(window.confirm(status==="ACTIVE"?"Restaurer ce dossier comme actif ?":"Écarter ce dossier sans supprimer son corpus ?"))void run(`${path}/status`,{status});}}>{d.status==="DISMISSED"?"Restaurer":"Dismiss"}</button>}</div>
 {mergedInto
  ? <p className="rounded-lg border bg-slate-50 p-3 text-sm">Ce dossier a été fusionné. <Link className="text-ratecard-blue underline" href={`/admin/editorial/dossiers/${encodeURIComponent(mergedInto)}`}>Ouvrir le dossier principal</Link></p>
  : <DossierMerge sourceId={id} sourceTitle={d.title} path={path} disabled={busy}/>}
 <nav className="flex flex-wrap gap-2">{[["overview","Synthèse"],["research","Cadrage et recherches"],["corpus","Corpus"],["proposals","Propositions"],["articles","Articles"],["timeframe","Time Frame"]].filter(([value])=>!mergedInto||value==="overview"||value==="corpus").map(([v,l])=><button key={v} className={`${button} ${tab===v?"bg-blue-50":""}`} onClick={()=>setTab(v)}>{l}</button>)}</nav><div hidden={tab!=="overview"}>{!mergedInto&&<div className="flex flex-wrap gap-2 mb-3"><button className={button} onClick={()=>setTab("research")}>Enrichir le dossier</button><button className={button} onClick={()=>setTab("corpus")}>Consulter le corpus</button><button className={button} onClick={()=>setTab("proposals")}>Accéder aux propositions</button></div>}<section className="space-y-3 rounded-xl border bg-white p-5"><label className="block">Titre<input className={field} disabled={busy||!!mergedInto} value={d.title} onChange={e=>setD({...d,title:e.target.value})}/></label><label className="block">Description<textarea className={field} disabled={busy||!!mergedInto} value={d.description??""} onChange={e=>setD({...d,description:e.target.value})}/></label><label className="block">Angle éditorial<textarea className={field} disabled={busy||!!mergedInto} value={d.angle??""} onChange={e=>setD({...d,angle:e.target.value})}/></label><label className="block">Suivi<select className={field} disabled={busy||!!mergedInto} value={d.status} onChange={e=>setD({...d,status:e.target.value})}><option value="ACTIVE">Actif</option><option value="PAUSED">En pause</option><option value="ARCHIVED">Archivé</option><option value="DISMISSED">Écarté</option></select></label><fieldset className="space-y-3 rounded-lg border p-3" disabled={busy||!!mergedInto}>
 <legend className="px-1 font-medium">Suivi éditorial</legend>
 <label className="block">Univers principal
  <select className={field} disabled={!universes} value={d.universe_id??""}
   onChange={event=>setD({...d,universe_id:event.target.value||null})}>
   <option value="">Aucun univers</option>
   {d.universe_id&&!universes?.some(item=>item.id_universe===d.universe_id)&&
    <option value={d.universe_id}>{d.universe_id}</option>}
   {universes?.map(item=><option key={item.id_universe} value={item.id_universe}>{item.label}</option>)}
  </select>
 </label>
 <label className="block">Référent GetCurator
  <select className={field} disabled={!referents} value={d.referent_user_id??""}
   onChange={event=>setD({...d,referent_user_id:event.target.value||null})}>
   <option value="">Aucun référent</option>
   {d.referent_user_id&&!referents?.some(item=>item.ID_USER===d.referent_user_id)&&
    <option value={d.referent_user_id}>{d.referent_user_id}</option>}
   {referents?.filter(item=>item.IS_ACTIVE!==false||item.ID_USER===d.referent_user_id).map(item=>
    <option key={item.ID_USER} value={item.ID_USER}>{referentLabel(item)}{item.IS_ACTIVE===false?" · Inactif":""}</option>)}
  </select>
 </label>
 {(universeError||referentError)&&<p role="status" className="text-sm text-red-700">{[universeError,referentError].filter(Boolean).join(" ")}</p>}
 <label className="block"><input type="checkbox" checked={d.monday_followup??false}
  onChange={event=>setD({...d,monday_followup:event.target.checked})}/> Suivi du lundi</label>
 <p className="text-sm text-slate-600">Le suivi hebdomadaire concerne les dossiers actifs qui ont activé ce réglage.</p>
 </fieldset>{!mergedInto&&<button className={button} disabled={busy||!d.title.trim()} onClick={()=>void run(path,{title:d.title,description:d.description??"",angle:d.angle??"",status:d.status,universe_id:d.universe_id??null,referent_user_id:d.referent_user_id??null,monday_followup:d.monday_followup??false})}>Enregistrer</button>}</section></div>{!mergedInto&&<div hidden={tab!=="research"}><DossierResearch key={id} path={path} title={d.title} description={`${d.description??""}
${d.angle??""}`} active={d.status==="ACTIVE"} onIntegrated={()=>{void api.get(path).then(setD).catch(e=>setError(String(e)));}}/></div>}<div hidden={tab!=="corpus"}><section className="rounded-xl border bg-white p-5 space-y-3"><h2 className="text-xl font-semibold">Corpus · {d.contents.length} contenus</h2><div className="flex gap-2">{["SELECTED","DISMISSED"].map(s=><button key={s} className={`${button} ${filter===s?"bg-blue-50":""}`} onClick={()=>setFilter(s)}>{s==="SELECTED"?"Sélectionnés":"Écartés"} · {d.contents.filter(c=>c.status===s).length}</button>)}</div>{d.contents.filter(c=>c.status===filter).map(c=><div key={c.id} className="flex justify-between gap-3 border-t pt-3"><div><Link href={`/admin/content/edit/${encodeURIComponent(c.id)}`} target="_blank" className="text-ratecard-blue underline">{c.title}</Link><p className="text-xs text-slate-500">{c.created_at} · {c.origin}</p></div>{!mergedInto&&<button className={button} disabled={busy} onClick={()=>void run(`${path}/contents/${encodeURIComponent(c.id)}`,{status:c.status==="SELECTED"?"DISMISSED":"SELECTED"})}>{c.status==="SELECTED"?"Dismiss":"Restaurer"}</button>}</div>)}</section>{!mergedInto&&d.contents.length===0&&<p className="text-sm text-slate-500">Aucune actualité dans le corpus. Vous pouvez ajouter des preuves documentaires ci-dessous ou lancer une recherche facultative.</p>}</div>{!mergedInto&&<div hidden={tab!=="corpus"}><DossierDocuments key={id} path={path} active={d.status==="ACTIVE"}/></div>}{!mergedInto&&<div hidden={tab!=="proposals"}><DossierProposals key={`${id}:${proposalRefresh}`} path={path} contents={d.contents}/></div>}
 {!mergedInto&&tab==="timeframe"&&<DossierTimeFrame path={path} active={d.status==="ACTIVE"}/>}
 {!mergedInto&&tab==="articles"&&<DossierArticles path={path} initialId={initialArticle} onProduced={()=>setProposalRefresh(value=>value+1)}/>}</>}</div>;
}
