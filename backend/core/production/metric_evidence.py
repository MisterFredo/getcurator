"""Check a KPI's selected witness; never bind it by numerical coincidence.

The coefficient of a cited structured row may be reconciled with an already
matching display. This does not certify population, period or interpretation.
Count metrics may also reuse an already-cited full analytical passage when
the exact count is immediately followed by its named unit and indicator.
"""
from decimal import Decimal
import math
import re
import unicodedata


def _row(text):
    if not isinstance(text, str):
        return None
    parts = [part.strip() for part in text.split("|")]
    if len(parts) != 6 or not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", parts[1]):
        return None
    value = Decimal(parts[1])
    if (not value.is_finite() or not math.isfinite(float(value))
            or Decimal(str(float(value))) != value):
        return None
    return parts, value


def _tokens(text):
    value = unicodedata.normalize("NFKD", text).casefold()
    words = re.findall(r"[a-z0-9]+", "".join(c for c in value if not unicodedata.combining(c)))
    plural = {"transactions", "campaigns", "users", "features", "publishers", "impressions", "revenues"}
    aliases = {"programmatique": "programmatic", "programmatiques": "programmatic",
               "campagnes": "campaign", "campagne": "campaign", "utilisateurs": "user",
               "utilisateur": "user", "fonctionnalites": "feature", "fonctionnalite": "feature"}
    return {aliases.get(word, word[:-1] if word in plural else word) for word in words}


def _unit_agrees(parts, metric):
    unit = parts[2].casefold()
    if unit in {"%", "percent", "pourcentage"}:
        return "%" in metric.display_value or "percent" in metric.display_value.casefold()
    units = _tokens(parts[2])
    generic = {"unit", "units", "unite", "unites", "aucun", "none", "unknown"}
    return bool(units - generic) and units <= _tokens(metric.label + " " + metric.context + " " + metric.display_value)


def _content(report, source):
    if not report or report.get("source_type") != "DIGEST_SUBJECT":
        return None
    matches = [(index, c) for index, c in enumerate(report.get("contents") or [])
               if c.get("content_id") == source.content_id]
    return matches[0] if len(matches) == 1 else None


def _cited_number(content, source):
    match = re.fullmatch(r"/contents/(\d+)/chiffres/(\d+)", getattr(source, "json_pointer", ""))
    if not match or int(match[1]) != content[0]:
        return None
    rows = content[1].get("chiffres")
    if not isinstance(rows, list) or int(match[2]) >= len(rows) or rows[int(match[2])] != source.quote:
        return None
    return _row(source.quote)


def _existing_count_witness(document, page, source, content, metric, numbers):
    """Reuse a checked page citation, never search another article by value."""
    generic = {"number", "of", "the", "a", "an", "reported", "total", "count"}
    label = _tokens(metric.label) - generic
    counts = label & {"transaction", "campaign", "user", "feature", "impression", "publisher"}
    actors = set()
    for word in re.findall(r"[A-Za-z][A-Za-z0-9]*", metric.label):
        if any(c.isupper() for c in word[1:]):
            actors.update(_tokens(word))
    specific = label - actors
    if len(label) < 3 or len(specific) < 2 or len(counts) != 1:
        return None
    unit = next(iter(counts))
    matches = {}
    for candidate in document.sources:
        if (candidate.id not in page.source_ids or candidate.report_id != source.report_id
                or candidate.report_version != source.report_version or candidate.content_id != source.content_id):
            continue
        for field in ("excerpt", "mecanique_expliquee"):
            pointer = f"/contents/{content[0]}/{field}"
            quote = content[1].get(field)
            if (getattr(candidate, "json_pointer", None) != pointer or candidate.quote != quote
                    or not isinstance(quote, str) or not label <= _tokens(quote)):
                continue
            for amount in re.finditer(r"\d(?:[\d.,\u00a0\u202f ]*\d)?", quote):
                if Decimal(str(metric.value)) not in numbers(amount.group()):
                    continue
                tail = quote[amount.end():amount.end() + 100]
                first = re.findall(r"[\w]+", tail, re.UNICODE)[:2]
                prefix = _tokens(" ".join(first))
                count_prefix = (first and unit in _tokens(first[0])) or (unit in prefix and prefix <= specific)
                if (not tail.lstrip().startswith(("%", "$", "€", "£"))
                        and count_prefix and specific <= _tokens(tail)):
                    matches[(pointer, quote)] = candidate
    return next(iter(matches.values())) if len(matches) == 1 else None



