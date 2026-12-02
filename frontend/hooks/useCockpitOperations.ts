"use client";

import { useRef, useState } from "react";
import { api } from "@/lib/api";
import { digestBatchMessage, generateUserDigestsV2 } from "@/lib/digest-v2";

const RETIRED_OPERATIONS: Record<string, string> = {
  "initialize-touch-histories":
    "La préparation mensuelle Touch est retirée. Utilisez Monthly pour les bilans mensuels et Survey pour une recherche à la demande.",
  "prepare-latest-touch-editions":
    "La préparation mensuelle Touch est retirée. Utilisez Monthly pour les bilans mensuels et Survey pour une recherche à la demande.",
  "initialize-digest-histories":
    "L’ancien bootstrap Digest est retiré du Cockpit. Le rattrapage des historiques doit être raccordé au moteur Digest V2.",
};

export function useCockpitOperations() {
  const [loading, setLoading] = useState(false);
  const [success, setSuccess] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const runningRef = useRef(false);

  async function run(operation: string) {
    if (runningRef.current) return;
    runningRef.current = true;
    setLoading(true);
    setSuccess(null);
    setError(null);
    try {
      const retired = RETIRED_OPERATIONS[operation];
      if (retired) throw new Error(retired);

      if (operation === "generate-all-digests" || operation === "generate-profile-digests-v2") {
        const result = await api.post("/cockpit/automation/jobs", { kind: "digests" });
        setSuccess(result.message || "Lot Digest enregistré côté serveur. Suivi dans Production & planning.");
        return result;
      }
      if (operation === "generate-user-digests-v2") {
        const result = await generateUserDigestsV2(undefined, setSuccess);
        setSuccess(digestBatchMessage(result));
        if (result.errors.length) setError(result.errors.join(" · "));
        return result;
      }

      const result = await api.post(
        "/cockpit/operations/" + operation,
        {},
      );
      setSuccess(result.message || "Operation completed.");
      return result;
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Operation failed.");
      throw failure;
    } finally {
      runningRef.current = false;
      setLoading(false);
    }
  }

  function reset() {
    setSuccess(null);
    setError(null);
  }

  return { loading, success, error, run, reset };
}
