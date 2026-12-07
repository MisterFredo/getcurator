"use client";
import {useEffect,useState,useMemo} from "react";
import {api} from "@/lib/api";
import {useTouchGuidedResearch} from "@/hooks/useTouchGuidedResearch";
import TouchGuidedResearch,{type TouchGuidedResolvedEntityGroups} from "@/components/admin/touch/TouchGuidedResearch";
import TouchResearchForm from "@/components/admin/touch/TouchResearchForm";
import TouchResearchModeChoice from "@/components/admin/touch/TouchResearchModeChoice";
import TouchCandidateList from "@/components/admin/touch/TouchCandidateList";
import TouchCandidateCard from "@/components/admin/touch/TouchCandidateCard";
import TouchResearchCoverage from "@/components/admin/touch/TouchResearchCoverage";
import type {SelectOption} from "@/components/ui/SearchableMultiSelect";
import type {
  TouchResearchBrief,
  TouchSearchResult,
  TouchGuidedResearchPlan,
  TouchConversationMessage,
  TouchResearchMode,
  TouchEntityType,
} from "@/types/touch";
type Job={id:string;status:string;brief:TouchResearchBrief;result?:TouchSearchResult;selected:string[];dismissed:string[];error?:string;integrated_count?:number};
type Summary={id:string;status:string;query:string;created_at:string;integrated_count?:string};
type PlanState={plan:TouchGuidedResearchPlan;history:TouchConversationMessage[]};
const btn="rounded-lg border px-3 py-2 text-sm disabled:opacity-40";
function options(rows:unknown,kind:string):SelectOption[]{if(!Array.isArray(rows))return [];return rows.flatMap(r=>{const id=r.id??r[`id_${kind}`]??r[`ID_${kind.toUpperCase()}`];const label=r.label??r.name??r.canonical_label??r.NAME;return typeof id==='string'&&typeof label==='string'?[{id,label}]:[];});}
const refs=(kind:TouchEntityType,values:SelectOption[])=>values.map(v=>({entity_type:kind,entity_id:v.id,entity_label:v.label}));
const startDate=(s:string)=>s?`${s}T00:00:00Z`:null;
function endDate(s:string){if(!s)return null;const d=new Date(`${s}T00:00:00Z`);d.setUTCDate(d.getUTCDate()+1);return d.toISOString();}
export default function DossierResearch({path,title,description,active,onIntegrated}:{path:string;title:string;description:string;active:boolean;onIntegrated:()=>void}){
 const guided=useTouchGuidedResearch();const [mode,setMode]=useState<TouchResearchMode|null>(null),[query,setQuery]=useState(`${title}\n${description}`),[from,setFrom]=useState(''),[to,setTo]=useState(''),[language,setLanguage]=useState('fr');
 const [companies,setCompanies]=useState<SelectOption[]>([]),[solutions,setSolutions]=useState<SelectOption[]>([]),[topics,setTopics]=useState<SelectOption[]>([]),[co,setCo]=useState<SelectOption[]>([]),[so,setSo]=useState<SelectOption[]>([]),[toOpts,setToOpts]=useState<SelectOption[]>([]);
 const [history,setHistory]=useState<Summary[]>([]),[job,setJob]=useState<Job|null>(null),[plan,setPlan]=useState<PlanState|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [selected,setSelected]=useState<string[]>([]),[dismissed,setDismissed]=useState<string[]>([]),[ready,setReady]=useState(false);
 const searches=`${path}/searches`;
 const running=job?.status==='QUEUED'||job?.status==='RUNNING';const pending=history.some(x=>['QUEUED','RUNNING'].includes(x.status));
 const editable=active&&!busy&&!!job&&['COMPLETED','PARTIAL'].includes(job.status);
 function apply(j:Job){setJob(j);setSelected(j.selected);setDismissed(j.dismissed);}
 async function refresh(){const r=await api.get(searches);setHistory(r.searches);return r.searches as Summary[];}
 useEffect(()=>{let alive=true;void (async()=>{try{const [h,p,c,s,t]=await Promise.all([api.get(searches),api.get(`${path}/research-plan`),api.get('/company/list'),api.get('/solution/list'),api.get('/topic/list')]);if(!alive)return;setHistory(h.searches);setPlan(p.state);if(p.state){guided.restoreGuidedResearch(p.state.plan,p.state.history);const entities=p.state.plan.resolved_entities as TouchGuidedResearchPlan["resolved_entities"];const opts=(kind:TouchEntityType)=>entities.filter(e=>e.entity_type===kind).map(e=>({id:e.entity_id,label:e.entity_label}));setCompanies(opts("company"));setSolutions(opts("solution"));setTopics(opts("topic"));}setCo(options(c.companies,'company'));setSo(options(s.solutions,'solution'));setToOpts(options(t.topics,'topic'));const current=(h.searches as Summary[]).find(x=>['QUEUED','RUNNING'].includes(x.status));if(current){const j=await api.get(`${searches}/${current.id}`);if(alive)apply(j);}if(alive)setReady(true);}catch(e){if(alive)setError(String(e));}})();return()=>{alive=false;};},[path]);
 useEffect(()=>{if(!running||!job)return;let alive=true;let inFlight=false;const timer=setInterval(async()=>{if(inFlight)return;inFlight=true;try{const j:Job=await api.get(`${searches}/${job.id}`);if(alive){apply(j);if(!['QUEUED','RUNNING'].includes(j.status))await refresh();}}catch(e){if(alive)setError(String(e));}finally{inFlight=false;}},5000);return()=>{alive=false;clearInterval(timer);};},[searches,job?.id,running]);
 async function act(fn:()=>Promise<void>){setBusy(true);setError('');try{await fn();}catch(e){setError(String(e));}finally{setBusy(false);}}
 function brief(q:string,entities:TouchGuidedResolvedEntityGroups):TouchResearchBrief{return {query:q,output_language:language,period_start:startDate(from),period_end:endDate(to),...entities,prepared_interpretation:null,conversation_history:[],selected_content_ids:[],dismissed_content_ids:[],previously_proposed_content_ids:[]};}
 async function launch(b:TouchResearchBrief){if(from&&to&&from>to)throw new Error('Période invalide');apply(await api.post(searches,b));await refresh();}
 function guidedLaunch(p:TouchGuidedResearchPlan,e:TouchGuidedResolvedEntityGroups){void act(async()=>{const saved={plan:p,history:guided.conversationHistory};await api.post(`${path}/research-plan`,saved);setPlan(saved);const b=brief(p.central_question||p.subject,e);b.period_start=startDate(from)??p.period_start;b.period_end=endDate(to)??p.period_end;b.conversation_history=saved.history;b.prepared_interpretation={subject:p.subject,objective:p.objective,central_question:p.central_question,research_type:p.research_type,scope_summary:p.scope_summary,target_context:p.target_context,organization_mode:p.research_type==='EVOLUTION'?'CHRONOLOGICAL':'THEMATIC',time_granularity:'AUTO',geographies:p.geographies,axes:p.axes,assumptions:p.assumptions,editorial_cautions:p.editorial_cautions,missing_information:p.missing_information,...e,search_terms:p.search_terms,related_angles:p.related_angles,response_message:''};await launch(b);});}
 const decisions=useMemo(()=>new Map((job?.result?.evaluation.decisions??[]).map(d=>[d.content_id,d])),[job?.result]);
 const candidates=job?.result?.candidates??[];
 function toggle(id:string){if(editable)setSelected(s=>s.includes(id)?s.filter(x=>x!==id):[...s,id]);}
 function dismiss(id:string){if(editable){setSelected(s=>s.filter(x=>x!==id));setDismissed(s=>Array.from(new Set([...s,id])));}}
 function restore(id:string){if(editable)setDismissed(s=>s.filter(x=>x!==id));}
 const open=(id:string)=>window.open(`/admin/content/edit/${encodeURIComponent(id)}`,'_blank','noopener,noreferrer');
 const shared={companyOptions:co,solutionOptions:so,topicOptions:toOpts,selectedCompanies:companies,selectedSolutions:solutions,selectedTopics:topics,onCompaniesChange:setCompanies,onSolutionsChange:setSolutions,onTopicsChange:setTopics,periodStart:from,periodEnd:to,onPeriodStartChange:setFrom,onPeriodEndChange:setTo};
 return <section className="space-y-4"><h2 className="text-xl font-semibold">Recherches Actualité</h2>{error&&<p role="alert" className="text-red-700">{error}</p>}{plan&&<details className="rounded border p-3"><summary>Cadrage permanent : {plan.plan.subject}</summary><p>{plan.plan.central_question}</p><p>{plan.plan.scope_summary}</p>{plan.plan.axes.map(a=><p key={a.axis_id}>{a.label} — {a.objective}</p>)}</details>}
 <div className="space-y-2">{history.map(h=><button key={h.id} disabled={busy||running} className={`${btn} block w-full text-left`} onClick={()=>void act(async()=>apply(await api.get(`${searches}/${h.id}`)))}>{h.status} · {h.query} · {h.created_at}</button>)}</div>
 {job&&<div className="rounded border p-4 space-y-3"><p>Recherche : {job.status} {job.integrated_count!==undefined?`· ${job.integrated_count} intégrés`:''}</p>{job.error&&<p>{job.error}</p>}{['QUEUED','RUNNING','FAILED'].includes(job.status)&&<button className={btn} disabled={busy} onClick={()=>void act(async()=>{apply(await api.post(`${searches}/${job.id}/resume`,{}));await refresh();})}>Reprendre / actualiser</button>}
 {job.result&&<><p>{candidates.length} candidats · {decisions.size} évalués · {selected.length} sélectionnés · {dismissed.length} écartés</p>{job.result.errors.map((e,i)=><p key={i} className="text-amber-700">{e}</p>)}{job.result.used_fallback?<p className="text-amber-700">Fallback : couverture à vérifier.</p>:<TouchResearchCoverage consolidation={job.result.consolidation} onFollowUp={q=>{setQuery(q);setMode('DIRECT');}}/>}<TouchCandidateList candidates={candidates} decisionsByContentId={decisions} selectedContentIds={selected} dismissedContentIds={dismissed} onToggleContent={toggle} onDismissContent={dismiss} onRestoreContent={restore} onOpenContent={open}/><details><summary>Écartés / hors périmètre</summary>{candidates.filter(c=>dismissed.includes(c.content_id)||decisions.get(c.content_id)?.relevance==='OUT_OF_SCOPE').map(c=><TouchCandidateCard key={c.content_id} candidate={c} decision={decisions.get(c.content_id)??null} selected={selected.includes(c.content_id)} dismissed={dismissed.includes(c.content_id)} onToggle={()=>toggle(c.content_id)} onDismiss={()=>dismiss(c.content_id)} onRestore={()=>restore(c.content_id)} onOpen={()=>open(c.content_id)}/>)}</details><div className="sticky bottom-0 bg-white border p-3 flex gap-3"><button className={btn} disabled={!editable} onClick={()=>void act(async()=>apply(await api.post(`${searches}/${job.id}/selection`,{selected,dismissed})))}>Enregistrer la sélection</button><button className={btn} disabled={!editable} onClick={()=>void act(async()=>{await api.post(`${searches}/${job.id}/selection`,{selected,dismissed});apply(await api.post(`${searches}/${job.id}/validate`,{}));await refresh();onIntegrated();})}>Intégrer au dossier ({selected.length})</button></div></> }</div>}
 {active&&ready&&!running&&!pending&&<><label>Langue <select value={language} onChange={e=>setLanguage(e.target.value)}><option value="fr">FR</option><option value="en">EN</option></select></label><TouchResearchModeChoice value={mode} onChange={setMode} disabled={busy}/>{mode==='DIRECT'&&<TouchResearchForm {...shared} query={query} onQueryChange={setQuery} loading={busy} hasResearch={history.length>0} onReset={()=>setQuery(title)} onSubmit={()=>void act(()=>launch(brief(query,{companies:refs('company',companies),solutions:refs('solution',solutions),topics:refs('topic',topics)})))}/>}{mode==='GUIDED'&&<TouchGuidedResearch {...shared} dossierMode initialMessage={`${title}\n${description}`} outputLanguage={language} guided={guided} validating={busy} onValidatePlan={guidedLaunch} onReset={guided.resetGuidedResearch}/>}</>}
 </section>;
}
