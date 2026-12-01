"""Deterministic Monthly pagination: preserve text blocks and frozen proofs."""
import copy

TEXT_LIMIT = 2200
PAGE_LIMIT = 40


def _weight(blocks):
    return sum(len(text) for _, text in blocks)


def _fits(blocks):
    return (_weight(blocks) <= TEXT_LIMIT
            and sum(field == "paragraphs" for field, _ in blocks) <= 3
            and sum(field == "bullets" for field, _ in blocks) <= 4)


def _partition(blocks):
    groups, current = [], []
    for block in blocks:
        if not _fits([block]):
            raise ValueError("Un passage dépasse la capacité d’une page ; aucune coupe automatique du texte n’est autorisée.")
        if current and not _fits([*current, block]):
            groups.append(current)
            current = []
        current.append(block)
    if current:
        groups.append(current)
    # Keep contiguous reading order, but avoid a last page of one short bullet.
    # Each move strictly reduces the adjacent weight difference.
    changed = True
    while changed:
        changed = False
        for index in range(len(groups) - 1):
            left, right = groups[index:index + 2]
            before = abs(_weight(left) - _weight(right))
            if _weight(left) > _weight(right) and len(left) > 1:
                a, b = left[:-1], [left[-1], *right]
            elif len(right) > 1:
                a, b = [*left, right[0]], right[1:]
            else:
                continue
            if _fits(a) and _fits(b) and abs(_weight(a) - _weight(b)) < before:
                groups[index:index + 2] = [a, b]
                changed = True
    return groups


def prepare_monthly_pages(payload, language="en", normalizations=None):
    result = copy.deepcopy(payload)
    if not isinstance(result, dict) or not isinstance(result.get("pages"), list):
        return result
    if not isinstance(result.get("sources"), list):
        return result
    known = {s.get("id") for s in result["sources"] if isinstance(s, dict) and isinstance(s.get("id"), str)}
    used = {p.get("page_id") for p in result["pages"] if isinstance(p, dict) and isinstance(p.get("page_id"), str)}
    pages = []
    for page in result["pages"]:
        if not isinstance(page, dict):
            pages.append(page)
            continue
        # A metric/point already identifies its saved source: attach that same
        # existing reference to its page. Unknown references remain errors.
        if isinstance(page.get("source_ids"), list):
            metrics = page.get("metrics")
            numeric = [m.get("source_id") for m in metrics if isinstance(m, dict)] if isinstance(metrics, list) else []
            chart = page.get("chart")
            if isinstance(chart, dict) and isinstance(chart.get("points"), list):
                numeric.extend(p.get("source_id") for p in chart.get("points", []) if isinstance(p, dict))
            missing = list(dict.fromkeys(s for s in numeric if isinstance(s, str) and s in known and s not in page["source_ids"]))
            page["source_ids"].extend(missing)
            if missing and normalizations is not None:
                normalizations.append({"code": "NUMERIC_PAGE_REFERENCES", "page_id": page.get("page_id"), "source_ids": missing})
        paragraphs, bullets = page.get("paragraphs"), page.get("bullets")
        if (page.get("layout") in {"COVER", "SOURCES"}
                or not isinstance(page.get("page_id"), str)
                or not isinstance(paragraphs, list) or not isinstance(bullets, list)
                or not all(isinstance(text, str) for text in paragraphs + bullets)):
            pages.append(page)
            continue
        blocks = [(field, text) for field in ("paragraphs", "bullets") for text in page[field]]
        if _fits(blocks):
            pages.append(page)
            continue
        groups = _partition(blocks)
        ids = []
        for index, group in enumerate(groups):
            part = copy.deepcopy(page)
            part["paragraphs"] = [text for field, text in group if field == "paragraphs"]
            part["bullets"] = [text for field, text in group if field == "bullets"]
            if index:
                suffix = 1
                while f"{page['page_id']}-cont-{suffix}" in used:
                    suffix += 1
                part["page_id"] = f"{page['page_id']}-cont-{suffix}"
                used.add(part["page_id"])
                title = page.get("title", "")
                continued = " (suite)" if language == "fr" else " (continued)"
                if isinstance(title, str) and len(title + continued) <= 160:
                    part["title"] = title + continued
                part.update(layout="ANALYSIS", metrics=[], chart=None)
            if index != len(groups) - 1:
                part.update(takeaway="", cautions=[])
            pages.append(part)
            ids.append(part.get("page_id"))
        if normalizations is not None:
            normalizations.append({"code": "MONTHLY_PAGINATION", "page_id": page.get("page_id"),
                "page_ids": ids, "before_characters": _weight(blocks),
                "after_characters": [_weight(group) for group in groups]})
    if len(pages) > PAGE_LIMIT:
        raise ValueError("La pagination conservant tous les textes dépasserait la limite de 40 pages.")
    result["pages"] = pages
    return result
