"""Create Gmail drafts for complete Subject Digests."""

import argparse
import base64
import json
import os
from datetime import date, timedelta
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from html import escape
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from core.automation import store

BLUE = "#143642"
BADGES = {
    "company": ("#dbeafe", "#1e40af"),
    "topic": ("#dcfce7", "#166534"),
    "solution": ("#ede9fe", "#5b21b6"),
    "keyword": ("#f1f5f9", "#334155"),
}


class DraftAttention(RuntimeError):
    """Draft preparation needs operator attention."""


def enabled():
    return os.environ.get("DIGEST_GMAIL_DRAFTS_ENABLED", "").lower() == "true"


def _escape(value):
    return escape(str(value or ""), quote=True)


def _paragraph(value):
    return _escape(value).replace("\n", "<br>")


def _source_url(value):
    if not isinstance(value, str) or any(char.isspace() for char in value):
        return ""
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"} and url.hostname:
            return value
    except ValueError:
        pass
    return ""


def _link(url, label):
    return f'<a style="color:#15566c;text-decoration:underline" href="{_escape(url)}">{_escape(label)}</a>'


def _badge(value):
    kind, label = (value.get("type"), value.get("label")) if isinstance(value, dict) else ("keyword", value)
    background, color = BADGES.get(kind, BADGES["keyword"])
    return (f'<span style="display:inline-block;background:{background};color:{color};'
            f'border-radius:16px;padding:4px 10px;margin:0 4px 4px 0;font-size:12px">{_escape(label)}</span>')


def _content_html(content, source_label, original_source):
    curator = _link("https://www.getcurator.ai/feed?analysis_id=" + quote(str(content["id"]), safe=""), "GetCurator ↗")
    url = _source_url(content.get("source_url"))
    name = content.get("source_name") or content.get("source_title")
    source = _link(url, (name or original_source) + " ↗") if url else _escape(name)
    return (f'<li style="padding:6px 0;border-top:1px solid #e5ebed">'
            f'{_escape(content["title"])}<br>{curator}'
            f'{f" · {source_label} {source}" if source else ""}</li>')


def _subject(digest, french):
    start = date.fromisoformat(digest["period_start"])
    end = date.fromisoformat(digest["period_end"])

    if french:
        months = (
            "janvier", "février", "mars", "avril", "mai", "juin",
            "juillet", "août", "septembre", "octobre", "novembre", "décembre",
        )
        first = str(start.day)
        if (start.year, start.month) != (end.year, end.month):
            first += f" {months[start.month - 1]}"
        if start.year != end.year:
            first += f" {start.year}"
        last = f"{end.day} {months[end.month - 1]} {end.year}"
        return f"GetCurator | Votre Digest du {first} au {last}"

    months = (
        "January", "February", "March", "April", "May", "June",
        "July", "August", "September", "October", "November", "December",
    )
    first = f"{start.day} {months[start.month - 1]}"
    if start.year != end.year:
        first += f" {start.year}"
    last = f"{end.day} {months[end.month - 1]} {end.year}"
    return f"GetCurator | Your Digest for {first} – {last}"


def render(digest):
    """Return subject, plain text and inline-styled HTML for Gmail."""
    profile = digest["profile"]
    french = str(digest.get("language") or "").strip().lower().replace("_", "-").split("-")[0] == "fr"
    labels = (
        ("Votre briefing GetCurator", "Synthèse", "Sélection pour vous", "À suivre",
         "Pourquoi c’est important pour vous", "Contenus associés", "Source", "Source originale",
         "Aucun sujet n’atteint le seuil de pertinence.")
        if french else
        ("Your Intelligence Briefing by GetCurator", "Your Executive Brief", "Selected for You",
         "Also on Your Radar", "Why it matters to you", "Supporting content", "Source",
         "Original source", "No topics reached the relevance threshold.")
    )
    title, brief_label, must, nice, why, supporting, source, original, empty = labels
    period = f'{digest["period_start"]} – {digest["period_end"]}'
    identity = " · ".join(profile[key] for key in ("name", "role", "company") if profile.get(key))
    subject = _subject(digest, french)
    plain = [title, period, identity]
    html = [
        '<div style="font:14px/1.5 Arial,sans-serif;color:#172530;max-width:680px">',
        f'<div style="background:{BLUE};color:white;padding:24px;border-radius:8px">',
        f'<div style="font-size:12px">Weekly User Digest · {_escape(period)}</div>',
        f'<h2 style="margin:8px 0;font-size:24px">{title}</h2><div>{_escape(identity)}</div></div>',
    ]
    if brief := digest.get("executive_brief"):
        plain.extend([brief_label, brief])
        html.append(f'<div style="background:#edf4f4;padding:16px;margin:16px 0">'
                    f'<h3 style="color:{BLUE};margin:0 0 8px">{brief_label}</h3>{_paragraph(brief)}</div>')
    if not digest["cards"]:
        plain.append(empty)
        html.append(f"<p>{empty}</p>")
    for tier, heading in (("MUST", must), ("NICE", nice)):
        cards = [card for card in digest["cards"] if card["tier"] == tier]
        if not cards:
            continue
        plain.append(heading)
        html.append(f'<h3 style="color:{BLUE};border-bottom:1px solid #dbe5e8">{heading}</h3>')
        for card in cards:
            contents = card["contents"]
            plain.extend([card["title"], card["development"], f'{why}\n{card["reason"]}',
                          f"{supporting} ({len(contents)})"])
            for content in contents:
                url = "https://www.getcurator.ai/feed?analysis_id=" + quote(str(content["id"]), safe="")
                plain.append(f'{content["title"]}\n{url}')
                if original_url := _source_url(content.get("source_url")):
                    plain.append(f"{source}: {original_url}")
            refs = "".join(_content_html(content, source + ":", original) for content in contents)
            badges = "".join(_badge(value) for value in (card.get("badges") or []))
            html.extend([
                f'<div style="border:1px solid #dbe5e8;border-left:4px solid {BLUE};padding:16px;margin:12px 0">',
                f'<h4 style="color:{BLUE};font-size:20px;margin:0 0 8px">{_escape(card["title"])}</h4>',
                badges,
                f'<p>{_paragraph(card["development"])}</p>',
                f'<p style="background:#f4f7f8;padding:8px"><strong>{why}</strong><br>{_paragraph(card["reason"])}</p>',
                f'<p style="color:#4b6470;font-size:12px"><strong>{supporting} ({len(contents)})</strong></p>',
                f'<ul style="list-style:none;padding:0;font-size:12px;color:#405962">{refs}</ul></div>',
            ])
    html.append("</div>")
    return subject, "\n\n".join(plain), "".join(html)


