"use client";

import {useRouter} from "next/navigation";
import {useEffect, useRef, useState} from "react";
import {api} from "@/lib/api";

type Candidate = {
  id: string;
  title: string;
  status: string;
  origin: string;
  merged_into_dossier_id?: string | null;
};

const button = "rounded-lg border px-3 py-2 text-sm disabled:opacity-50";

export default function DossierMerge({
  sourceId,
  sourceTitle,
  path,
  disabled,
}: {
  sourceId: string;
  sourceTitle: string;
  path: string;
  disabled: boolean;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [candidates, setCandidates] = useState<Candidate[]>();
  const [targetId, setTargetId] = useState("");
  const [loadError, setLoadError] = useState("");
  const [mergeError, setMergeError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const pending = useRef(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const target = candidates?.find((candidate) => candidate.id === targetId);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;

    async function loadCandidates() {
      const byId = new Map<string, Candidate>();
      for (let offset = 0; !cancelled; offset += 100) {
        const {dossiers}: {dossiers: Candidate[]} = await api.get(
          `/editorial/dossiers?limit=100&offset=${offset}`,
        );
        for (const candidate of dossiers) {
          if (candidate.id !== sourceId && candidate.status === "ACTIVE" && !candidate.merged_into_dossier_id) {
            byId.set(candidate.id, candidate);
          }
        }
        if (dossiers.length < 100) break;
      }
      if (!cancelled) {
        setCandidates(Array.from(byId.values()).sort((a, b) => a.title.localeCompare(b.title, "fr") || a.id.localeCompare(b.id)));
      }
    }

    void loadCandidates().catch((error: unknown) => {
      if (!cancelled) setLoadError(error instanceof Error ? error.message : String(error));
    });
    return () => { cancelled = true; };
  }, [open, attempt, sourceId]);

  function close() {
    setOpen(false);
    setCandidates(undefined);
    setTargetId("");
    setLoadError("");
    setMergeError("");
    trigger.current?.focus();
  }

  async function merge() {
    if (!target || disabled || pending.current) return;
    pending.current = true;
    setSubmitting(true);
    setMergeError("");
    try {
      const result: {dossier_id: string} = await api.post(`${path}/merge`, {target_id: target.id});
      router.replace(`/admin/editorial/dossiers/${encodeURIComponent(result.dossier_id)}`);
    } catch (error) {
      setMergeError(error instanceof Error ? error.message : String(error));
      pending.current = false;
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-3">
      <button ref={trigger} type="button" className={button} disabled={disabled || submitting}
        aria-expanded={open} aria-controls="dossier-merge" onClick={() => open ? close() : setOpen(true)}>
        Fusionner ce dossier
      </button>
      {open && (
        <section id="dossier-merge" aria-labelledby="dossier-merge-title" className="space-y-3 rounded-xl border bg-white p-5">
          <h2 id="dossier-merge-title" className="text-lg font-semibold">Choisir le dossier principal</h2>
          {loadError ? (
            <div className="space-y-2">
              <p role="alert" className="text-red-700">{loadError}</p>
              <button type="button" className={button} onClick={() => {setLoadError(""); setAttempt((value) => value + 1);}}>
                Recharger les dossiers
              </button>
            </div>
          ) : !candidates ? (
            <p role="status">Chargement des dossiers actifs…</p>
          ) : candidates.length === 0 ? (
            <p>Aucun autre dossier actif disponible.</p>
          ) : (
            <label className="block text-sm font-medium">
              Dossier principal
              <select value={targetId} disabled={submitting} className="mt-1 block w-full rounded border p-2"
                onChange={(event) => {setTargetId(event.target.value); setMergeError("");}}>
                <option value="">Sélectionner un dossier</option>
                {candidates.map((candidate) => (
                  <option value={candidate.id} key={candidate.id}>
                    {candidate.title} · {candidate.origin === "MANUAL" ? "Manuel" : "Weekly Review"} · {candidate.id.slice(0, 8)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {target && (
            <p className="text-sm text-slate-700">
              <strong>{sourceTitle}</strong> sera archivé. Son corpus, ses recherches et ses propositions rejoindront
              {" "}<strong>{target.title}</strong>. En cas de doublon, la décision de sélection du dossier principal prime.
            </p>
          )}
          {mergeError && <p role="alert" className="text-red-700">{mergeError}</p>}
          <div className="flex flex-wrap gap-2">
            {target && (
              <button type="button" className={`${button} border-ratecard-blue text-ratecard-blue`}
                disabled={disabled || submitting} onClick={() => void merge()}>
                {submitting ? "Fusion en cours…" : "Confirmer la fusion"}
              </button>
            )}
            <button type="button" className={button} disabled={submitting} onClick={close}>Annuler</button>
          </div>
        </section>
      )}
    </div>
  );
}