_SMALL_COUNTS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "sept": 7,
    "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12}
_ENUM_UNITS = {"format", "formats", "type", "types", "category", "categories", "catégorie", "catégories"}


def _omit_derived_enumeration(page, metric, source, normalizations):
    """Downgrade a counted explicit list, never manufacture a numerical witness.

    Only small count displays and a unique same-page closed enumeration qualify.
    Remove the redundant KPI and the count word, preserving the enumerated items
    and every source unchanged. Semantic review still checks those items.
    """
    value = Decimal(str(metric.value))
    if value != value.to_integral_value() or not 2 <= value <= 12:
        return False
    unit_pattern = "|".join(sorted(_ENUM_UNITS, key=len, reverse=True))
    display = re.fullmatch(r"\s*(\d+)\s+(" + unit_pattern + r")\s*", metric.display_value, re.IGNORECASE)
    if not display or int(display[1]) != value:
        return False
    unit = display[2].casefold()
    if not re.search(r"(?<!\w)" + re.escape(unit) + r"(?!\w)", metric.label, re.IGNORECASE):
        return False
    counts = "|".join(sorted(_SMALL_COUNTS, key=len, reverse=True))
    pattern = re.compile(r"(?<!\w)(?P<count>\d+|" + counts + r")\s+"
        r"(?:(?:[\w'-]+)\s+){0,5}(?P<unit>" + re.escape(unit) + r")\s*:\s*"
        r"(?P<items>[^.;:\n]+)", re.IGNORECASE)
    matches = []
    for field in ("paragraphs", "bullets"):
        for index, text in enumerate(getattr(page, field)):
            for match in pattern.finditer(text):
                word = match["count"].casefold()
                count = int(word) if word.isdigit() else _SMALL_COUNTS[word]
                items = [re.sub(r"^(?:and|et)\s+", "", item.strip(), flags=re.IGNORECASE)
                         for item in re.split(r"\s*,\s*|\s+(?:and|et)\s+", match["items"], flags=re.IGNORECASE)]
                if count == value and len(items) == count and all(0 < len(item) <= 100 for item in items):
                    matches.append((field, index, text, match))
    if len(matches) != 1:
        return False
    field, index, text, match = matches[0]
    end = match.end("count")
    while end < len(text) and text[end].isspace():
        end += 1
    updated = text[:match.start("count")] + text[end:]
    getattr(page, field)[index] = updated
    if normalizations is not None:
        normalizations.append({"kind": "DERIVED_ENUMERATION_METRIC_OMITTED",
            "page_id": page.page_id, "metric_label": metric.label,
            "value": metric.value, "source_id": source.id,
            "location": f"{field}/{index}", "before": text, "after": updated,
            "reason": "Comptage dérivé non chiffré par la citation : KPI et cardinalité retirés ; liste et preuves conservées pour relecture."})
    return True

def _structured_currency_witness(document, page, source, content, metric, display_matches):
    """Bind only a unique same-content amount with matching measure/actor/currency."""
    if not content or not display_matches:
        return None
    aliases = {"fines": "fine", "amendes": "fine", "amende": "fine"}
    def terms(text):
        return {aliases.get(t, t) for t in _tokens(text)}
    label = terms(metric.label)
    matches = []
    currencies = {"€": ("€", "eur"), "$": ("$", "usd"), "£": ("£", "gbp")}
    for index, quote in enumerate(content[1].get("chiffres") or []):
        parsed = _row(quote)
        if not parsed:
            continue
        parts, value = parsed
        currency = currencies.get(parts[2])
        measure = terms(parts[0]) - {"total", "estimated", "reported", "amount", "value"}
        actor = terms(parts[3])
        if (not currency or not any(c in metric.display_value.casefold() for c in currency)
                or not measure or not measure <= label
                or not actor or actor & {"none", "aucun", "unknown"}
                or not actor <= label
                or not display_matches(float(value), metric.display_value)):
            continue
        matches.append((index, quote, value))
    if len(matches) != 1:
        return None
    index, quote, value = matches[0]
    pointer = f"/contents/{content[0]}/chiffres/{index}"
    existing = next((s for s in document.sources
        if s.report_id == source.report_id and s.report_version == source.report_version
        and s.content_id == source.content_id and s.json_pointer == pointer and s.quote == quote), None)
    if existing is None:
        used = {s.id for s in document.sources}
        suffix = 1
        while f"KPI{suffix}" in used:
            suffix += 1
        existing = source.model_copy(update={"id": f"KPI{suffix}", "json_pointer": pointer, "quote": quote})
        document.sources.append(existing)
    if existing.id not in page.source_ids:
        page.source_ids.append(existing.id)
    metric.source_id = existing.id
    metric.value = float(value)
    return existing