def _address(value):
    try:
        address = Address(addr_spec=str(value or "").strip())
        if address.username and address.domain:
            return address
    except (ValueError, HeaderParseError):
        pass
    raise DraftAttention("Adresse email manquante ou invalide.")


def _access_token():
    values = {key: os.environ.get("DIGEST_GMAIL_" + key.upper()) for key in
              ("client_id", "client_secret", "refresh_token")}
    if not all(values.values()):
        raise DraftAttention("Connexion OAuth Gmail à configurer.")
    request = Request("https://oauth2.googleapis.com/token", data=urlencode({
        **values, "grant_type": "refresh_token",
    }).encode())
    try:
        with urlopen(request, timeout=20) as response:
            return json.load(response)["access_token"]
    except HTTPError as exc:
        raise DraftAttention(f"Connexion OAuth Gmail refusée (HTTP {exc.code}).") from None
    except (URLError, TimeoutError, ValueError, KeyError):
        raise DraftAttention("Connexion OAuth Gmail indisponible.") from None


def _draft_request(sender, recipient, digest):
    subject, plain, html = render(digest)
    email = EmailMessage()
    email["From"] = sender
    email["To"] = recipient
    email["Subject"] = subject
    email.set_content(plain)
    email.add_alternative(html, subtype="html")
    raw = base64.urlsafe_b64encode(email.as_bytes()).decode("ascii")
    return Request(
        "https://gmail.googleapis.com/gmail/v1/users/" + quote(sender.addr_spec, safe="") + "/drafts",
        data=json.dumps({"message": {"raw": raw}}).encode(),
        headers={"Authorization": "Bearer " + _access_token(), "Content-Type": "application/json"},
    )


def create(digest, account, *, test=False):
    if (account.get("IS_ACTIVE") is not True or account.get("PROFILE_TYPE") != "USER"
            or account.get("ID_USER") != digest.get("user_id")):
        raise DraftAttention("Brouillon réservé au propriétaire actif d’un Digest User.")
    start = date.fromisoformat(digest["period_start"])
    end = date.fromisoformat(digest.get("coverage_end") or digest["period_end"])
    if digest.get("is_provisional") or start.weekday() != 0 or end != start + timedelta(days=6):
        raise DraftAttention("Le Digest doit couvrir une semaine complète.")
    sender = _address(os.environ.get("DIGEST_GMAIL_MAILBOX"))
    recipient = sender if test else _address(account.get("EMAIL"))
    mode = "test" if test else "production"
    key = f'{sender.addr_spec.lower()}/{mode}/{digest["id"]}'
    path = f"digest-gmail/{key}.json"
    with store.Lease("digest-gmail/" + key) as lease:
        previous = store.read(path)
        if previous and previous.get("status") != "REJECTED":
            if previous.get("draft_id"):
                return previous["draft_id"]
            raise DraftAttention("Création Gmail incertaine. Vérifier les brouillons Gmail avant toute nouvelle tentative.")
        request = _draft_request(sender, recipient, digest)
        lease.check()
        store.write(path, {"status": "CREATING", "at": store.stamp()}, create=previous is None)
        try:
            with urlopen(request, timeout=30) as response:
                draft_id = json.load(response)["id"]
        except HTTPError as exc:
            if exc.code in {400, 401, 403, 404, 429}:
                lease.check()
                store.write(path, {"status": "REJECTED", "http_status": exc.code, "at": store.stamp()})
                raise DraftAttention(f"Gmail a refusé le brouillon (HTTP {exc.code}).") from None
            raise DraftAttention(f"Création Gmail incertaine (HTTP {exc.code}). Vérifier la boîte Gmail.") from None
        except (URLError, TimeoutError, OSError, ValueError, KeyError):
            raise DraftAttention("Création Gmail incertaine. Vérifier la boîte Gmail.") from None
        lease.check()
        store.write(path, {"status": "CREATED", "draft_id": draft_id, "at": store.stamp()})
        return draft_id


def main():
    from core.digest.subject_production_service import read_subject_digest
    from core.user.user_service import get_user_by_id

    parser = argparse.ArgumentParser(description="Créer un brouillon Gmail pour un Digest User.")
    parser.add_argument("digest_id")
    parser.add_argument(
        "--real-recipient",
        action="store_true",
        help="Utiliser l’adresse email du compte User propriétaire du Digest.",
    )
    args = parser.parse_args()
    digest = read_subject_digest(args.digest_id)
    if not digest:
        parser.exit(1, "Digest introuvable.\n")
    try:
        draft_id = create(
            digest,
            get_user_by_id(digest["user_id"]) or {},
            test=not args.real_recipient,
        )
    except DraftAttention as exc:
        parser.exit(1, f"{exc}\n")
    print(f"Brouillon Gmail créé ou déjà enregistré : {draft_id}")


if __name__ == "__main__":
    main()
