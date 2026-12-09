"use client";

import {useEffect, useRef, useState} from "react";
import {api} from "@/lib/api";
import LinkedInPost, {type Post} from "./LinkedInPost";

type Proposal = {
  id: string;
  title: string;
  angle: string;
  rationale?: string;
  format: string;
  status: string;
  production_type?: string | null;
  knowledge_analysis?: {article_brief?: Partial<Brief>};
};
type Brief = {reader: string; thesis: string; implications: string};
type Source = {ref: string; title: string; url?: string | null; page?: number | null};
type PreviousVersion = {
  revision: number; title: string; body: string; excerpt?: string|null; summary?: string[]|null;
  status?: "DRAFT"|"VALIDATED"|null; linkedin_post?: Post|null;
};
type Article = {
  revision: number;
  status: "DRAFT" | "VALIDATED";
  title: string;
  body: string;
  sources: Source[];
  summary?: string[]|null;
  excerpt?: string|null;
  linkedin_post?: Post|null;
  referent?: {name?: string|null; organization?: string|null}|null;
  previous_versions?: PreviousVersion[];
};
type Response = {proposal: Proposal; article: Article | null};

const button = "rounded-lg border px-3 py-2 text-sm disabled:opacity-50";
const field = "mt-1 block w-full rounded border p-2";

function proposalBrief(proposal: Proposal): Brief {
  const suggested = proposal.knowledge_analysis?.article_brief;
  return {reader: suggested?.reader ?? "", thesis: suggested?.thesis || proposal.angle || "",
    implications: suggested?.implications ?? ""};
}

export default function DossierArticles({path, onProduced, initialId = ""}: {path: string; onProduced: () => void; initialId?: string}) {
  const [proposals, setProposals] = useState<Proposal[]>();
  const [selectedId, setSelectedId] = useState(initialId);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    void api.get(`${path}/proposals`).then(({proposals}: {proposals: Proposal[]}) => {
      if (active) {
        setProposals(proposals.filter(p => p.format === "ARTICLE" &&
          (p.status === "RETAINED" || p.production_type === "ARTICLE")));
      }
    }).catch((e: unknown) => {if (active) setError(String(e));});
    return () => {active = false;};
  }, [path]);

  return (
    <section className="space-y-4 rounded-xl border bg-white p-5">
      <h2 className="text-xl font-semibold">Produire un article</h2>
      {error ? <p role="alert" className="text-red-700">{error}</p> : !proposals ? (
        <p role="status">Chargement des propositions…</p>
      ) : proposals.length === 0 ? (
        <p>Retiens une proposition de format Article dans l’onglet Propositions pour commencer.</p>
      ) : (
        <>
          <label className="block">
            Proposition
            <select className={field} value={selectedId} onChange={event => setSelectedId(event.target.value)}>
              <option value="">Choisir une proposition</option>
              {proposals.map(p => <option key={p.id} value={p.id}>{p.title}</option>)}
            </select>
          </label>
          {selectedId && <ArticleEditor key={selectedId}
            url={`${path}/proposals/${encodeURIComponent(selectedId)}/article`} onProduced={onProduced}/>}
        </>
      )}
    </section>
  );
}