def _page_duration_witness(document, page, metric, reports, display_matches):
    """Use a unique exact-label duration from a content already cited on this page.

    Never scan unrelated contents or use titles as proof. Actor presence must
    agree in the page narrative and a full analytical passage cited on it.
    """
    units = {"year": "year", "years": "year", "an": "year", "ans": "year",
             "annee": "year", "annees": "year", "month": "month", "months": "month",
             "mois": "month", "day": "day", "days": "day", "jour": "day", "jours": "day"}
    display = re.fullmatch(r"\s*([0-9]+(?:[.,][0-9]+)?)\s+([A-Za-zéè]+)\s*", metric.display_value)
    if not display or units.get(next(iter(_tokens(display[2])), "")) is None or not display_matches:
        return None
    display_unit = units[next(iter(_tokens(display[2])))]
    page_terms = _tokens(" ".join([page.title, *page.paragraphs, *page.bullets, page.takeaway]))
    matches = {}
    for anchor in list(document.sources):
        if anchor.id not in page.source_ids:
            continue
        report = reports.get((anchor.report_id, anchor.report_version))
        content = _content(report, anchor)
        if not content:
            continue
        # An existing analytical witness must itself mention the actor.
        pointer = getattr(anchor, "json_pointer", "")
        fields = {f"/contents/{content[0]}/{field}": content[1].get(field)
                  for field in ("excerpt", "signal_analytique", "mecanique_expliquee", "enjeu_strategique", "point_de_friction")}
        if pointer not in fields or fields[pointer] != anchor.quote:
            continue
        for index, quote in enumerate(content[1].get("chiffres") or []):
            parsed = _row(quote)
            if not parsed:
                continue
            parts, value = parsed
            actor = _tokens(parts[3])
            row_units = _tokens(parts[2])
            if (_tokens(parts[0]) != _tokens(metric.label)
                    or len(row_units) != 1 or units.get(next(iter(row_units))) != display_unit
                    or not actor or actor & {"aucun", "none", "unknown"}
                    or not actor <= page_terms or not actor <= _tokens(anchor.quote)
                    or Decimal(str(metric.value)) != value
                    or not display_matches(float(value), metric.display_value)):
                continue
            key = (anchor.report_id, anchor.report_version, anchor.content_id, index, quote)
            matches[key] = (anchor, content[0], index, quote)
    if len(matches) != 1:
        return None
    anchor, content_index, row_index, quote = next(iter(matches.values()))
    pointer = f"/contents/{content_index}/chiffres/{row_index}"
    witness = next((item for item in document.sources
        if item.report_id == anchor.report_id and item.report_version == anchor.report_version
        and item.content_id == anchor.content_id and item.json_pointer == pointer and item.quote == quote), None)
    if witness is None:
        used = {item.id for item in document.sources}
        suffix = 1
        while f"KPI{suffix}" in used:
            suffix += 1
        witness = anchor.model_copy(update={"id": f"KPI{suffix}", "json_pointer": pointer, "quote": quote})
        document.sources.append(witness)
    if witness.id not in page.source_ids:
        page.source_ids.append(witness.id)
    metric.source_id = witness.id
    return witness


