import { api } from "@/lib/api";

export const digestV2Endpoint = "/digest/admin/subject-digests";
export type DigestRecipient = { id: string; name: string; company?: string };
export type DigestAudience = "user" | "expert";
export type DigestBatchResult = {
  processed_count: number;
  generated_count: number;
  skipped_count: number;
  failed_count: number;
  errors: string[];
};

function parisToday() {
  return new Intl.DateTimeFormat("fr-CA", { timeZone: "Europe/Paris" }).format(new Date());
}

export function previousDigestMonday() {
  const date = new Date(parisToday() + "T12:00:00Z");
  date.setUTCDate(date.getUTCDate() - (date.getUTCDay() + 6) % 7 - 7);
  return date.toISOString().slice(0, 10);
}

function completedWeekEnd(start: string) {
  const date = new Date(start + "T12:00:00Z");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(start) || Number.isNaN(date.getTime()) ||
      date.toISOString().slice(0, 10) !== start || date.getUTCDay() !== 1) {
    throw new Error("La période Digest doit commencer un lundi valide.");
  }
  date.setUTCDate(date.getUTCDate() + 6);
  const end = date.toISOString().slice(0, 10);
  if (end >= parisToday()) throw new Error("La semaine Digest doit être terminée.");
  return end;
}

async function generateProfileDigestsV2(
  audiences: DigestAudience[],
  periodStart: string,
  onProgress?: (message: string) => void,
): Promise<DigestBatchResult> {
  const periodEnd = completedWeekEnd(periodStart);
  const recipients = new Map<string, DigestRecipient>();
  // Resolve every requested audience before launching any generation.
  for (const audience of audiences) {
    const response = await api.get(digestV2Endpoint + "/recipients?audience=" + audience);
    if (!Array.isArray(response.recipients)) throw new Error("Liste de profils Digest indisponible.");
    for (const recipient of response.recipients as DigestRecipient[]) {
      if (!recipients.has(recipient.id)) recipients.set(recipient.id, recipient);
    }
  }
  const existing = new Set<string>();
  for (let offset = 0; ; offset += 200) {
    const page = await api.get(digestV2Endpoint + "?" + new URLSearchParams({
      period_start: periodStart, limit: "200", offset: String(offset),
    }).toString());
    if (!Array.isArray(page.digests)) throw new Error("Historique Digest indisponible.");
    for (const item of page.digests) {
      // Actual inclusive coverage end, not the nominal weekly end. An unknown
      // or shorter interval is sent to the idempotent generation endpoint.
      if (item.period_end === periodEnd && item.is_provisional !== true) {
        existing.add(item.user_id);
      }
    }
    if (page.digests.length < 200) break;
  }
  const result: DigestBatchResult = {
    processed_count: 0, generated_count: 0, skipped_count: 0, failed_count: 0, errors: [],
  };
  for (const recipient of Array.from(recipients.values())) {
    result.processed_count += 1;
    onProgress?.(result.processed_count + "/" + recipients.size + " · " + recipient.name);
    if (existing.has(recipient.id)) {
      result.skipped_count += 1;
      continue;
    }
    try {
      const response = await api.post(digestV2Endpoint, {
        user_id: recipient.id, period_start: periodStart,
      });
      const document = response.document;
      if (document && (document.is_provisional === true ||
          (typeof document.period_end === "string" && document.period_end < periodEnd))) {
        throw new Error("Le Digest reste provisoire ; sa couverture hebdomadaire est incomplète.");
      }
      result.generated_count += 1;
    } catch (error) {
      result.failed_count += 1;
      result.errors.push(recipient.name + " · " + (error instanceof Error ? error.message : "Échec"));
    }
  }
  return result;
}

// Keep the existing function's user-only contract for other callers.
export function generateUserDigestsV2(
  periodStart = previousDigestMonday(),
  onProgress?: (message: string) => void,
): Promise<DigestBatchResult> {
  return generateProfileDigestsV2(["user"], periodStart, onProgress);
}

export function generateAllProfileDigestsV2(
  periodStart = previousDigestMonday(),
  onProgress?: (message: string) => void,
): Promise<DigestBatchResult> {
  return generateProfileDigestsV2(["user", "expert"], periodStart, onProgress);
}

export function digestBatchMessage(result: DigestBatchResult) {
  return result.generated_count + " générés · " + result.skipped_count
    + " déjà disponibles · " + result.failed_count + " échecs";
}