function ArticleEditor({url, onProduced}: {url: string; onProduced: () => void}) {
  const [result, setResult] = useState<Response>();
  const [brief, setBrief] = useState<Brief>({reader: "", thesis: "", implications: ""});
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [excerpt, setExcerpt] = useState("");
  const [summary, setSummary] = useState(["", ""]);
  const [preview, setPreview] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [reload, setReload] = useState(0);
  const [notice, setNotice] = useState("");
  const [regenerating, setRegenerating] = useState(false);
  const pending = useRef(false);

  function apply(response: Response) {
    setResult(response);
    setTitle(response.article?.title ?? "");
    setBody(response.article?.body ?? "");
    setExcerpt(response.article?.excerpt ?? "");
    setSummary(response.article?.summary ?? ["", ""]);
  }

  useEffect(() => {
    let active = true;
    void api.get(url).then((response: Response) => {
      if (!active) return;
      apply(response);
      setBrief(proposalBrief(response.proposal));
    }).catch((e: unknown) => {if (active) setError(String(e));});
    return () => {active = false;};
  }, [url, reload]);

  async function submit(endpoint: string, payload: object, message: string, action?: "generate" | "brief") {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response: Response = await api.post(endpoint, payload);
      apply(response);
      if (action === "brief") setBrief(proposalBrief(response.proposal));
      setNotice(message);
      if (action === "generate") onProduced();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  }

  const saved = result?.article;
  const dirty = !!saved && (title !== saved.title || body !== saved.body || excerpt !== (saved.excerpt ?? "") ||
    summary.join("\n") !== (saved.summary ?? ["", ""]).join("\n"));
  const retry = <button type="button" className={button} disabled={busy} onClick={() => {
    if (dirty &&
      !window.confirm("Recharger la version enregistrée et abandonner les modifications locales ?")) return;
    setError("");
    setReload(value => value + 1);
  }}>Recharger l’article</button>;
  const alert = error && <div role="alert" className="space-y-2 text-red-700"><p>{error}</p>{retry}</div>;
  if (!result) return alert || <p role="status">Chargement de l’article…</p>;

  const article = result.article;
  const storedBrief = result.proposal.knowledge_analysis?.article_brief;
  const hasFullBrief = !!(storedBrief?.reader?.trim() && storedBrief?.thesis?.trim() && storedBrief?.implications?.trim());
  if (!article) return (
    <form className="space-y-3" onSubmit={event => {
      event.preventDefault();
      void submit(`${url}/generate`, brief, "Brouillon généré.", "generate");
    }}>
      {alert}
      {notice && <p role="status">{notice}</p>}
      {result.proposal.rationale&&<p className="text-sm text-slate-600">{result.proposal.rationale}</p>}
      {!hasFullBrief && <button type="button" className={button} disabled={busy} onClick={() => {
        const original = proposalBrief(result.proposal);
        if ((brief.reader !== original.reader || brief.thesis !== original.thesis ||
          brief.implications !== original.implications) &&
          !window.confirm("Remplacer les modifications locales par un brief proposé par le LLM ?")) return;
        void submit(`${url}/brief`, {}, "Brief proposé. Tu peux le reprendre ou l’ajuster.", "brief");
      }}>Proposer le brief avec l’IA</button>}
      <label className="block">Lecteur visé
        <input className={field} required maxLength={1000} disabled={busy} value={brief.reader}
          onChange={e => setBrief({...brief, reader: e.target.value})}/>
      </label>
      <label className="block">Thèse à défendre
        <textarea className={field} required maxLength={2000} disabled={busy} value={brief.thesis}
          onChange={e => setBrief({...brief, thesis: e.target.value})}/>
      </label>
      <label className="block">Implications à examiner
        <textarea className={field} required maxLength={3000} disabled={busy} value={brief.implications}
          onChange={e => setBrief({...brief, implications: e.target.value})}/>
      </label>
      <button className={button} disabled={busy || !brief.reader.trim() || !brief.thesis.trim() || !brief.implications.trim()}>
        {busy ? "Génération en cours…" : "Générer le brouillon"}
      </button>
    </form>
  );

  const validated = article.status === "VALIDATED";
  const hasPreviousPost = article.previous_versions?.some(version=>version.linkedin_post) ?? false;
  async function regenerate(revision: number) {
    if (pending.current) return;
    if (validated && !window.confirm(
      "La nouvelle version sera un brouillon à valider. La version écrite et son éventuel post LinkedIn resteront dans l’historique. Continuer ?"
    )) return;
    if (dirty &&
      !window.confirm("Les modifications non enregistrées seront perdues. Générer une nouvelle version ?")) return;
    setRegenerating(true);
    try {
      await submit(`${url}/regenerate`, {revision}, "Nouvelle version générée. La version précédente reste consultable.");
    } finally {
      setRegenerating(false);
    }
  }
  function save(validate: boolean) {
    if (busy || validated || !title.trim() || !body.trim()) return;
    if (validate && !window.confirm("Valider cette version de l’article ?")) return;
    if (article?.excerpt && !excerpt.trim()) {
      setError("Renseigne l’extrait de l’article.");
      return;
    }
    const hasSummary = summary.some(sentence=>sentence.trim());
    if ((validate || hasSummary) && !summary.every(sentence=>sentence.trim())) {
      setError("Renseigne les deux phrases du Summary.");
      return;
    }
    void submit(url, {title, body, revision: article!.revision, validate,
      ...(hasSummary ? {summary} : {}), ...(excerpt.trim() ? {excerpt:excerpt.trim()} : {})},
      validate ? "Article validé." : "Brouillon enregistré.");
  }
  return (
    <div className="space-y-3">
      {alert}
      {notice && <p role="status">{notice}</p>}
      <p className="text-sm text-slate-600">{validated ? "Validé" : "Brouillon"} · Version {article.revision}</p>
      {article.referent?.name&&<p className="text-sm">Référent : {article.referent.name}{article.referent.organization&&` · ${article.referent.organization}`}</p>}
      <button type="button" className={button} aria-pressed={preview} onClick={()=>setPreview(value=>!value)}>
        {preview?"Revenir au texte":"Aperçu mis en page"}
      </button>
      <a href="#article-linkedin" className="ml-3 text-sm text-ratecard-blue underline">Accéder au post LinkedIn</a>
      {preview ? <div className="space-y-4 rounded-lg border p-5">
        <h3 className="text-2xl font-semibold">{title}</h3>
        <SummaryPreview summary={summary}/>
        {excerpt&&<p className="text-sm text-slate-600"><strong>Excerpt</strong> · {excerpt}</p>}
        <ArticlePreview body={body}/>
      </div> : <>
      <label className="block">Titre
        <input className={field} maxLength={500} readOnly={validated || busy} value={title}
          onChange={e => setTitle(e.target.value)}/>
      </label>
      <label className="block">Excerpt
        <input className={field} maxLength={220} readOnly={validated||busy} value={excerpt}
          onChange={event=>setExcerpt(event.target.value)} />
      </label>
      <fieldset className="space-y-2">
        <legend className="font-semibold">Summary</legend>
        {summary.map((sentence,index)=><label className="block" key={index}>Phrase {index+1}
          <input className={field} maxLength={240} readOnly={validated||busy} value={sentence}
            onChange={event=>setSummary(summary.map((previous,i)=>i===index?event.target.value:previous))}/>
        </label>)}
      </fieldset>
      <label className="block">Article (Markdown)
        <textarea className={field} rows={18} maxLength={30000} readOnly={validated || busy} value={body}
          onChange={e => setBody(e.target.value)}/>
      </label>
      </>}
      <details>
        <summary className="cursor-pointer">Sources du brouillon</summary>
        <ul className="mt-2 space-y-1">
          {article.sources.map(source => (
            <li key={source.ref}>
              [{source.ref}] {source.url && /^https?:\/\//i.test(source.url) ? (
                <a className="underline" href={source.url} target="_blank" rel="noreferrer">{source.title}</a>
              ) : source.title}
              {source.page != null && ` · page ${source.page}`}
            </li>
          ))}
        </ul>
      </details>
      {!!article.previous_versions?.length && <details>
        <summary className="cursor-pointer">Versions précédentes</summary>
        {[...article.previous_versions].reverse().map(version => (
          <details className="mt-2 rounded border p-3" key={version.revision}>
            <summary className="cursor-pointer">Version {version.revision}{version.status==="VALIDATED"?" · Validée":""} · {version.title}</summary>
            <SummaryPreview summary={version.summary??[]}/>
            {version.excerpt&&<p className="text-sm text-slate-600">{version.excerpt}</p>}
            <ArticlePreview body={version.body}/>
            {version.linkedin_post&&<details className="mt-3 border-t pt-2">
              <summary className="cursor-pointer">Post LinkedIn de cette version{version.linkedin_post.status==="VALIDATED"?" · Validé":""}</summary>
              <p className="whitespace-pre-wrap">{version.linkedin_post.text}</p>
              {version.linkedin_post.article_url&&<p className="break-all">{version.linkedin_post.article_url}</p>}
            </details>}
          </details>
        ))}
      </details>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className={button} disabled={busy} onClick={() => void regenerate(article.revision)}>
          {regenerating ? "Génération en cours…" : "Générer une nouvelle version"}
        </button>
        {!validated&&<>
        <button type="button" className={button} disabled={busy || !title.trim() || !body.trim()}
          onClick={() => save(false)}>Enregistrer le brouillon</button>
        <button type="button" className={button} disabled={busy || !title.trim() || !body.trim()}
          onClick={() => save(true)}>Valider l’article</button>
        </>}
      </div>
      <div id="article-linkedin" className="scroll-mt-4">
        {validated ? (
          <LinkedInPost key={article.revision} url={`${url}/linkedin`} initialPost={article.linkedin_post}/>
        ) : (
          <section className="space-y-2 rounded-xl border p-4">
            <h3 className="text-lg font-semibold">Post LinkedIn</h3>
            <p className="text-sm text-slate-600">Valide cette version de l’article pour préparer son post LinkedIn.</p>
            {hasPreviousPost&&<p className="text-sm text-slate-600">
              Le post de la version précédente reste consultable dans <strong>Versions précédentes</strong>.
            </p>}
          </section>
        )}
      </div>
    </div>
  );
}

