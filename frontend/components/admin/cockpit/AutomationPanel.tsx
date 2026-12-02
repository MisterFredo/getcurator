"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";

type Kind = "web" | "brightdata" | "editorial" | "digests" | "monthly";
type Summary = { id: string; kind: Kind; period: string; status: string; updated_at: string };
type Item = { id: string; name?: string; status: string; error?: string; message?: string;
  production_id?: string; presentation_url?: string; media_job_id?: string;
  source_errors?: { id: string; name?: string; error?: string }[] };
type Job = Summary & { items: Item[]; counts: Record<string, number>;
  preflight: Record<string, { status: string; error?: string; job_id?: string }> };
const NAMES: Record<Kind, string> = { web: "Discovery hors LinkedIn", brightdata: "Discovery Bright Data",
  editorial: "Éditoriaux de la semaine", digests: "Digests · Utilisateurs et experts", monthly: "Monthly · Utilisateurs et experts" };
const LABELS: Record<string, string> = { QUEUED: "En file", RUNNING: "En cours", WAITING: "En attente",
  COMPLETE: "Terminé", PARTIAL: "Terminé avec blocages", NEEDS_ATTENTION: "Intervention nécessaire",
  DONE: "Terminé", SKIPPED: "Non traité", BLOCKED: "Intervention nécessaire", PENDING: "À traiter", SUBMITTING: "Génération en cours" };
const BTN = "rounded border px-3 py-2 text-sm disabled:opacity-50";
const KINDS: Kind[] = ["web", "brightdata", "editorial", "digests", "monthly"];
const message = (error: unknown) => error instanceof Error ? error.message : "Suivi indisponible.";

export default function AutomationPanel() {
  const [rows, setRows] = useState<Summary[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [selected, setSelected] = useState<Job | null>(null);
  const [kind, setKind] = useState<Kind>("digests");
  const [period, setPeriod] = useState("");
  const [heartbeat, setHeartbeat] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const actionLock = useRef(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    async function read() {
      try {
        const result = await api.get("/cockpit/automation/jobs?limit=100");
        if (!active) return;
        setRows(result.jobs ?? []);
        setHeartbeat(result.scheduler?.at ?? null);
        if (selectedId) {
          const detail = await api.get(`/cockpit/automation/jobs/${encodeURIComponent(selectedId)}`);
          if (active) setSelected(detail.job);
        }
        if (active) setError("");
      } catch (e) { if (active) setError(message(e)); }
      finally { if (active) timer = setTimeout(() => void read(), 10000); }
    }
    void read();
    return () => { active = false; clearTimeout(timer); };
  }, [selectedId, reload]);

  async function act(resume = false) {
    if (actionLock.current || (resume && !selectedId)) return;
    actionLock.current = true; setBusy(true); setError(""); setNotice("");
    try {
      const result = resume
        ? await api.post(`/cockpit/automation/jobs/${encodeURIComponent(selectedId)}/resume`, {})
        : await api.post("/cockpit/automation/jobs", { kind, ...(period.trim() ? { period: period.trim() } : {}) });
      setSelectedId(result.job.id); setSelected(null); setNotice(result.message || "Traitement enregistré.");
      setReload(value => value + 1);
    } catch (e) { setError(message(e)); }
    finally { actionLock.current = false; setBusy(false); }
  }

  return <section className="space-y-4 rounded-xl border bg-white p-6">
    <header><h2 className="text-xl font-semibold">Traitements serveur et planning</h2>
      <p className="mt-1 text-sm text-gray-600">Collecte uniquement pour Discovery. Éditoriaux, Digests et Monthly reprennent leurs étapes sauvegardées. Survey reste à la demande.</p>
      <p className="mt-2 text-xs text-gray-500">{heartbeat ? `Dernier passage planifié : ${new Date(heartbeat).toLocaleString("fr-FR", { timeZone: "Europe/Paris" })} (Paris)` : "Aucun passage planifié enregistré. Les lancements manuels restent possibles."}</p>
    </header>
    <div className="flex flex-wrap items-end gap-3">
      <label className="text-sm">Action<select className="mt-1 block rounded border p-2" value={kind} onChange={e => { setKind(e.target.value as Kind); setPeriod(""); }} disabled={busy}>
        {KINDS.map(value => <option key={value} value={value}>{NAMES[value]}</option>)}
      </select></label>
      <label className="text-sm">Période facultative<input className="mt-1 block rounded border p-2" value={period} disabled={busy} onChange={e => setPeriod(e.target.value)} placeholder={kind === "monthly" ? "YYYY-MM" : "YYYY-MM-DD"}/></label>
      <button className={`${BTN} bg-ratecard-blue text-white`} disabled={busy} onClick={() => void act()}>Lancer / ouvrir le lot</button>
      <button className={BTN} onClick={() => setReload(value => value + 1)}>Actualiser le suivi</button>
    </div>
    <p className="text-xs text-gray-500">Sans période : dernière échéance due. Pour Éditorial et Digest, indiquer le lundi de la semaine terminée ; pour Bright Data, le lundi de la semaine de collecte. Un lot déjà enregistré n’est pas recréé.</p>
    {notice && <p role="status" className="text-sm text-green-700">{notice}</p>}
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr className="border-b"><th className="p-2">Action</th><th className="p-2">Période</th><th className="p-2">État</th><th className="p-2">Suivi</th></tr></thead>
      <tbody>{rows.map(row => <tr key={row.id} className="border-b"><td className="p-2">{NAMES[row.kind]}</td><td className="p-2">{row.period}</td><td className="p-2">{LABELS[row.status] || row.status}</td><td className="p-2"><button className={BTN} onClick={() => { setSelectedId(row.id); setSelected(null); }}>Ouvrir</button></td></tr>)}</tbody>
    </table></div>
    {selected && <div className="space-y-3 rounded-lg border p-4">
      <div className="flex flex-wrap items-center justify-between gap-3"><h3 className="font-semibold">{NAMES[selected.kind]} · {selected.period}</h3>
        <button className={BTN} disabled={busy} onClick={() => void act(true)}>Reprendre les éléments bloqués</button></div>
      <p className="text-sm">{Object.entries(selected.counts).map(([state, count]) => `${count} ${LABELS[state] || state}`).join(" · ") || "Initialisation du lot"}</p>
      {Object.entries(selected.preflight).map(([day, value]) => <p key={day} className="text-xs text-gray-600">Éditorial {day} · {LABELS[value.status] || value.status}{value.error ? ` · ${value.error}` : ""}</p>)}
      {selected.items.map(item => <div key={item.id} className="border-t pt-2 text-sm"><strong>{item.name || item.id}</strong> · {LABELS[item.status] || item.status}
        {(item.error || item.message) && <p className="mt-1 text-gray-600">{item.error || item.message}</p>}
        {item.source_errors?.map(source => <p key={source.id} className="mt-1 text-xs text-red-700">{source.name || source.id} · {source.error}</p>)}
        {selected.kind === "digests" && item.status === "BLOCKED" && <Link href="/admin/digest" className="mt-1 inline-block text-ratecard-blue underline">Vérifier le Digest</Link>}
        {item.presentation_url && <Link href={item.presentation_url} className="mt-1 inline-block text-ratecard-blue underline">Ouvrir le Monthly et sa présentation</Link>}
      </div>)}
      <p className="text-xs text-gray-500">Une reprise conserve les étapes acquises. Elle ne relance pas aveuglément une génération payante interrompue sans résultat enregistré.</p>
    </div>}
  </section>;
}
