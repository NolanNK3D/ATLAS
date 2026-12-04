"""Statistiques YouTube d'une chaine, gratuites et sans cle API.

Source : le flux RSS public de la chaine (15 dernieres videos : titre, date, vues,
likes). L'identifiant de chaine (UC...) est retrouve une fois depuis la page
@pseudo puis memorise dans config.yaml (youtube.channel_id).

Config :
  youtube:
    chaine: "@tonpseudo"      # ta chaine (par defaut pour « mes vues »)
"""
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime

from core import ecran
from core.config import definir, reglage
from core.registre import outil

_NS = {"a": "http://www.w3.org/2005/Atom", "m": "http://search.yahoo.com/mrss/",
       "yt": "http://www.youtube.com/xml/schemas/2015"}
# Cookie de consentement : sans lui, YouTube peut renvoyer la page RGPD en Europe.
_ENTETES = {"User-Agent": "Mozilla/5.0", "Accept-Language": "fr-FR", "Cookie": "SOCS=CAI; CONSENT=YES+1"}


def _get(url):
    req = urllib.request.Request(url, headers=_ENTETES)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read().decode("utf-8", "replace")


def _identifiant(chaine):
    """UC... d'une chaine donnee par @pseudo, URL ou identifiant."""
    chaine = str(chaine or "").strip()
    m = re.search(r"(UC[\w-]{22})", chaine)
    if m:
        return m.group(1)
    pseudo = chaine.rsplit("/", 1)[-1]
    pseudo = pseudo if pseudo.startswith("@") else "@" + pseudo.replace(" ", "")
    html = _get("https://www.youtube.com/" + urllib.parse.quote(pseudo))
    m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', html)
    return m.group(1) if m else None


def _videos(channel_id):
    racine = ET.fromstring(_get(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"))
    nom = racine.findtext("a:title", "", _NS)
    videos = []
    for e in racine.findall("a:entry", _NS):
        stats = e.find("m:group/m:community/m:statistics", _NS)
        note = e.find("m:group/m:community/m:starRating", _NS)
        videos.append({
            "titre": e.findtext("a:title", "", _NS),
            "date": datetime.fromisoformat(e.findtext("a:published", "", _NS).replace("Z", "+00:00")),
            "vues": int(stats.get("views", 0)) if stats is not None else 0,
            "likes": int(note.get("count", 0)) if note is not None else 0,
            "lien": f"https://www.youtube.com/watch?v={e.findtext('yt:videoId', '', _NS)}",
        })
    return nom, videos


def _nombre(n):
    return f"{n:,}".replace(",", " ")


@outil(
    nom="youtube_stats",
    description="Statistiques YouTube : vues et likes des dernieres videos d'une chaine "
                "(la chaine de l'utilisateur par defaut). Pour 'combien de vues sur ma "
                "derniere video', 'comment marche ma chaine', 'stats de la chaine de X'. "
                "Jamais pour 'va sur YouTube' ou 'ouvre YouTube' : ca, c'est browser_open.",
    parametres={
        "type": "object",
        "properties": {"chaine": {"type": "string",
                                  "description": "@pseudo d'une autre chaine (vide = la sienne)."}},
    },
    lent=True,
    phrase_attente="Je regarde YouTube.",
)
def youtube_stats(chaine: str = "") -> str:
    a_moi = not str(chaine or "").strip()
    try:
        if a_moi:
            channel_id = reglage("youtube.channel_id", "")
            if not channel_id:
                pseudo = reglage("youtube.chaine", "")
                if not pseudo:
                    return ("Je ne connais pas encore ta chaine YouTube : ajoute "
                            "youtube: chaine: \"@tonpseudo\" dans config.yaml.")
                channel_id = _identifiant(pseudo)
                if channel_id:
                    definir("youtube.channel_id", channel_id)
        else:
            channel_id = _identifiant(chaine)
        if not channel_id:
            return f"Je ne trouve pas la chaine {chaine or reglage('youtube.chaine', '')}."
        nom, videos = _videos(channel_id)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return f"Je ne trouve pas la chaine {chaine or reglage('youtube.chaine', '')}."
        return f"YouTube ne repond pas (erreur {e.code})."
    except Exception as e:
        return f"YouTube ne repond pas ({str(e)[:100]})."
    if not videos:
        return f"La chaine {nom} n'a aucune video publique."
    derniere = videos[0]
    moyenne = sum(v["vues"] for v in videos) // len(videos)
    lignes = [f"{v['date']:%d/%m} · {_nombre(v['vues'])} vues · {_nombre(v['likes'])} likes · {v['titre']}"
              for v in videos]
    ecran.montrer("texte", titre=f"YouTube — {nom}",
                  contenu=f"Moyenne sur {len(videos)} videos : {_nombre(moyenne)} vues\n\n" + "\n".join(lignes))
    ecart = (derniere["vues"] - moyenne) * 100 // max(moyenne, 1)
    return (f"Chaine {nom}. Derniere video « {derniere['titre']} » du {derniere['date']:%d/%m} : "
            f"{_nombre(derniere['vues'])} vues et {_nombre(derniere['likes'])} likes, "
            f"soit {abs(ecart)} % {'au-dessus' if ecart >= 0 else 'en dessous'} de la moyenne "
            f"des {len(videos)} dernieres ({_nombre(moyenne)} vues). Detail a l'ecran.")
