import { api } from "@/lib/api";
import type { TouchResearchBrief, TouchSearchResult } from "@/types/touch";

export type PendingTouchSearch<T> = {
  requestId: string;
  brief: TouchResearchBrief;
  context: T;
};
type Job = { job_id: string; status: string; error?: string | null; search?: TouchSearchResult | null };
function storageKey(): string {
  return `touch-search-job:v1:${localStorage.getItem("user_id") || "anonymous"}`;
}
export function readPendingTouchSearch<T>(): PendingTouchSearch<T> | null {
  if (typeof window === "undefined") return null;
  const raw = localStorage.getItem(storageKey());
  if (!raw) return null;
  const saved = JSON.parse(raw) as PendingTouchSearch<T>;
  if (!saved.requestId || !saved.brief || !saved.context) throw new Error("Suivi de recherche invalide dans ce navigateur.");
  return saved;
}
export function clearPendingTouchSearch(requestId: string): void {
  const saved = readPendingTouchSearch<unknown>();
  if (saved?.requestId === requestId) localStorage.removeItem(storageKey());
}
function checkSignal(signal: AbortSignal): void {
  if (signal.aborted) throw new DOMException("Suivi interrompu", "AbortError");
}
function pause(signal: AbortSignal, milliseconds: number): Promise<void> {
  checkSignal(signal);
  return new Promise((resolve, reject) => {
    const abort = () => { clearTimeout(timer); reject(new DOMException("Suivi interrompu", "AbortError")); };
    const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, milliseconds);
    signal.addEventListener("abort", abort, { once: true });
  });
}
export async function waitForTouchSearch<T>(brief: TouchResearchBrief, context: T, signal: AbortSignal): Promise<{ search: TouchSearchResult; requestId: string }> {
  let saved = readPendingTouchSearch<T>();
  if (!saved) {
    saved = { requestId: crypto.randomUUID(), brief, context };
    // Fail before launching if browser state cannot be kept for recovery.
    localStorage.setItem(storageKey(), JSON.stringify(saved));
  }
  if (JSON.stringify(saved.brief) !== JSON.stringify(brief)) throw new Error("Une recherche est déjà enregistrée. Reprenez-la avant d’en démarrer une autre.");
  const pending = saved;
  let errors = 0;
  let submitted = false;
  while (true) {
    checkSignal(signal);
    let job: Job;
    try {
      const response = !submitted
        ? await api.post("/touch/search/jobs", { request_id: pending.requestId, brief: pending.brief })
        : await api.get(`/touch/search/jobs/${pending.requestId}`);
      checkSignal(signal);
      job = response.job as Job;
      if (!job || job.job_id !== pending.requestId) throw new Error("Réponse de suivi invalide.");
      // A repeated POST for QUEUED only schedules unclaimed work; it never
      // repeats a running/completed search. This recovers queued jobs after restart.
      submitted = job.status !== "QUEUED";
      errors = 0;
    } catch (error) {
      checkSignal(signal);
      if (++errors >= 5) throw new Error("Suivi indisponible. La recherche reste enregistrée : rechargez cette page pour reprendre son suivi. " + (error instanceof Error ? error.message : ""));
      // An uncertain POST is repeated with the same ID, never a new search ID.
      await pause(signal, 4000);
      continue;
    }
    if (job.status === "COMPLETED") {
      if (!job.search) throw new Error("Résultat terminé mais absent ; suivi conservé.");
      return { search: job.search, requestId: pending.requestId };
    }
    if (["FAILED", "INTERRUPTED"].includes(job.status)) {
      clearPendingTouchSearch(pending.requestId);
      throw new Error(job.error || "La recherche n’a pas abouti.");
    }
    if (!["QUEUED", "RUNNING"].includes(job.status)) throw new Error("Statut de recherche inconnu ; suivi conservé.");
    await pause(signal, job.status === "QUEUED" ? 10000 : 4000);
  }
}
