"""Shared editorial style for generated GetCurator articles."""

STYLE_VERSION = "2026-12-article-v1"

STYLE_RULES = (
    "Prefer direct recommendations, short paragraphs and two or three well-developed arguments. "
    "Avoid stock expressions and their equivalents in the requested language: 'dans un monde en constante "
    "évolution', 'il est important de noter', 'force est de constater', 'l’enjeu n’est pas seulement…', "
    "'il ne s’agit pas de… mais de…', 'plus que jamais', 'in today’s rapidly changing landscape'. "
    "Make the summary two short, complementary sentences: the first states the position; the second "
    "states what the reader should do or what changes. Return them as two separate plain-text strings. "
    "Use standard Markdown for the body, with real newlines, ## headings if useful, and no escaped "
    "formatting markers. The sample illustrates structure and density only. Never copy its phrasing or facts."
)

STYLE_EXAMPLE = """Title: Héberger son bidder chez un exchange : deux preuves avant de généraliser
Summary: Un bidder plus rapide n’a de valeur que si les enchères récupérées améliorent les campagnes.
Avant d’étendre le déploiement, demandez un gain mesuré et un redéploiement réussi ailleurs.

Sur un trafic comparable, mesurez d’abord la part de réponses arrivées à temps. Vérifiez ensuite ce
que ces réponses supplémentaires apportent au coût et aux résultats d’achat. Si elles déplacent
simplement la dépense, le gain de latence ne suffit pas à justifier le changement.

Testez ensuite le déplacement du bidder avec ses dépendances et la reprise du trafic. Vous saurez
alors ce que la migration de sortie exige et quels engagements inscrire au contrat."""
