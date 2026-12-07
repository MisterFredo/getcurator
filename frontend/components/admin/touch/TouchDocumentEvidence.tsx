"use client";
import { createContext, useContext } from "react";
import type { ReactNode } from "react";
import type { TouchDocumentEvidence, TouchDocumentReference } from "@/types/touch";
const EvidenceContext = createContext<TouchDocumentEvidence[]>([]);
const key = (r: TouchDocumentReference) => JSON.stringify([r.document_id, r.topic_id, r.unit_id]);
const unitKey = (r: TouchDocumentReference) => JSON.stringify([r.document_id, r.unit_id]);
export function DocumentEvidenceProvider({ evidence, children }: { evidence: TouchDocumentEvidence[]; children: ReactNode }) {
  return <EvidenceContext.Provider value={evidence}>{children}</EvidenceContext.Provider>;
}
export function DocumentEvidenceReferences({ references }: { references?: TouchDocumentReference[] }) {
  const evidence = useContext(EvidenceContext);
  const byKey = new Map(evidence.map(e => [key(e.reference), e]));
  const unique = new Map<string, TouchDocumentEvidence>();
  const missing: string[] = [];
  for (const ref of references || []) {
    const item = byKey.get(key(ref));
    if (item) unique.set(unitKey(ref), item); else missing.push(key(ref));
  }
  if (!unique.size && !missing.length) return null;
  return <div className="mt-2 space-y-1 text-xs text-slate-600">{Array.from(unique.values()).map(e => <div key={unitKey(e.reference)}>PDF · {e.document_title} · p. {e.page}</div>)}{missing.map(id => <div key={id} role="alert">Missing documentary evidence: {id}</div>)}</div>;
}
export function DocumentEvidenceBibliography() {
  const evidence = useContext(EvidenceContext);
  const units = Array.from(new Map(evidence.map(e => [unitKey(e.reference), e])).values());
  if (!units.length) return null;
  return <div className="mb-4 space-y-2"><h3 className="font-semibold">PDF — Documentary evidence</h3>{units.map(e => <div key={unitKey(e.reference)} className="break-inside-avoid text-xs"><strong>{e.document_title} · p. {e.page}</strong><p>{e.fact}</p>{e.quote && <p className="italic">{e.quote}</p>}</div>)}</div>;
}
