import Link from "next/link";

const card = "block rounded-xl border bg-white p-6 hover:border-ratecard-blue";
export default function SurveyPage() {
  return <div className="mx-auto max-w-5xl space-y-6">
    <header><h1 className="text-3xl font-semibold">Survey</h1>
      <p className="mt-2 text-gray-600">Approfondir une question, comparer des situations ou comprendre un sujet sur une période choisie.</p></header>
    <div className="grid gap-6 md:grid-cols-2">
      <Link href="/admin/survey/research" className={card}><h2 className="text-xl font-semibold">Rechercher sur un sujet</h2>
        <p className="mt-3 text-gray-600">Définissez votre question et votre période, puis constituez un corpus à partir des contenus. Un expert peut guider la recherche.</p></Link>
      <Link href="/admin/survey/documents" className={card}><h2 className="text-xl font-semibold">Analyser des documents</h2>
        <p className="mt-3 text-gray-600">Croisez des rapports de recherche, des Digests et des bilans d’acteurs pour produire une analyse adaptée à votre objectif.</p></Link>
    </div>
    <section className="rounded-xl border bg-white p-6"><h2 className="text-xl font-semibold">Rapports enregistrés</h2>
      <div className="mt-3 flex flex-wrap gap-5 text-ratecard-blue">
        <Link href="/admin/survey/research/reports" className="hover:underline">Recherches et archives Touch</Link>
        <Link href="/admin/survey/documents/reports" className="hover:underline">Analyses de documents</Link>
      </div></section>
    <p className="text-gray-600">Pour suivre les évolutions d’un profil chaque mois : <Link href="/admin/monthly" className="text-ratecard-blue underline">Monthly · utilisateurs et experts</Link>.</p>
  </div>;
}
