"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";

// ============================================================
// TYPES
// ============================================================

type Kind =
  | "web"
  | "brightdata"
  | "editorial"
  | "digests"
  | "monthly"
  | "weekly_review"
  | "editorial_monday";

type Summary = {
  id: string;
  kind: Kind;
  period: string;
  status: string;
  updated_at: string;
};

type Item = {
  id: string;
  name?: string;
  status: string;
  error?: string;
  message?: string;
  production_id?: string;
  presentation_url?: string;
  media_job_id?: string;
  review_id?: string;
  source_errors?: {
    id: string;
    name?: string;
    error?: string;
  }[];
};

type Job = Summary & {
  items: Item[];
  counts: Record<string, number>;
  preflight: Record<
    string,
    {
      status: string;
      error?: string;
      job_id?: string;
    }
  >;
};

// ============================================================
// CONFIGURATION
// ============================================================

const NAMES: Record<Kind, string> = {
  web: "Discovery hors LinkedIn",
  brightdata: "Discovery Bright Data",
  editorial: "Éditoriaux de la semaine",
  digests: "Digests · Utilisateurs et experts",
  monthly: "Monthly · Utilisateurs et experts",
  weekly_review: "Opportunités d’analyse · Weekly Review",
  editorial_monday: "File éditoriale du lundi",
};

const SCHEDULES: Record<Kind, string> = {
  web: "Tous les jours · 07h00",
  brightdata: "Dimanche · 03h00",
  editorial: "Lundi · 00h00",
  digests: "Lundi · 03h00",
  monthly: "1er du mois · 05h00",
  weekly_review: "Lundi · 03h00",
  editorial_monday: "Lundi · 07h00",
};

const LABELS: Record<string, string> = {
  QUEUED: "En file",
  RUNNING: "En cours",
  WAITING: "En attente",
  COMPLETE: "Terminé",
  PARTIAL: "Terminé avec blocages",
  NEEDS_ATTENTION: "Intervention nécessaire",
  DONE: "Terminé",
  SKIPPED: "Non traité",
  BLOCKED: "Intervention nécessaire",
  PENDING: "À traiter",
  SUBMITTING: "Génération en cours",
};

const KINDS: Kind[] = [
  "web",
  "brightdata",
  "editorial",
  "digests",
  "weekly_review",
  "editorial_monday",
  "monthly",
];

const BTN =
  "rounded border px-3 py-2 text-sm disabled:opacity-50";

const OPPORTUNITIES_URL =
  "/admin/survey/opportunities";

const message = (error: unknown) =>
  error instanceof Error
    ? error.message
    : "Suivi indisponible.";

// ============================================================
// STATUS DISPLAY
// ============================================================

function statusClass(status: string) {
  switch (status) {
    case "DONE":
    case "COMPLETE":
      return "bg-green-50 text-green-700";

    case "BLOCKED":
    case "NEEDS_ATTENTION":
    case "PARTIAL":
      return "bg-red-50 text-red-700";

    case "RUNNING":
    case "SUBMITTING":
      return "bg-blue-50 text-blue-700";

    case "WAITING":
      return "bg-amber-50 text-amber-700";

    default:
      return "bg-gray-100 text-gray-600";
  }
}

function Status({ value }: { value: string }) {
  return (
    <span
      className={`inline-block rounded px-2 py-1 text-xs font-medium ${statusClass(value)}`}
    >
      {LABELS[value] || value}
    </span>
  );
}

// ============================================================
// MAIN COMPONENT
// ============================================================

