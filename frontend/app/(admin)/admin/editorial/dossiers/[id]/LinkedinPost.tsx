"use client";

import {useRef,useState} from "react";
import {api} from "@/lib/api";

export type Post = {
  status:"DRAFT"|"VALIDATED";
  revision:number;
  text:string;
  article_url?:string|null;
};

const button="rounded-lg border px-3 py-2 text-sm disabled:opacity-50";
const field="mt-1 block w-full rounded border p-2";

export default function LinkedInPost({url,initialPost}:{url:string;initialPost?:Post|null}){
  const [post,setPost]=useState(initialPost);
  const [text,setText]=useState(initialPost?.text??"");
  const [link,setLink]=useState(initialPost?.article_url??"");
  const [busy,setBusy]=useState(false);
  const [notice,setNotice]=useState("");
  const [error,setError]=useState("");
  const pending=useRef(false);
  const validated=post?.status==="VALIDATED";

  async function submit(validate=false){
    if(pending.current||validated)return;
    if(post&&(!text.trim()||(validate&&!window.confirm("Valider cette version du post LinkedIn ?"))))return;
    pending.current=true;
    setBusy(true);setError("");setNotice("");
    try{
      const next:Post=post?await api.post(url,{text,article_url:link,revision:post.revision,validate})
        :await api.post(`${url}/generate`,{});
      setPost(next);setText(next.text);setLink(next.article_url??"");
      setNotice(validate?"Post validé.":post?"Brouillon enregistré.":"Brouillon généré.");
    }catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{pending.current=false;setBusy(false);}
  }

  async function copy(){
    setError("");setNotice("");
    try{
      await navigator.clipboard.writeText([text.trim(),link.trim()].filter(Boolean).join("\n\n"));
      setNotice("Post copié.");
    }catch{setError("La copie automatique est indisponible. Tu peux sélectionner le texte du post.");}
  }

  return <section className="space-y-3 rounded-xl border p-4">
    <h3 className="text-lg font-semibold">Post LinkedIn</h3>
    {notice&&<p role="status">{notice}</p>}
    {error&&<p role="alert" className="text-red-700">{error}</p>}
    {!post?<button type="button" className={button} disabled={busy} onClick={()=>void submit()}>
      {busy?"Génération en cours…":"Générer le brouillon LinkedIn"}
    </button>:<>
      <p className="text-sm text-slate-600">{validated?"Validé":"Brouillon"}</p>
      <label className="block">Texte du post
        <textarea className={field} rows={10} maxLength={2400} value={text} readOnly={validated||busy}
          onChange={event=>setText(event.target.value)}/>
      </label>
      <label className="block">Lien public de l’article (facultatif)
        <input className={field} type="url" maxLength={1024} value={link} readOnly={validated||busy}
          onChange={event=>setLink(event.target.value)}/>
      </label>
      <div className="flex flex-wrap gap-2">
        {validated?<button type="button" className={button} onClick={()=>void copy()}>Copier le post</button>:<>
          <button type="button" className={button} disabled={busy||!text.trim()}
            onClick={()=>void submit()}>Enregistrer le brouillon</button>
          <button type="button" className={button} disabled={busy||!text.trim()}
            onClick={()=>void submit(true)}>Valider le post</button>
        </>}
      </div>
    </>}
  </section>;
}