function SummaryPreview({summary}:{summary:string[]}) {
  const text=summary.filter(sentence=>sentence.trim()).join(" ");
  return text?<p className="rounded bg-slate-50 p-3 font-semibold">{text}</p>:null;
}

function inline(text:string) {
  return text.split(/(\*\*[^*]+\*\*|\*[^*]+\*)/g).map((part,i)=>{
    if(part.startsWith("**")&&part.endsWith("**"))return <strong key={i}>{part.slice(2,-2)}</strong>;
    if(part.startsWith("*")&&part.endsWith("*"))return <em key={i}>{part.slice(1,-1)}</em>;
    return part;
  });
}

const headingPattern = /^[ \t\u00a0]*(#{1,6})[ \t\u00a0]+(.+)$/;

function ArticlePreview({body}:{body:string}) {
  const blocks = body
    .replace(/\r\n?/g, "\n")
    .replace(/\\([*#])/g, "$1")
    .replace(/\\(?=\n|$)/g, "")
    .replace(/(^|\n)([ \t\u00a0]*#{1,6}[ \t\u00a0]+[^\n]+)/g, "$1\n$2\n")
    .split(/\n[ \t\u00a0]*\n/);

  return <div className="space-y-3">{blocks.filter(block=>block.trim()).map((block,i)=>{
    const lines=block.trim().split("\n");
    if(lines.every(line=>/^[-*] /.test(line))){
      return <ul key={i} className="list-disc space-y-1 pl-6">{lines.map((line,j)=><li key={j}>{inline(line.slice(2))}</li>)}</ul>;
    }
    if(lines.every(line=>/^\d+\. /.test(line))){
      return <ol key={i} className="list-decimal space-y-1 pl-6">{lines.map((line,j)=><li key={j}>{inline(line.replace(/^\d+\. /,""))}</li>)}</ol>;
    }
    return <div key={i} className="space-y-1">{lines.map((line,j)=>{
      const heading = headingPattern.exec(line);
      return heading
        ? <h4 key={j} className="pt-2 text-lg font-semibold">{inline(heading[2].replace(/[ \t]+#+[ \t]*$/, ""))}</h4>
        : <p key={j}>{inline(line)}</p>;
    })}</div>;
  })}</div>;
}
