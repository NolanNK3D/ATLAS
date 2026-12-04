"""Cartes et itineraires (OpenStreetMap : Nominatim + OSRM, gratuit, sans cle).

Google Maps exige une cle API Google Cloud (facturation requise au-dela du
quota gratuit) : on utilise a la place la pile OpenStreetMap, entierement
gratuite et sans inscription. Un lien Google Maps est tout de meme propose
pour l'affichage visuel (ouvert via l'outil navigateur existant).
"""
import json
import urllib.parse
import urllib.request

from core.registre import outil

_MODES = {"voiture": "driving", "vélo": "cycling", "velo": "cycling", "pied": "foot",
          "marche": "foot", "a pied": "foot", "à pied": "foot"}


def _geocoder(adresse):
    """Geocode une adresse/ville via Nominatim (OpenStreetMap, gratuit, sans cle)."""
    q = urllib.parse.quote(adresse)
    url = f"https://nominatim.openstreetmap.org/search?q={q}&format=json&limit=1"
    req = urllib.request.Request(url, headers={"User-Agent": "jarvis-assistant-vocal"})
    with urllib.request.urlopen(req, timeout=6) as reponse:
        res = json.loads(reponse.read().decode("utf-8"))
    if not res:
        return None
    r0 = res[0]
    return {"lat": float(r0["lat"]), "lon": float(r0["lon"]),
            "nom": r0.get("display_name", adresse)}


@outil(
    nom="chercher_adresse",
    mcp_expose=True,
    description="Cherche une adresse ou un lieu et donne sa localisation.",
    parametres={
        "type": "object",
        "properties": {
            "adresse": {"type": "string", "description": "Adresse, lieu ou ville a chercher"},
        },
        "required": ["adresse"],
    },
    lent=True,
    phrase_attente="Je cherche cette adresse.",
)
def chercher_adresse(adresse: str) -> str:
    """Geocode une adresse et renvoie sa description."""
    try:
        lieu = _geocoder(adresse)
        if not lieu:
            return f"Adresse introuvable : {adresse}."
        return f"{lieu['nom']} (lat {lieu['lat']:.4f}, lon {lieu['lon']:.4f})."
    except Exception as e:
        return f"Recherche d'adresse impossible : {e}"


@outil(
    nom="itineraire",
    mcp_expose=True,
    description="Calcule la distance et la duree d'un trajet (voiture, velo ou a pied). "
                "Pour 'combien de temps pour aller a Montpellier', 'a velo jusqu'au Pont "
                "du Gard'. Sans depart : depuis chez l'utilisateur.",
    parametres={
        "type": "object",
        "properties": {
            "depart": {"type": "string",
                       "description": "Lieu de depart (vide = chez l'utilisateur)"},
            "arrivee": {"type": "string", "description": "Lieu d'arrivee"},
            "mode": {"type": "string",
                     "description": "voiture (defaut), velo ou pied"},
        },
        "required": ["arrivee"],
    },
    lent=True,
    phrase_attente="Je calcule l'itineraire.",
)
def itineraire(depart: str = "", arrivee: str = "", mode: str = "voiture") -> str:
    """Distance + duree entre deux lieux via OSRM (gratuit, sans cle)."""
    from core.config import reglage
    depart = (depart or "").strip()
    if not depart or depart.lower() in ("ici", "chez moi", "maison", "la maison"):
        depart = str(reglage("assistant.domicile", ""))
        if not depart:
            return "Dis-moi le depart, ou renseigne assistant.domicile dans config.yaml."
    try:
        a = _geocoder(depart)
        b = _geocoder(arrivee)
        if not a:
            return f"Lieu de depart introuvable : {depart}."
        if not b:
            return f"Lieu d'arrivee introuvable : {arrivee}."
        profil = _MODES.get(mode.strip().lower(), "driving")
        # Le serveur OSRM public ne connait QUE la voiture (un trajet « velo » donnait
        # 35 km en 37 min) : velo et pied passent par les serveurs OSM allemands.
        serveur = {"driving": "routed-car", "cycling": "routed-bike", "foot": "routed-foot"}[profil]
        url = (f"https://routing.openstreetmap.de/{serveur}/route/v1/driving/"
               f"{a['lon']},{a['lat']};{b['lon']},{b['lat']}?overview=false")
        req = urllib.request.Request(url, headers={"User-Agent": "jarvis-assistant-vocal"})
        with urllib.request.urlopen(req, timeout=12) as reponse:
            d = json.loads(reponse.read().decode("utf-8"))
        if d.get("code") != "Ok" or not d.get("routes"):
            return "Itineraire introuvable entre ces deux lieux."
        route = d["routes"][0]
        km = route["distance"] / 1000
        minutes = route["duration"] / 60
        heures = int(minutes // 60)
        reste = round(minutes % 60)
        duree = f"{heures} h {reste:02d}" if heures else f"{reste} min"
        return (f"De {depart} a {arrivee} ({mode}) : {km:.1f} km, environ {duree}.")
    except Exception as e:
        return f"Itineraire indisponible : {e}"


@outil(
    nom="voir_sur_la_carte",
    description="Ouvre Google Maps dans le navigateur pour un lieu ou un itineraire.",
    parametres={
        "type": "object",
        "properties": {
            "lieu": {"type": "string", "description": "Lieu a afficher (si un seul point)"},
            "depart": {"type": "string", "description": "Depart (pour un itineraire)"},
            "arrivee": {"type": "string", "description": "Arrivee (pour un itineraire)"},
        },
    },
)
def voir_sur_la_carte(lieu: str = "", depart: str = "", arrivee: str = "") -> str:
    """Construit une URL Google Maps et l'ouvre via l'outil navigateur."""
    from tools.navigateur import browser_open

    if depart and arrivee:
        url = ("https://www.google.com/maps/dir/?api=1&origin="
               f"{urllib.parse.quote(depart)}&destination={urllib.parse.quote(arrivee)}")
    elif lieu:
        url = f"https://www.google.com/maps/search/?api=1&query={urllib.parse.quote(lieu)}"
    else:
        return "Precise un lieu, ou un depart et une arrivee."
    return browser_open(url=url)
