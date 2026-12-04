"""Actualites et reseaux sociaux, gratuits et sans compte.

- actualites : Google Actualites (flux RSS public, en francais), filtrable par
  anciennete (« ce qui s'est passe dans l'IA ces deux dernieres heures »).
- reseaux_sociaux : publications recentes sur un sujet, sur Reddit (flux RSS
  public), Mastodon (fil public d'un mot-diese) et Hacker News (API Algolia).
  Bluesky et X demandent un compte : non utilises.
Chaque source qui ne repond pas est simplement ignoree (Reddit limite parfois).
Les resultats s'affichent aussi sur l'ecran du HUD.
"""
import datetime as dt
import html
import json
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from core import ecran
from core.registre import outil
from core.util import sans_accents

UA = "Mozilla/5.0 (X11; Linux x86_64) ATLAS/1.0"


def _lire(url, timeout=10):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _maintenant():
    return dt.datetime.now(dt.timezone.utc)


def _il_y_a(quand):
    minutes = max(0, int((_maintenant() - quand).total_seconds() // 60))
    if minutes < 60:
        return f"il y a {minutes} min"
    heures = minutes // 60
    if heures < 48:
        return f"il y a {heures} h"
    return f"il y a {heures // 24} jours"


def _heures(valeur, defaut=24):
    try:
        return max(1, min(int(float(valeur)), 24 * 7))
    except (TypeError, ValueError):
        return defaut


def _nettoyer(texte, n=200):
    texte = re.sub(r"<[^>]+>", " ", html.unescape(str(texte or "")))
    return " ".join(texte.split())[:n]


# ------------------------------------------------------------------ actualites

def _google_actualites(sujet, heures):
    q = f"{sujet} when:{heures}h" if heures < 24 * 7 else sujet
    url = ("https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": q, "hl": "fr", "gl": "FR", "ceid": "FR:fr"}))
    racine = ET.fromstring(_lire(url))
    articles = []
    for item in racine.iter("item"):
        try:
            quand = parsedate_to_datetime(item.findtext("pubDate"))
        except (TypeError, ValueError):
            continue
        titre = item.findtext("title") or ""
        source = item.findtext("source") or ""
        if source and titre.endswith(" - " + source):
            titre = titre[: -len(source) - 3]
        articles.append({"titre": _nettoyer(titre), "source": source, "quand": quand,
                         "lien": item.findtext("link") or ""})
    return articles


@outil(
    nom="actualites",
    description="Dernieres actualites sur un sujet (Google Actualites, en francais), avec "
                "leur anciennete. Pour 'quoi de neuf dans l'IA', 'qu'est-ce qui se passe "
                "dans le VTT', 'les infos des deux dernieres heures', 'l'actu du jour'.",
    parametres={
        "type": "object",
        "properties": {
            "sujet": {"type": "string", "description": "Sujet (ex. intelligence artificielle). "
                                                       "'a la une' pour l'actu generale."},
            "depuis_heures": {"type": "integer",
                              "description": "Anciennete maximale en heures (defaut 24)."},
        },
        "required": ["sujet"],
    },
    lent=True,
    phrase_attente="Je regarde les dernieres actus.",
)
def actualites(sujet: str, depuis_heures: int = 24) -> str:
    sujet = " ".join(str(sujet or "").split()) or "a la une"
    heures = _heures(depuis_heures)
    try:
        articles = _google_actualites(sujet, heures)
    except Exception as e:
        return f"Les actualites ne repondent pas ({str(e)[:80]})."
    limite = _maintenant() - dt.timedelta(hours=heures)
    articles = sorted((a for a in articles if a["quand"] >= limite),
                      key=lambda a: a["quand"], reverse=True)[:8]
    periode = f"{heures} h" if heures < 48 else f"{heures // 24} jours"
    if not articles:
        return f"Je ne trouve aucune actualite sur « {sujet} » ces dernieres {periode}."
    ecran.montrer("web", titre=f"Actualites : {sujet}", resultats=[
        {"titre": a["titre"], "lien": a["lien"],
         "extrait": f"{a['source']} · {_il_y_a(a['quand'])}"} for a in articles])
    lignes = [f"- {a['titre']} ({a['source']}, {_il_y_a(a['quand'])})" for a in articles]
    return (f"{len(articles)} actualites sur « {sujet} » (moins de {periode}), de la plus "
            "recente a la plus ancienne. Resume les points importants en quelques phrases "
            "parlees, sans lire les sources :\n" + "\n".join(lignes))


# ------------------------------------------------------------- reseaux sociaux

