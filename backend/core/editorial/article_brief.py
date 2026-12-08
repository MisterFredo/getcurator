"""Editorial brief stored with an Article proposal."""

LIMITS = {"reader": 1000, "thesis": 2000, "implications": 3000}


def validate_brief(value):
    if not isinstance(value, dict):
        raise ValueError("Le brief Article doit préciser le lecteur, la thèse et les implications.")
    result = {}
    for key, limit in LIMITS.items():
        text = value.get(key)
        if not isinstance(text, str) or not text.strip() or len(text.strip()) > limit:
            raise ValueError(f"Champ invalide dans le brief Article : {key}.")
        result[key] = text.strip()
    return result