export default function AutomationPanel() {
  const [rows, setRows] = useState<Summary[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [selected, setSelected] = useState<Job | null>(null);

  const [kind, setKind] = useState<Kind>("digests");
  const [period, setPeriod] = useState("");

  const [heartbeat, setHeartbeat] =
    useState<string | null>(null);

  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const actionLock = useRef(false);

  const [reload, setReload] = useState(0);

  // ==========================================================
  // POLLING
  // ==========================================================

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;

    async function read() {
      try {
        const result = await api.get(
          "/automation/jobs?limit=100"
        );

        if (!active) return;

        setRows(result.jobs ?? []);
        setHeartbeat(result.scheduler?.at ?? null);

        if (selectedId) {
          const detail = await api.get(
            `/automation/jobs/${encodeURIComponent(selectedId)}`
          );

          if (active) {
            setSelected(detail.job);
          }
        }

        if (active) {
          setError("");
        }
      } catch (e) {
        if (active) {
          setError(message(e));
        }
      } finally {
        if (active) {
          timer = setTimeout(
            () => void read(),
            10000
          );
        }
      }
    }

    void read();

    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [selectedId, reload]);

  // ==========================================================
  // LAUNCH / RESUME
  // ==========================================================

  async function act(resume = false) {
    if (
      actionLock.current ||
      (resume && !selectedId)
    ) {
      return;
    }

    actionLock.current = true;

    setBusy(true);
    setError("");
    setNotice("");

    try {
      const result = resume
        ? await api.post(
            `/automation/jobs/${encodeURIComponent(selectedId)}/resume`,
            {}
          )
        : await api.post("/automation/jobs", {
            kind,
            ...(period.trim()
              ? { period: period.trim() }
              : {}),
          });

      setSelectedId(result.job.id);
      setSelected(null);

      setNotice(
        result.message || "Traitement enregistré."
      );

      setReload(value => value + 1);
    } catch (e) {
      setError(message(e));
    } finally {
      actionLock.current = false;
      setBusy(false);
    }
  }

  // ==========================================================
  // PREFLIGHT
  // ==========================================================

  const preflight = Object.entries(
    selected?.preflight ?? {}
  ).sort(([a], [b]) => a.localeCompare(b));

  const preflightTotal = preflight.length;

  const preflightDone = preflight.filter(
    ([, value]) => value.status === "DONE"
  ).length;

  const preflightBlocked = preflight.filter(
    ([, value]) => value.status === "BLOCKED"
  ).length;

  const preflightPercent = preflightTotal
    ? Math.round(
        (preflightDone / preflightTotal) * 100
      )
    : 0;

  // ==========================================================
  // RENDER
  // ==========================================================

  return (
    <section className="space-y-5 rounded-xl border bg-white p-6">

      {/* HEADER */}

      <header>
        <h2 className="text-xl font-semibold">
          Traitements serveur et planning
        </h2>

        <p className="mt-1 text-sm text-gray-600">
          Collecte uniquement pour Discovery.
          Éditoriaux, Digests, Monthly et Weekly Review
          reprennent leurs étapes sauvegardées.
          Les analyses Survey restent à la demande.
        </p>

        <p className="mt-2 text-xs text-gray-500">
          {heartbeat
            ? `Dernier passage planifié : ${new Date(
                heartbeat
              ).toLocaleString("fr-FR", {
                timeZone: "Europe/Paris",
              })} (Paris)`
            : "Aucun passage planifié enregistré. Les lancements manuels restent possibles."}
        </p>
      </header>

      {/* PLANNING */}

      <details className="rounded-lg border bg-gray-50 p-4">
        <summary className="cursor-pointer text-sm font-semibold">
          Planning théorique des productions
        </summary>

        <div className="mt-3 divide-y">
          {KINDS.map(value => (
            <div
              key={value}
              className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"
            >
              <span className="font-medium">
                {NAMES[value]}
              </span>

              <span className="text-gray-600">
                {SCHEDULES[value]}
              </span>
            </div>
          ))}
        </div>

        <p className="mt-3 text-xs text-gray-500">
          Horaires de Paris. Ce planning ne confirme
          pas l’activation effective de chaque
          automatisation sur le serveur.
        </p>
      </details>

      {/* MANUAL LAUNCH */}

      <div className="flex flex-wrap items-end gap-3">

        <label className="text-sm">
          Action

          <select
            className="mt-1 block rounded border p-2"
            value={kind}
            onChange={e => {
              setKind(e.target.value as Kind);
              setPeriod("");
            }}
            disabled={busy}
          >
            {KINDS.map(value => (
              <option key={value} value={value}>
                {NAMES[value]}
              </option>
            ))}
          </select>
        </label>

        <label className="text-sm">
          Période facultative

          <input
            className="mt-1 block rounded border p-2"
            value={period}
            disabled={busy}
            onChange={e => setPeriod(e.target.value)}
            placeholder={
              kind === "monthly"
                ? "YYYY-MM"
                : "YYYY-MM-DD"
            }
          />
        </label>

        <button
          className={`${BTN} bg-ratecard-blue text-white`}
          disabled={busy}
          onClick={() => void act()}
        >
          Lancer / ouvrir le lot
        </button>

        <button
          className={BTN}
          onClick={() =>
            setReload(value => value + 1)
          }
        >
          Actualiser le suivi
        </button>

      </div>

      <p className="text-xs text-gray-500">
        Sans période : dernière échéance due.
        Pour Éditorial, Digest, Weekly Review et la file du lundi,
        indiquer le lundi de la semaine terminée ;
        pour Bright Data, le lundi de la semaine
        de collecte. Un lot déjà enregistré
        n’est pas recréé.
      </p>

      {kind === "editorial_monday" && (
        <p className="rounded-lg border bg-gray-50 p-4 text-sm text-gray-600">
          Prépare les rattachements et les propositions d’articles de la semaine terminée.
          La rédaction démarre après validation dans la file du lundi.
        </p>
      )}

      {/* WEEKLY REVIEW HELP */}

      {kind === "weekly_review" && (
        <div className="space-y-2 rounded-lg border bg-gray-50 p-4">

          <h3 className="text-sm font-semibold">
            Détection des opportunités d’analyse
          </h3>

          <p className="text-sm text-gray-600">
            Une revue globale des quatre dernières
            semaines d’Éditoriaux, dans la limite
            de la couverture historique disponible.
            Le traitement vérifie les prérequis
            documentaires avant la génération.
          </p>

          <p className="text-sm text-gray-600">
            Les dossiers sont ensuite disponibles
            dans Survey. Aucune analyse n’est
            automatiquement lancée.
          </p>

          <Link
            href={OPPORTUNITIES_URL}
            className="inline-block text-sm font-medium text-ratecard-blue underline"
          >
            Accéder aux opportunités d’analyse
          </Link>

        </div>
      )}

      {/* MESSAGES */}

      {notice && (
        <p
          role="status"
          className="text-sm text-green-700"
        >
          {notice}
        </p>
      )}

      {error && (
        <p
          role="alert"
          className="text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {/* JOB HISTORY */}

      <div className="overflow-x-auto">

        <table className="w-full text-left text-sm">

          <thead>
            <tr className="border-b">
              <th className="p-2">Action</th>
              <th className="p-2">Période</th>
              <th className="p-2">État</th>
              <th className="p-2">Suivi</th>
            </tr>
          </thead>

          <tbody>
            {rows.map(row => (
              <tr
                key={row.id}
                className={`border-b ${
                  selectedId === row.id
                    ? "bg-gray-50"
                    : ""
                }`}
              >
                <td className="p-2">
                  {NAMES[row.kind] || row.kind}
                </td>

                <td className="p-2">
                  {row.period}
                </td>

                <td className="p-2">
                  <Status value={row.status} />
                </td>

                <td className="p-2">
                  <button
                    className={BTN}
                    onClick={() => {
                      setSelectedId(row.id);
                      setSelected(null);
                    }}
                  >
                    Ouvrir
                  </button>
                </td>
              </tr>
            ))}

            {rows.length === 0 && (
              <tr>
                <td
                  colSpan={4}
                  className="p-4 text-center text-gray-500"
                >
                  Aucun traitement affiché.
                </td>
              </tr>
            )}
          </tbody>

        </table>

      </div>

      {/* JOB DETAIL */}

      {selected && (
        <div className="space-y-4 rounded-lg border p-4">

          <div className="flex flex-wrap items-center justify-between gap-3">

            <div className="space-y-1">

              <h3 className="font-semibold">
                {NAMES[selected.kind] || selected.kind}
                {" · "}
                {selected.period}
              </h3>

              <Status value={selected.status} />

            </div>

            <button
              className={BTN}
              disabled={busy}
              onClick={() => void act(true)}
            >
              Reprendre les éléments bloqués
            </button>

          </div>

          <p className="text-sm">
            {Object.entries(selected.counts ?? {})
              .map(
                ([state, count]) =>
                  `${count} ${LABELS[state] || state}`
              )
              .join(" · ") || "Initialisation du lot"}
          </p>

          {/* PREFLIGHT SUMMARY */}

          {preflightTotal > 0 && (
            <div className="space-y-3 rounded-lg border bg-gray-50 p-4">

              <div className="flex flex-wrap items-center justify-between gap-2">

                <h4 className="text-sm font-semibold">
                  Couverture documentaire
                </h4>

                <span className="text-sm font-medium">
                  {preflightDone} / {preflightTotal}
                  {" journées validées"}
                </span>

              </div>

              <div
                role="progressbar"
                aria-label="Couverture documentaire"
                aria-valuenow={preflightPercent}
                aria-valuemin={0}
                aria-valuemax={100}
                className="h-2 overflow-hidden rounded-full bg-gray-200"
              >
                <div
                  className="h-full rounded-full bg-ratecard-blue transition-all"
                  style={{
                    width: `${preflightPercent}%`,
                  }}
                />
              </div>

              <div className="flex flex-wrap gap-4 text-xs text-gray-600">

                <span>
                  {preflightPercent}% validé
                </span>

                <span>
                  {preflightTotal - preflightDone}
                  {" restant à valider"}
                </span>

                {preflightBlocked > 0 && (
                  <span className="font-medium text-red-700">
                    {preflightBlocked} bloqué(s)
                  </span>
                )}

              </div>

              <details open={preflightBlocked > 0}>

                <summary className="cursor-pointer text-xs font-medium text-gray-700">
                  Détail des journées
                </summary>

                <div className="mt-3 divide-y">

                  {preflight.map(([day, value]) => (
                    <div
                      key={day}
                      className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs"
                    >
                      <span>
                        Éditorial {day}
                      </span>

                      <Status value={value.status} />

                      {value.error && (
                        <p className="w-full text-gray-600">
                          {value.error}
                        </p>
                      )}
                    </div>
                  ))}

                </div>

              </details>

            </div>
          )}

          {/* ITEMS */}

          {(selected.items ?? []).map(item => (
            <div
              key={item.id}
              className="space-y-2 border-t pt-3 text-sm"
            >

              <div className="flex flex-wrap items-center gap-2">

                <strong>
                  {item.name || item.id}
                </strong>

                <Status value={item.status} />

              </div>

              {(item.error || item.message) && (
                <p className="text-gray-600">
                  {item.error || item.message}
                </p>
              )}

              {item.source_errors?.map(source => (
                <p
                  key={source.id}
                  className="text-xs text-red-700"
                >
                  {source.name || source.id}
                  {" · "}
                  {source.error}
                </p>
              ))}

              {selected.kind === "digests" &&
                item.status === "BLOCKED" && (
                  <Link
                    href="/admin/digest"
                    className="inline-block text-ratecard-blue underline"
                  >
                    Vérifier le Digest
                  </Link>
                )}

              {item.presentation_url && (
                <Link
                  href={item.presentation_url}
                  className="inline-block text-ratecard-blue underline"
                >
                  {selected.kind === "editorial_monday"
                    ? "Ouvrir la file éditoriale du lundi"
                    : "Ouvrir le Monthly et sa présentation"}
                </Link>
              )}

              {selected.kind === "weekly_review" &&
                item.status === "DONE" && (
                  <div className="space-y-2">

                    <p className="text-green-700">
                      Revue disponible dans Survey.
                    </p>

                    <Link
                      href={OPPORTUNITIES_URL}
                      className="inline-block font-medium text-ratecard-blue underline"
                    >
                      Ouvrir les opportunités d’analyse
                    </Link>

                  </div>
                )}

            </div>
          ))}

          <p className="text-xs text-gray-500">
            Une reprise conserve les étapes acquises.
            Elle ne relance pas aveuglément une
            génération payante interrompue sans
            résultat enregistré.
          </p>

        </div>
      )}

    </section>
  );
}