def normalize_monthly_metrics(document, corpus, numbers, normalizations=None, *, display_matches=None):
    sources = {source.id: source for source in document.sources}
    reports = {(report.report_id, report.version_number): report.payload for report in corpus.reports}
    # Calendar dates on the cover/bibliography are not quantitative claims.
    narrative = " ".join([
        text for page in document.pages for text in
        [page.title, page.eyebrow, *page.paragraphs, *page.bullets, page.takeaway, *page.cautions]
        if page.layout not in {"COVER", "SOURCES"}
    ])
    narrative_values = numbers(narrative)
    for page in document.pages:
        retained = []
        has_narrative = any(text.strip() for text in [*page.paragraphs, *page.bullets, page.takeaway])
        for metric in page.metrics:
            source = sources[metric.source_id]
            report = reports.get((source.report_id, source.report_version))
            content = _content(report, source)
            cited = _cited_number(content, source) if content else None
            if (cited and display_matches and _unit_agrees(cited[0], metric)
                    and display_matches(float(cited[1]), metric.display_value)
                    and Decimal(str(metric.value)) != cited[1]):
                before = metric.value
                metric.value = float(cited[1])
                if normalizations is not None:
                    normalizations.append({"kind": "CITED_NUMBER_VALUE_RECONCILED", "page_id": page.page_id,
                        "metric_label": metric.label, "source_id": source.id,
                        "before": before, "after": metric.value, "json_pointer": source.json_pointer,
                        "reason": "L’affichage concorde avec le coefficient du champ chiffré cité intégralement."})
            if content and Decimal(str(metric.value)) not in numbers(source.quote):
                before = metric.value
                bound = _structured_currency_witness(document, page, source, content, metric, display_matches)
                if bound is not None:
                    sources[bound.id] = bound
                    if normalizations is not None:
                        normalizations.append({"kind": "STRUCTURED_CURRENCY_WITNESS_BOUND",
                            "page_id": page.page_id, "old_source_id": source.id,
                            "source_id": bound.id, "before": before, "after": metric.value,
                            "json_pointer": bound.json_pointer,
                            "reason": "Ligne unique du même contenu : indicateur, acteur, devise et affichage concordants ; contexte soumis à relecture."})
                    source = bound
            if Decimal(str(metric.value)) not in numbers(source.quote):
                bound = _page_duration_witness(document, page, metric, reports, display_matches)
                if bound is not None:
                    sources[bound.id] = bound
                    if normalizations is not None:
                        normalizations.append({"kind": "PAGE_DURATION_WITNESS_BOUND",
                            "page_id": page.page_id, "old_source_id": source.id,
                            "source_id": bound.id, "value": metric.value,
                            "json_pointer": bound.json_pointer,
                            "reason": "Durée de même libellé et unité, avec acteur présent dans le texte et une preuve analytique déjà citée sur la page ; ligne structurée unique."})
                    source = bound
            value = Decimal(str(metric.value))
            if value in numbers(source.quote):
                # Presence only. This does not establish that label, context,
                # scale or interpretation correspond to the quoted observation.
                retained.append(metric)
                continue
            if not report or report.get("source_type") != "DIGEST_SUBJECT":
                retained.append(metric)
                continue
            existing = _existing_count_witness(document, page, source, content, metric, numbers) if content else None
            if existing is not None:
                metric.source_id = existing.id
                retained.append(metric)
                if normalizations is not None:
                    normalizations.append({"kind": "EXISTING_COUNT_WITNESS_REUSED", "page_id": page.page_id,
                        "metric_label": metric.label, "old_source_id": source.id, "source_id": existing.id,
                        "content_id": source.content_id, "value": metric.value, "json_pointer": existing.json_pointer,
                        "reason": "Passage intégral du même contenu, déjà cité sur la page ; compte suivi de son unité et de l’indicateur nommé. Contexte soumis à la relecture."})
                continue
            if has_narrative and _omit_derived_enumeration(page, metric, source, normalizations):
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
                if normalizations is not None and content:
                    normalizations.append({"kind": "UNRESOLVED_NUMERIC_WITNESS", "page_id": page.page_id,
                        "metric_label": metric.label, "source_id": source.id, "value": metric.value,
                        "selected_quote": source.quote,
                        "frozen_number_rows": (content[1].get("chiffres") or [])[:8]})
        page.metrics = retained
        if page.layout == "METRICS" and not retained and has_narrative:
            page.layout = "ANALYSIS"
