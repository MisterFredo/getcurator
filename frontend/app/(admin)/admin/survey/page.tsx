import Link from "next/link";

const card =
  "block rounded-xl border bg-white p-6 transition-colors hover:border-ratecard-blue";

export default function SurveyPage() {
  return (
    <div className="mx-auto max-w-5xl space-y-6">

      {/* HEADER */}

      <header>
        <h1 className="text-3xl font-semibold">
          Survey
        </h1>

        <p className="mt-2 text-gray-600">
          Identifier les sujets stratégiques, approfondir
          une question et comprendre les évolutions du marché.
        </p>
      </header>

      {/* OPPORTUNITES D'ANALYSE */}

      <Link
        href="/admin/survey/opportunities"
        className={`${card} border-l-4 border-l-ratecard-blue`}
      >
        <p className="mb-2 text-xs font-medium uppercase tracking-wide text-ratecard-blue">
          Détection proactive
        </p>

        <h2 className="text-xl font-semibold">
          Détecter des opportunités d'analyse
        </h2>

        <p className="mt-3 text-gray-600">
          Identifiez les sujets émergents et récurrents
          à partir des quatre dernières semaines d'actualité.
          Suivez leur évolution et découvrez ceux qui
          disposent de suffisamment de matière pour
          produire une analyse.
        </p>

        <p className="mt-4 text-sm font-medium text-ratecard-blue">
          Explorer les opportunités →
        </p>
      </Link>

      {/* RECHERCHE ET ANALYSE */}

      <div className="grid gap-6 md:grid-cols-2">

        <Link
          href="/admin/survey/research"
          className={card}
        >
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">
            Recherche à la demande
          </p>

          <h2 className="text-xl font-semibold">
            Rechercher sur un sujet
          </h2>

          <p className="mt-3 text-gray-600">
            Définissez votre question et votre période,
            puis constituez un corpus à partir des contenus.
            Un expert peut guider la recherche.
          </p>
        </Link>

        <Link
          href="/admin/survey/documents"
          className={card}
        >
          <p className="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">
            Analyse documentaire
          </p>

          <h2 className="text-xl font-semibold">
            Analyser des documents
          </h2>

          <p className="mt-3 text-gray-600">
            Croisez des rapports de recherche, des Digests
            et des bilans d'acteurs pour produire une
            analyse adaptée à votre objectif.
          </p>
        </Link>

      </div>

      {/* ARCHIVES */}

      <section className="rounded-xl border bg-white p-6">

        <h2 className="text-xl font-semibold">
          Rapports enregistrés
        </h2>

        <div className="mt-3 flex flex-wrap gap-5 text-ratecard-blue">

          <Link
            href="/admin/survey/research/reports"
            className="hover:underline"
          >
            Recherches et archives Touch
          </Link>

          <Link
            href="/admin/survey/documents/reports"
            className="hover:underline"
          >
            Analyses de documents
          </Link>

        </div>

      </section>

      {/* MONTHLY */}

      <p className="text-gray-600">
        Pour suivre les évolutions d'un profil chaque mois :{" "}

        <Link
          href="/admin/monthly"
          className="text-ratecard-blue underline"
        >
          Monthly · utilisateurs et experts
        </Link>
        .
      </p>

    </div>
  );
}