def _reddit(sujet, heures):
    t = "hour" if heures <= 1 else "day" if heures <= 24 else "week"
    # « top » sur la periode : ce qui fait reagir, plutot que le dernier post venu.
    url = "https://www.reddit.com/search.rss?" + urllib.parse.urlencode(
        {"q": sujet, "sort": "new" if t == "hour" else "top", "t": t})
    ns = {"a": "http://www.w3.org/2005/Atom"}
    racine = ET.fromstring(_lire(url))
    posts = []
    for e in racine.findall("a:entry", ns):
        try:
            quand = dt.datetime.fromisoformat(e.findtext("a:updated", "", ns))
        except ValueError:
            continue
        cat = e.find("a:category", ns)
        lieu = cat.get("label", "") if cat is not None else ""
        lien = e.find("a:link", ns)
        posts.append({"source": f"Reddit {lieu}".strip(), "texte": _nettoyer(e.findtext("a:title", "", ns)),
                      "quand": quand, "lien": lien.get("href", "") if lien is not None else ""})
    return posts


def _mastodon(sujet, _heures):
    tag = re.sub(r"[^a-z0-9]", "", sans_accents(sujet.lower()))
    if not tag:
        return []
    url = f"https://mastodon.social/api/v1/timelines/tag/{tag}?limit=20"
    posts = []
    for p in json.loads(_lire(url)):
        if p.get("language") not in (None, "fr", "en"):
            continue
        posts.append({"source": "Mastodon @" + (p.get("account") or {}).get("acct", "?"),
                      "texte": _nettoyer(p.get("content")),
                      "quand": dt.datetime.fromisoformat(p["created_at"].replace("Z", "+00:00")),
                      "lien": p.get("url") or ""})
    return posts


def _hacker_news(sujet, heures):
    depuis = int((_maintenant() - dt.timedelta(hours=heures)).timestamp())
    url = "https://hn.algolia.com/api/v1/search_by_date?" + urllib.parse.urlencode(
        {"query": sujet, "tags": "story", "hitsPerPage": 10,
         "numericFilters": f"created_at_i>{depuis}"})
    posts = []
    for h in json.loads(_lire(url)).get("hits", []):
        posts.append({"source": f"Hacker News ({h.get('points', 0)} points)",
                      "texte": _nettoyer(h.get("title")),
                      "quand": dt.datetime.fromtimestamp(h["created_at_i"], dt.timezone.utc),
                      "lien": h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}"})
    return posts


def _pertinent(texte, sujet):
    """Le texte contient-il le sujet (un de ses mots, en mot entier) ? Les recherches
    Reddit et Mastodon remontent sinon des posts sans rapport (« ia » dans un mot)."""
    t = " " + " ".join(re.sub(r"[^a-z0-9]+", " ", sans_accents(str(texte).lower())).split()) + " "
    mots = [m for m in re.sub(r"[^a-z0-9]+", " ", sans_accents(sujet.lower())).split() if len(m) >= 2]
    return bool(mots) and any(f" {m} " in t for m in mots)


_SOURCES = {"reddit": _reddit, "mastodon": _mastodon, "hacker news": _hacker_news}


@outil(
    nom="reseaux_sociaux",
    description="Ce qui se dit en ce moment sur les reseaux sociaux a propos d'un sujet "
                "(Reddit, Mastodon, Hacker News), avec l'anciennete des publications. "
                "Pour 'qu'est-ce qu'on dit de ... sur les reseaux', 'les derniers posts sur "
                "...', 'ca parle de quoi sur Reddit'.",
    parametres={
        "type": "object",
        "properties": {
            "sujet": {"type": "string"},
            "depuis_heures": {"type": "integer", "description": "Anciennete max (defaut 24)."},
            "source": {"type": "string", "enum": ["tout", "reddit", "mastodon", "hacker news"],
                       "description": "Reseau a consulter (defaut : tout)."},
        },
        "required": ["sujet"],
    },
    lent=True,
    phrase_attente="Je regarde ce qui se dit sur les reseaux.",
)
def reseaux_sociaux(sujet: str, depuis_heures: int = 24, source: str = "tout") -> str:
    sujet = " ".join(str(sujet or "").split())
    if not sujet:
        return "Sur quel sujet ?"
    heures = _heures(depuis_heures)
    choix = sans_accents(str(source or "tout").lower())
    sources = {n: f for n, f in _SOURCES.items() if choix in ("tout", "") or n.startswith(choix)} \
        or _SOURCES
    posts, muettes = [], []
    for nom, fonction in sources.items():
        try:
            posts += fonction(sujet, heures)
        except Exception:
            muettes.append(nom)
    limite = _maintenant() - dt.timedelta(hours=heures)
    posts = sorted((p for p in posts if p["quand"] >= limite and _pertinent(p["texte"], sujet)),
                   key=lambda p: p["quand"], reverse=True)[:10]
    note = f" ({', '.join(muettes)} ne repond pas)" if muettes else ""
    if not posts:
        return f"Rien de recent sur « {sujet} » sur les reseaux{note}."
    ecran.montrer("web", titre=f"Reseaux : {sujet}", resultats=[
        {"titre": p["texte"][:120], "lien": p["lien"],
         "extrait": f"{p['source']} · {_il_y_a(p['quand'])}"} for p in posts])
    lignes = [f"- {p['texte'][:160]} ({p['source']}, {_il_y_a(p['quand'])})" for p in posts]
    return (f"Publications recentes sur « {sujet} »{note}. Resume les tendances en quelques "
            "phrases parlees :\n" + "\n".join(lignes))
