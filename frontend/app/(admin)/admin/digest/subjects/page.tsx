"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { digestV2Endpoint as endpoint, previousDigestMonday, type DigestRecipient } from "@/lib/digest-v2";
import SubjectDigestDocument, { type SubjectDigest } from "@/components/digest/SubjectDigestDocument";

type Saved = { id: string; name: string; user_id: string; is_provisional?: boolean; period_end?: string };
type Audience = "user" | "expert";
const message = (failure: unknown) => failure instanceof Error ? failure.message : "Opération indisponible.";
function complete(item: Saved, start: string) {
  if (item.is_provisional === true) return false;
  if (item.is_provisional === false) return true;
  const end = new Date(start + "T12:00:00Z");
  end.setUTCDate(end.getUTCDate() + 6);
  return !!item.period_end && item.period_end >= end.toISOString().slice(0, 10);
}

export default function DigestPage() {
  const [week, setWeek] = useState(previousDigestMonday);
  const [people, setPeople] = useState<Record<Audience, DigestRecipient[]>>({ user: [], expert: [] });
  const [loading, setLoading] = useState<Record<Audience, boolean>>({ user: true, expert: true });
  const [listErrors, setListErrors] = useState<Record<Audience, string>>({ user: "", expert: "" });
  const [search, setSearch] = useState<Record<Audience, string>>({ user: "", expert: "" });
  const [selected, setSelected] = useState<Record<Audience, string[]>>({ user: [], expert: [] });
  const [saved, setSaved] = useState<Saved[]>([]);
  const [document, setDocument] = useState<(SubjectDigest & { user_id: string }) | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const validWeek = /^\d{4}-\d{2}-\d{2}$/.test(week) && new Date(week + "T12:00:00Z").getUTCDay() === 1;

  useEffect(() => {
    let active = true;
    const params = new URLSearchParams(window.location.search);
    const start = params.get("period_start");
    if (start && /^\d{4}-\d{2}-\d{2}$/.test(start)) setWeek(start);
    const id = params.get("digest_id");
    if (id) api.get(endpoint + "/" + encodeURIComponent(id))
      .then(result => { if (active) setDocument(result.document); })
      .catch(failure => { if (active) setError(message(failure)); });
    (["user", "expert"] as Audience[]).forEach(audience => {
      api.get(endpoint + "/recipients?audience=" + audience)
        .then(result => { if (active) setPeople(current => ({ ...current, [audience]: result.recipients })); })
        .catch(failure => { if (active) setListErrors(current => ({ ...current, [audience]: message(failure) })); })
        .finally(() => { if (active) setLoading(current => ({ ...current, [audience]: false })); });
    });
    return () => { active = false; };
  }, []);

  async function readWeek(start: string): Promise<Saved[]> {
    const result: Saved[] = [];
    for (let offset = 0; ; offset += 200) {
      const response = await api.get(endpoint + "?" + new URLSearchParams({
        period_start: start, limit: "200", offset: String(offset),
      }).toString());
      result.push(...response.digests);
      if (response.digests.length < 200) return result;
    }
  }
  useEffect(() => {
    let active = true;
    setSaved([]);
    if (week) readWeek(week).then(items => { if (active) setSaved(items); })
      .catch(failure => { if (active) setError(message(failure)); });
    return () => { active = false; };
  }, [week]);

  async function perform(action: () => Promise<void>) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true); setError("");
    try { await action(); }
    catch (failure) { setError(message(failure)); }
    finally {
      try { setSaved(await readWeek(week)); }
      catch (failure) { setError(current => [current, "Actualisation : " + message(failure)].filter(Boolean).join("\n")); }
      busyRef.current = false; setBusy(false);
    }
  }
  async function generateBatch(recipients: DigestRecipient[]) {
    if (!validWeek || !recipients.length) return;
    const unique = recipients.filter((person, index) => recipients.findIndex(other => other.id === person.id) === index);
    await perform(async () => {
      const existing = await readWeek(week);
      let generated = 0, skipped = 0;
      const failures: string[] = [];
      for (let index = 0; index < unique.length; index += 1) {
        const person = unique[index];
        setStatus(`${index + 1}/${unique.length} · ${person.name}`);
        if (existing.some(item => item.user_id === person.id && complete(item, week))) { skipped += 1; continue; }
        try {
          const result = await api.post(endpoint, { user_id: person.id, period_start: week });
          generated += 1;
          if (unique.length === 1) setDocument(result.document);
        } catch (failure) { failures.push(person.name + " · " + message(failure)); }
      }
      setStatus(`${generated} générés · ${skipped} déjà disponibles · ${failures.length} échecs`);
      if (failures.length) setError(failures.join("\n"));
    });
  }
  async function open(id: string) {
    await perform(async () => {
      const result = await api.get(endpoint + "/" + encodeURIComponent(id));
      setDocument(result.document); setStatus("");
    });
  }
  function toggle(audience: Audience, id: string) {
    setSelected(current => ({ ...current, [audience]: current[audience].includes(id)
      ? current[audience].filter(value => value !== id) : [...current[audience], id] }));
  }

  return <div className="space-y-6">
    <header className="flex flex-wrap items-center justify-between gap-4">
      <h1 className="text-3xl font-semibold">Digests</h1>
      <Link href="/admin/digest/subjects/history" className="rounded border bg-white px-4 py-2 text-sm">Historique des Digests</Link>
    </header>
    <fieldset disabled={busy} className="space-y-4 rounded-xl border bg-white p-5">
      <label className="grid max-w-xs gap-1 text-sm">Semaine commençant le lundi
        <input type="date" value={week} className="rounded border px-3 py-2" onChange={event => {
          setWeek(event.target.value); setDocument(null); setStatus(""); setError("");
        }} />
      </label>
      {!!week && !validWeek && <p role="alert" className="text-sm text-red-700">Choisissez un lundi.</p>}
      <p className="text-sm text-gray-500">Les Digests complets sont conservés ; les provisoires sont complétés si la semaine est terminée. Gardez cette page ouverte pendant la génération.</p>
      {(["user", "expert"] as Audience[]).map(audience => {
        const label = audience === "user" ? "utilisateurs" : "experts";
        const visible = people[audience].filter(person => (person.name + " " + (person.company ?? "")).toLowerCase().includes(search[audience].toLowerCase()));
        const chosen = people[audience].filter(person => selected[audience].includes(person.id));
        return <section key={audience} className="space-y-3 border-t pt-4">
          <h2 className="font-semibold">{audience === "user" ? "Utilisateurs" : "Experts"}</h2>
          <input aria-label={"Rechercher parmi les " + label} placeholder={"Rechercher parmi les " + label + " ou sociétés"}
            value={search[audience]} onChange={event => setSearch(current => ({ ...current, [audience]: event.target.value }))}
            className="w-full rounded border px-3 py-2 text-sm" />
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <button type="button" disabled={!visible.length} className="rounded border px-3 py-2" onClick={() => setSelected(current => ({
              ...current, [audience]: Array.from(new Set([...current[audience], ...visible.map(person => person.id)])),
            }))}>Sélectionner les {visible.length} résultats</button>
            <button type="button" disabled={!chosen.length} className="rounded border px-3 py-2"
              onClick={() => setSelected(current => ({ ...current, [audience]: [] }))}>Tout désélectionner</button>
            <button type="button" disabled={!validWeek || !chosen.length} onClick={() => void generateBatch(chosen)}
              className="rounded bg-ratecard-blue px-4 py-2 text-white disabled:opacity-50">Générer la sélection ({chosen.length})</button>
            <button type="button" disabled={!validWeek || loading[audience] || !!listErrors[audience] || !people[audience].length}
              onClick={() => void generateBatch(people[audience])} className="rounded border px-3 py-2 disabled:opacity-50">
              Générer tous les {label} ({people[audience].length})</button>
          </div>
          {chosen.length > 0 && <p className="text-sm text-gray-500">{chosen.length} sélectionnés, dont {chosen.filter(person => visible.some(item => item.id === person.id)).length} dans les résultats affichés.</p>}
          {loading[audience] && <p role="status" className="text-sm">Chargement des {label}…</p>}
          {listErrors[audience] && <p role="alert" className="text-sm text-red-700">{listErrors[audience]}</p>}
          <ul className="max-h-80 divide-y overflow-auto">
            {visible.map(person => {
              const existing = saved.find(item => item.user_id === person.id);
              const ready = existing && complete(existing, week);
              return <li key={person.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                <label className="flex min-w-0 items-center gap-3">
                  <input type="checkbox" checked={selected[audience].includes(person.id)} onChange={() => toggle(audience, person.id)} />
                  <span>{person.name}<span className="ml-2 text-gray-500">{person.company}</span></span>
                </label>
                <div className="flex shrink-0 gap-2">
                  {existing && <button type="button" className="rounded border px-3 py-2" onClick={() => void open(existing.id)}>{ready ? "Ouvrir · généré" : "Ouvrir · provisoire"}</button>}
                  {!ready && <button type="button" disabled={!validWeek} className="rounded border px-3 py-2"
                    onClick={() => void generateBatch([person])}>{existing ? "Compléter" : "Générer"}</button>}
                </div>
              </li>;
            })}
          </ul>
          {!loading[audience] && !listErrors[audience] && !visible.length && <p className="text-sm text-gray-500">Aucun profil trouvé.</p>}
        </section>;
      })}
    </fieldset>
    {status && <p role="status" className="text-sm text-green-700">{status}</p>}
    {error && <p role="alert" className="whitespace-pre-line text-sm text-red-700">{error}</p>}
    {!!saved.length && <section className="space-y-2">
      <h2 className="font-semibold">Digests enregistrés cette semaine ({saved.length})</h2>
      <div className="flex flex-wrap gap-2">{saved.map(item => <button key={item.id} type="button" disabled={busy}
        onClick={() => void open(item.id)} className="rounded border bg-white px-3 py-2 text-sm">{item.name}{item.is_provisional ? " · provisoire" : ""}</button>)}</div>
    </section>}
    {document && <>
      <button type="button" disabled={busy} className="rounded border bg-white px-3 py-2 text-sm" onClick={() => {
        if (!window.confirm("Régénérer et remplacer ce Digest enregistré ?")) return;
        void perform(async () => {
          const result = await api.post(endpoint, { user_id: document.user_id, period_start: document.period_start, regenerate: true });
          setDocument(result.document); setStatus("Digest régénéré.");
        });
      }}>Régénérer ce Digest</button>
      <SubjectDigestDocument key={document.id} digest={document} />
    </>}
    <footer className="border-t pt-3 text-xs"><Link href="/admin/digest/v1" className="text-gray-500 underline">Accéder aux Digests V1</Link></footer>
  </div>;
}
