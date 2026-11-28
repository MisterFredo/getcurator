"""Check a KPI's selected witness; never bind it by numerical coincidence.

This is a numeric-presence normalization, not semantic certification. Context,
unit, population, period and comparison basis are examined in the single global
Monthly review. A number elsewhere in the content does not repair a citation.
"""
from decimal import Decimal
import re


def normalize_monthly_metrics(document, corpus, numbers, normalizations=None):
    sources = {source.id: source for source in document.sources}
    reports = {(report.report_id, report.version_number): report.payload for report in corpus.reports}
    narrative = " ".join([getattr(document, "title", ""), getattr(document, "subtitle", "")] + [
        text for page in document.pages for text in
        [page.title, page.eyebrow, *page.paragraphs, *page.bullets, page.takeaway, *page.cautions]
    ])
    narrative_values = numbers(narrative)
    for page in document.pages:
        retained = []
        has_narrative = any(text.strip() for text in [*page.paragraphs, *page.bullets, page.takeaway])
        for metric in page.metrics:
            source = sources[metric.source_id]
            value = Decimal(str(metric.value))
            if value in numbers(source.quote):
                # Presence only. This does not establish that label, context,
                # scale or interpretation correspond to the quoted observation.
                retained.append(metric)
                continue
            report = reports.get((source.report_id, source.report_version))
            if not report or report.get("source_type") != "DIGEST_SUBJECT":
                retained.append(metric)
                continue
            if (value not in narrative_values and has_narrative
                    and not re.search(r"(?<!\d)" + re.escape(format(value.normalize(), "f")).replace(r"\.", r"[.,]") + r"(?!\d)", narrative)):
                if normalizations is not None:
                    normalizations.append({"kind": "UNSUPPORTED_STANDALONE_METRIC_OMITTED", "page_id": page.page_id,
                        "metric_label": metric.label, "value": metric.value, "display_value": metric.display_value,
                        "source_id": source.id, "content_id": source.content_id,
                        "reason": "La citation choisie ne contient pas la valeur ; aucun rattachement fondé sur la seule égalité numérique n’est autorisé."})
            else:
                # Preserve an unsupported narrative claim or metrics-only page
                # for the existing strict validator to flag. Do not hide it by
                # attaching a different fact which happens to contain the value.
                retained.append(metric)
        page.metrics = retained
        if page.layout == "METRICS" and not retained and has_narrative:
            page.layout = "ANALYSIS"
