"""Heure/date et minuteur."""
import threading
from datetime import datetime

from core import voix
from core.registre import outil


@outil(
    nom="heure_et_date",
    mcp_expose=True,
    description="Donne l'heure et la date actuelles",
)
def heure_et_date() -> str:
    """Donne l'heure et la date actuelles."""
    maintenant = datetime.now()
    jours = ["lundi", "mardi", "mercredi", "jeudi",
             "vendredi", "samedi", "dimanche"]
    mois = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet",
            "aout", "septembre", "octobre", "novembre", "decembre"]
    return (
        f"Il est {maintenant.hour} heures {maintenant.minute}, "
        f"le {jours[maintenant.weekday()]} {maintenant.day} "
        f"{mois[maintenant.month - 1]} {maintenant.year}."
    )


@outil(
    nom="lancer_minuteur",
    mcp_expose=True,
    description="Lance un minuteur qui previendra a voix haute",
    parametres={
        "type": "object",
        "properties": {
            "secondes": {"type": "integer", "description": "Duree en secondes"},
            "libelle": {"type": "string", "description": "Nom du minuteur"},
        },
        "required": ["secondes"],
    },
)
def lancer_minuteur(secondes: int, libelle: str = "") -> str:
    """Lance un minuteur qui previent a voix haute."""
    secondes = max(1, int(secondes))

    def sonner():
        texte = f"Le minuteur {libelle} est termine." if libelle \
            else "Le minuteur est termine."
        voix.parler(texte)

    threading.Timer(secondes, sonner).start()
    # Aussi une notification + un son, qui sonne meme si ATLAS est ferme entre-temps.
    try:
        from core import plateforme
        if not plateforme.WINDOWS:
            from tools.rappels import programmer
            programmer(secondes, "Minuteur ATLAS",
                       f"Le minuteur {libelle} est termine." if libelle else "Minuteur termine.")
    except Exception:
        pass

    if secondes >= 60:
        duree = f"{secondes // 60} minutes"
    else:
        duree = f"{secondes} secondes"
    return f"Minuteur de {duree} lance."


_FERIES = {}


def _jours_feries(annee):
    """{date: nom} des jours feries de metropole (API officielle calendrier.api.gouv.fr)."""
    import datetime as dt
    import json
    import urllib.request
    if annee not in _FERIES:
        req = urllib.request.Request(
            f"https://calendrier.api.gouv.fr/jours-feries/metropole/{annee}.json",
            headers={"User-Agent": "ATLAS-assistant/1.0"})
        with urllib.request.urlopen(req, timeout=10) as r:
            _FERIES[annee] = {dt.date.fromisoformat(d): nom for d, nom in json.loads(r.read()).items()}
    return _FERIES[annee]


@outil(
    nom="jours_feries",
    description="Prochains jours feries en France (et le jour de la semaine). Pour 'c'est "
                "quand le prochain jour ferie', 'le 11 novembre tombe quel jour', 'il y a des "
                "ponts ce mois-ci'.",
    parametres={
        "type": "object",
        "properties": {"nombre": {"type": "integer", "description": "Combien (defaut 3)."}},
    },
)
def jours_feries(nombre: int = 3) -> str:
    import datetime as dt
    aujourd = dt.date.today()
    try:
        feries = {**_jours_feries(aujourd.year), **_jours_feries(aujourd.year + 1)}
    except Exception as e:
        return f"Le calendrier officiel ne repond pas ({str(e)[:80]})."
    jours = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
    prochains = sorted(d for d in feries if d >= aujourd)[:max(1, min(int(nombre or 3), 12))]
    morceaux = []
    for d in prochains:
        ecart = (d - aujourd).days
        quand = "aujourd'hui" if ecart == 0 else "demain" if ecart == 1 else f"dans {ecart} jours"
        pont = " (pont possible)" if d.weekday() in (1, 3) else ""
        morceaux.append(f"{feries[d]} : {jours[d.weekday()]} {d.day}/{d.month} ({quand}){pont}")
    return "Prochains jours feries : " + " ; ".join(morceaux) + "."
