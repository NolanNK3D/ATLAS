"""Recherche web (DuckDuckGo) + actualites (Google Actualites), triees.

Vu en vrai (2026-10-01) : « les blocus des lycees a Lyon » renvoyait une video
YouTube a moitie en russe, un lycee de Germaine Tillion et un site d'anime russe.
On recupere donc plus de resultats, on ecarte les textes dans un autre alphabet,
on ne garde que ceux qui contiennent les mots de la demande (les noms propres,
comme « Lyon », sont obligatoires) et on ajoute les articles d'actualite.
"""
import re
from concurrent.futures import ThreadPoolExecutor

from core.registre import outil
from core.util import sans_accents

_VIDES = {"les", "des", "une", "pour", "avec", "dans", "sur", "aux", "est", "sont", "que",
          "qui", "quoi", "comment", "quel", "quelle", "quels", "quelles", "infos", "info",
          "informations", "information", "actualite", "actualites", "derniers", "dernieres",
          "trouve", "cherche", "prix", "2024", "2025", "2026", "2027"}


def _racine(mot):
    """« lycées » -> « lycee » ; pluriels simples confondus."""
    mot = sans_accents(mot.lower())
    return mot[:-1] if len(mot) > 4 and mot[-1] in "sx" else mot


def _mots_cles(requete):
    """(tous les mots utiles, noms propres obligatoires)."""
    mots = re.findall(r"[\w'-]+", str(requete))
    utiles, obligatoires = [], []
    for i, m in enumerate(mots):
        racine = _racine(m)
        if len(racine) < 3 or racine in _VIDES:
            continue
        utiles.append(racine)
        if i > 0 and m[:1].isupper() and not m.isupper():
            obligatoires.append(racine)
    return utiles, obligatoires


def _latin(texte):
    lettres = [c for c in texte if c.isalpha()]
    if not lettres:
        return True
    return sum(1 for c in lettres if ord(c) < 0x250) / len(lettres) >= 0.8


def _score(resultat, utiles, obligatoires):
    texte = f"{resultat.get('titre', '')} {resultat.get('extrait', '')}"
    if not _latin(texte):
        return -1
    racines = {_racine(m) for m in re.findall(r"[\w'-]+", texte)}
    if any(o not in racines for o in obligatoires):
        return -1
    return sum(1 for u in utiles if u in racines)


def _ddg(requete):
    try:
        from ddgs import DDGS
    except ImportError:
        from duckduckgo_search import DDGS
    with DDGS() as ddgs:
        return [{"titre": r.get("title", ""), "lien": r.get("href", ""), "extrait": r.get("body", ""),
                 "source": "web"} for r in ddgs.text(requete, region="fr-fr", max_results=8)]


def _news(requete):
    from tools.actualites import _google_actualites, _il_y_a
    return [{"titre": a["titre"], "lien": a["lien"], "extrait": f"{a['source']}, {_il_y_a(a['quand'])}",
             "source": "actu", "quand": a["quand"]}
            for a in _google_actualites(requete, 24 * 7)[:8]]


@outil(
    nom="chercher_web",
    description="Cherche une information actuelle sur le web ET dans les actualites. A "
                "utiliser pour l'actualite, les faits recents, un evenement local ou tout ce "
                "que tu ignores. Mets dans la requete les mots importants, avec le lieu "
                "(ex. 'blocus lycees Lyon').",
    parametres={
        "type": "object",
        "properties": {"requete": {"type": "string", "description": "La recherche"}},
        "required": ["requete"],
    },
    lent=True,
    phrase_attente="Je cherche ca tout de suite.",
)
def chercher_web(requete: str) -> str:
    """Cherche sur le web et dans les actualites ; ne garde que les resultats pertinents."""
    requete = " ".join(str(requete or "").split())
    if not requete:
        return "Que dois-je chercher ?"
    with ThreadPoolExecutor(max_workers=2) as pool:
        futurs = {nom: pool.submit(f, requete) for nom, f in (("web", _ddg), ("actu", _news))}
        bruts = []
        for nom, futur in futurs.items():
            try:
                bruts += futur.result(timeout=15)
            except Exception:
                pass
    if not bruts:
        return "La recherche ne repond pas pour le moment."
    utiles, obligatoires = _mots_cles(requete)
    minimum = 1 if len(utiles) <= 2 else 2
    notes = sorted(((_score(r, utiles, obligatoires), i, r) for i, r in enumerate(bruts)),
                   key=lambda x: (-x[0], x[1]))
    gardes = [r for s, _, r in notes if s >= minimum][:5]
    if not gardes:
        precision = f" a propos de {', '.join(obligatoires)}" if obligatoires else ""
        return (f"Je n'ai rien trouve de fiable sur « {requete} »{precision}. Dis-le "
                "simplement a l'utilisateur, sans inventer ; propose de reformuler.")
    try:
        from core import ecran
        ecran.montrer("web", titre=requete, resultats=[
            {"titre": r["titre"], "lien": r["lien"], "extrait": r["extrait"][:200]} for r in gardes])
    except Exception:
        pass
    lignes = [f"- {r['titre']} : {r['extrait'][:250]}" + (" (actualite)" if r["source"] == "actu" else "")
              for r in gardes]
    return ("Resultats pertinents (tries) pour « " + requete + " ». Resume uniquement ce qui "
            "repond a la demande, sans inventer :\n" + "\n".join(lignes))
