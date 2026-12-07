"use client";
import {useEffect,useState} from "react";
import {api} from "@/lib/api";
import type {TouchContentDecision,TouchDocumentReference} from "@/types/touch";
type Context={study:{title:string;angle:string;instructions:string;language:string;status:string;production_id:string;content_ids:string[];document_references:TouchDocumentReference[]};decisions:TouchContentDecision[];ready:boolean;error:string|null;total:number;completed:number};
export default function EditorialStudyPage(){
 const [path,setPath]=useState(""),[ctx,setCtx]=useState<Context|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState("");
 useEffect(()=>{const p=new URLSearchParams(window.location.search).get("path")||"";if(!/^\/editorial\/dossiers\/[a-f0-9-]+\/proposals\/[a-f0-9-]+\/study$/i.test(p)){setError("Étude invalide.");return;}setPath(p);api.get(p+"/context").then(setCtx).catch(e=>setError(String(e)));},[]);
 async function extract(){setBusy(true);setError("");try{setCtx(await api.post(path+"/contributions",{}));}catch(e){setError(String(e));}finally{setBusy(false);}}
 return <main className="space-y-4 p-6"><h1 className="text-2xl font-semibold">Editorial Study</h1>{error&&<p role="alert" className="text-red-700">{error}</p>}{ctx&&<><h2 className="text-xl">{ctx.study.title}</h2><p>{ctx.study.angle}</p><p>{ctx.study.instructions}</p><p>{ctx.completed}/{ctx.total} articles traités · {ctx.study.document_references.length} preuves PDF</p>{ctx.error&&<p role="alert" className="text-red-700">{ctx.error}</p>}{!ctx.ready&&ctx.study.status==="IN_PRODUCTION"&&<button className="rounded border px-4 py-2" disabled={busy} onClick={()=>void extract()}>{busy?"Extraction en cours…": "Extraire / reprendre le prochain lot"}</button>}{ctx.ready&&<p>Corpus prêt. Construction du Notebook : raccordement 6B.3.</p>}{ctx.decisions.map(d=><details key={d.content_id}><summary>{d.content_id} · {d.key_contributions.length} contributions</summary><ul className="list-disc pl-6">{d.key_contributions.map((c,i)=><li key={i}>{c}</li>)}</ul></details>)}</>}</main>;
}
