"""Faits fiables : resume Wikipedia en francais (gratuit, sans cle).

Le petit modele local se trompe sur des faits simples (« l'Australie n'a pas une
seule capitale ») : pour une question de culture generale, on lit Wikipedia.
"""
import html
import json
import re
import urllib.parse
import urllib.request

from core.registre import outil

UA = "ATLAS-assistant/1.0 (assistant vocal personnel, usage prive)"


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read())


_VIDES = {"qui", "que", "quoi", "est", "les", "des", "une", "aux", "sur", "dans", "pour",
          "par", "avec", "quel", "quelle", "quels", "the", "and", "c'est", "parle", "moi"}


def _mots(texte):
    from core.util import sans_accents
    return {m for m in re.sub(r"[^a-z0-9]+", " ", sans_accents(str(texte).lower())).split()
            if len(m) >= 3 and m not in _VIDES}


_GENERIQUES = {"jeu", "jeux", "video", "videos", "film", "serie", "livre", "ville", "pays",
               "invente", "inventeur", "histoire", "capitale", "definition", "signifie"}


def _mot_cle(sujet):
    """Le mot qui compte : un sigle (« VTT »), sinon le plus long mot non generique."""
    sigles = re.findall(r"\b[A-Z]{2,6}\b", str(sujet))
    if sigles:
        return _mots(sigles[0]).pop() if _mots(sigles[0]) else sigles[0].lower()
    mots = sorted(_mots(sujet) - _GENERIQUES, key=len, reverse=True)
    return mots[0] if mots else None


def _candidats(sujet, langue):
    """[(titre, resume, lien)] des 4 premiers resultats, en UNE requete (generator=search
    + extracts) : Wikipedia limite vite les requetes repetees (erreur 429)."""
    url = f"https://{langue}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "query", "generator": "search", "gsrsearch": sujet, "gsrlimit": 4,
         "prop": "extracts|info", "exintro": 1, "explaintext": 1, "exlimit": 4,
         "inprop": "url", "format": "json", "formatversion": 2})
    pages = sorted(_get(url).get("query", {}).get("pages", []), key=lambda p: p.get("index", 99))
    return [(p["title"], p.get("extract", ""), p.get("fullurl", "")) for p in pages]


def _trouver(sujet):
    """(titre, langue, resume, lien, dedie) ou None. Le premier resultat seul trompait :
    « Descenders » -> Omori. On exige le mot cle dans le titre
    (article dedie) ou, a defaut, dans le resume (article qui en parle)."""
    cle = _mot_cle(sujet)
    for langue in ("fr", "en"):
        candidats = _candidats(sujet, langue)
        if not candidats:
            continue
        if cle is None:
            titre, resume, lien = candidats[0]
            return titre, langue, resume, lien, True
        for titre, resume, lien in candidats:
            if cle in _mots(titre):
                return titre, langue, resume, lien, True
        for titre, resume, lien in candidats[:2]:
            if cle in _mots(resume):
                return titre, langue, resume, lien, False
    return None


@outil(
    nom="wikipedia",
    description="Resume Wikipedia (francais) d'un sujet : personne, lieu, objet, "
                "evenement, notion. Pour 'c'est quoi ...', 'qui est ...', 'parle-moi de "
                "...', 'quelle est la capitale de ...', une question de culture generale "
                "dont tu n'es pas certain.",
    parametres={
        "type": "object",
        "properties": {"sujet": {"type": "string", "description": "Le sujet ou la question."}},
        "required": ["sujet"],
    },
    lent=True,
    phrase_attente="Je regarde sur Wikipedia.",
)
def wikipedia(sujet: str) -> str:
    sujet = " ".join(str(sujet or "").split())
    if not sujet:
        return "Sur quel sujet ?"
    try:
        trouve = _trouver(sujet)
    except Exception as e:
        return f"Wikipedia ne repond pas ({str(e)[:80]})."
    if trouve is None:
        return f"Wikipedia n'a pas d'article sur « {sujet} »."
    titre, langue, resume, lien, dedie = trouve
    extrait = html.unescape(re.sub(r"\s+", " ", resume or "")).strip()
    if not extrait:
        return f"Pas de resume Wikipedia pour « {titre} »."
    try:
        from core import ecran
        ecran.montrer("web", titre=f"Wikipedia : {titre}",
                      resultats=[{"titre": titre, "lien": lien, "extrait": extrait[:300]}])
    except Exception:
        pass
    source = "Wikipedia" if langue == "fr" else "Wikipedia en anglais (resume-le en francais)"
    if not dedie:
        source += f" (pas d'article dedie a « {sujet} » ; l'article suivant en parle)"
    return (f"{source}, article « {titre} » : {extrait[:900]}\n(Reponds en t'appuyant "
            "UNIQUEMENT sur ce resume, sans rien inventer ni deformer.)")
