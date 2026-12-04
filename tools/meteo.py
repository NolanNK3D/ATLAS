"""Meteo et localisation (Open-Meteo, gratuit, sans cle ; position via IP).

il_fait_nuit() sert aussi a l'allumage automatique au demarrage (voir lumieres).
"""
import json
import urllib.parse
import urllib.request
from datetime import datetime

from core.config import reglage
from core.registre import outil

# Position devinee via l'IP publique, mise en cache pour la session.
_LIEU = {}

# Codes meteo WMO (renvoyes par Open-Meteo) -> description en francais.
_CODES_METEO = {
    0: "ciel degage", 1: "plutot degage", 2: "partiellement nuageux",
    3: "couvert", 45: "brouillard", 48: "brouillard givrant",
    51: "bruine legere", 53: "bruine", 55: "bruine dense",
    61: "pluie faible", 63: "pluie", 65: "pluie forte",
    66: "pluie verglacante", 67: "pluie verglacante forte",
    71: "neige faible", 73: "neige", 75: "neige forte", 77: "grains de neige",
    80: "averses faibles", 81: "averses", 82: "fortes averses",
    85: "averses de neige", 86: "fortes averses de neige",
    95: "orage", 96: "orage avec grele", 99: "orage violent avec grele",
}


def _geocoder(nom_ville):
    """Geocode un nom de ville via Open-Meteo (gratuit, sans cle). None si echec."""
    try:
        q = urllib.parse.quote(nom_ville)
        url = f"https://geocoding-api.open-meteo.com/v1/search?name={q}&count=1&language=fr"
        with urllib.request.urlopen(url, timeout=5) as reponse:
            res = (json.loads(reponse.read().decode("utf-8")).get("results") or [])
        if res:
            r0 = res[0]
            return {"lat": r0["latitude"], "lon": r0["longitude"],
                    "ville": r0.get("name", nom_ville)}
    except Exception:
        pass
    return None


def _localiser(ville=""):
    """Position (lat, lon, ville) pour la météo. Priorité :
    0. ville demandee explicitement (parametre de l'outil) — jamais mise en cache,
       une demande ponctuelle ne doit pas changer la position par defaut ;
    1. meteo.ville, sinon assistant.domicile, en config (la geolocalisation par IP est imprecise) ;
    2. sinon auto via l'IP publique (ip-api) ;
    3. repli Paris.
    Mise en cache pour la session (sauf le cas 0)."""
    if ville:
        lieu = _geocoder(ville)
        if lieu:
            return lieu
        # Geocodage KO -> on ignore la demande et on repond pour la position par defaut.
    if _LIEU:
        return _LIEU
    # 1) Ville forcée en config (géocodage Open-Meteo, gratuit sans clé).
    ville_cfg = (reglage("meteo.ville", "") or reglage("assistant.domicile", "") or "").strip()
    if ville_cfg:
        lieu = _geocoder(ville_cfg)
        if lieu:
            _LIEU.update(lieu)
            return _LIEU
    # 2) Auto via IP publique.
    try:
        url = "http://ip-api.com/json/?fields=lat,lon,city"
        with urllib.request.urlopen(url, timeout=5) as reponse:
            d = json.loads(reponse.read().decode("utf-8"))
        _LIEU.update({"lat": d["lat"], "lon": d["lon"], "ville": d.get("city", "")})
    except Exception:
        _LIEU.update({"lat": 48.8566, "lon": 2.3522, "ville": "Paris"})   # 3) repli
    return _LIEU


def _open_meteo(params, ville=""):
    """Interroge Open-Meteo (gratuit, sans cle). Renvoie (JSON, lieu) ou leve."""
    lieu = _localiser(ville)
    url = (f"https://api.open-meteo.com/v1/forecast?"
           f"latitude={lieu['lat']}&longitude={lieu['lon']}&timezone=auto&{params}")
    with urllib.request.urlopen(url, timeout=6) as reponse:
        return json.loads(reponse.read().decode("utf-8")), lieu


_JOURS_SEMAINE = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def _decalages(jour):
    """'demain' -> [1], 'samedi' -> [n], 'ce week-end' -> [samedi, dimanche], '' -> []."""
    import datetime as dt

    from core.util import sans_accents
    t = " ".join(sans_accents(str(jour or "").lower()).replace("-", " ").replace("'", " ").split())
    if not t or t in ("aujourd hui", "maintenant", "actuel", "actuelle"):
        return []
    aujourd = dt.date.today().weekday()
    if "apres demain" in t:
        return [2]
    if "demain" in t:
        return [1]
    if "week end" in t or "weekend" in t:
        sam = (5 - aujourd) % 7
        return [sam, sam + 1] if sam < 6 else [0]
    if "semaine" in t:
        return list(range(7))
    for i, nom in enumerate(_JOURS_SEMAINE):
        if nom in t:
            return [(i - aujourd) % 7]
    return []


@outil(
    nom="meteo",
    mcp_expose=True,
    description="Meteo actuelle OU prevue (jusqu'a 7 jours) pour la position de "
                "l'utilisateur ou une ville : pluie, temperature, vent, ciel. Pour 'quel temps "
                "fait-il', 'il va pleuvoir demain ?', 'je prends un k-way / un parapluie ?', "
                "'bonne journee pour rouler ?', 'la meteo de samedi', 'ce week-end'. Mets le "
                "jour demande dans 'jour' (vide = maintenant).",
    parametres={
        "type": "object",
        "properties": {
            "ville": {"type": "string",
                       "description": "Ville visee (optionnel ; sinon position par defaut)"},
            "jour": {"type": "string",
                     "description": "Vide = maintenant ; sinon 'demain', 'apres-demain', "
                                    "'samedi', 'ce week-end', 'cette semaine'."},
        },
    },
    lent=True,
    phrase_attente="Je regarde la meteo.",
)
def meteo(ville: str = "", jour: str = "") -> str:
    """Meteo actuelle, ou previsions jour par jour (Open-Meteo, gratuit)."""
    decalages = _decalages(jour)
    try:
        if not decalages:
            d, lieu = _open_meteo("current=temperature_2m,weather_code,wind_speed_10m"
                                  "&daily=temperature_2m_max,temperature_2m_min,"
                                  "precipitation_probability_max&forecast_days=1", ville)
            actuel = d["current"]
            temp = round(actuel["temperature_2m"])
            ciel = _CODES_METEO.get(actuel["weather_code"], "temps variable")
            vent = round(actuel.get("wind_speed_10m", 0))
            nom_lieu = lieu.get("ville") or ville or "ta position"
            texte = f"A {nom_lieu}, il fait {temp} degres, {ciel}, vent {vent} km/h."
            jour_d = d.get("daily") or {}
            if jour_d.get("temperature_2m_max"):
                texte += (f" Aujourd'hui : de {round(jour_d['temperature_2m_min'][0])} a "
                          f"{round(jour_d['temperature_2m_max'][0])} degres, pluie "
                          f"{jour_d['precipitation_probability_max'][0] or 0} %.")
            return texte
        d, lieu = _open_meteo("daily=weather_code,temperature_2m_max,temperature_2m_min,"
                              "precipitation_probability_max,wind_speed_10m_max&forecast_days=7",
                              ville)
        quotidien = d["daily"]
        nom_lieu = lieu.get("ville") or ville or "ta position"
        import datetime as dt
        morceaux = []
        for k in decalages:
            if k >= len(quotidien["time"]):
                continue
            date = dt.date.fromisoformat(quotidien["time"][k])
            nom = "demain" if k == 1 else "apres-demain" if k == 2 else \
                f"{_JOURS_SEMAINE[date.weekday()]} {date.day}"
            ciel = _CODES_METEO.get(quotidien["weather_code"][k], "temps variable")
            morceaux.append(
                f"{nom} : {ciel}, de {round(quotidien['temperature_2m_min'][k])} a "
                f"{round(quotidien['temperature_2m_max'][k])} degres, pluie "
                f"{quotidien['precipitation_probability_max'][k] or 0} %, vent jusqu'a "
                f"{round(quotidien['wind_speed_10m_max'][k])} km/h")
        if not morceaux:
            return "Je n'ai pas de prevision aussi loin (7 jours maximum)."
        return f"Previsions a {nom_lieu} - " + " ; ".join(morceaux) + "."
    except Exception as e:
        return f"Meteo indisponible : {e}"


@outil(
    nom="soleil",
    description="Heures de lever et de coucher du soleil (et duree du jour) pour "
                "aujourd'hui ou un autre jour. Pour 'a quelle heure il fait nuit', 'jusqu'a "
                "quand je peux rouler', 'le soleil se couche a quelle heure samedi'.",
    parametres={
        "type": "object",
        "properties": {
            "ville": {"type": "string", "description": "Ville (vide = position par defaut)."},
            "jour": {"type": "string", "description": "Vide = aujourd'hui ; 'demain', 'samedi'..."},
        },
    },
    lent=True,
    phrase_attente="Je regarde.",
)
def soleil(ville: str = "", jour: str = "") -> str:
    import datetime as dt
    decalage = (_decalages(jour) or [0])[0]
    try:
        d, lieu = _open_meteo("daily=sunrise,sunset,daylight_duration&forecast_days=7", ville)
    except Exception as e:
        return f"Je n'ai pas l'heure du soleil ({e})."
    q = d["daily"]
    if decalage >= len(q["time"]):
        return "Je n'ai pas d'information aussi loin (7 jours maximum)."
    lever = dt.datetime.fromisoformat(q["sunrise"][decalage])
    coucher = dt.datetime.fromisoformat(q["sunset"][decalage])
    duree = int(q["daylight_duration"][decalage] // 60)
    nom_jour = "aujourd'hui" if decalage == 0 else "demain" if decalage == 1 else \
        f"{_JOURS_SEMAINE[lever.weekday()]} {lever.day}"
    nom_lieu = lieu.get("ville") or ville or "chez toi"
    return (f"A {nom_lieu}, {nom_jour} : lever du soleil a {lever:%H h %M}, coucher a "
            f"{coucher:%H h %M} ({duree // 60} h {duree % 60:02d} de jour).")


_POLLENS = {"grass_pollen": "graminees", "birch_pollen": "bouleau", "olive_pollen": "olivier",
            "ragweed_pollen": "ambroisie", "alder_pollen": "aulne", "mugwort_pollen": "armoise"}


def _niveau_air(indice):
    for seuil, nom in ((20, "bonne"), (40, "correcte"), (60, "moyenne"), (80, "mauvaise"),
                       (100, "tres mauvaise")):
        if indice <= seuil:
            return nom
    return "extremement mauvaise"


@outil(
    nom="qualite_air",
    description="Qualite de l'air (pollution, particules, ozone) et pollens UNIQUEMENT. "
                "Pour 'l'air est pollue ?', 'il y a du pollen ?', 'mes allergies'. Pas pour la "
                "pluie, le vent ou la temperature : c'est l'outil meteo.",
    parametres={
        "type": "object",
        "properties": {"ville": {"type": "string", "description": "Ville (vide = chez toi)."}},
    },
    lent=True,
    phrase_attente="Je regarde la qualite de l'air.",
)
def qualite_air(ville: str = "") -> str:
    lieu = _localiser(ville)
    url = ("https://air-quality-api.open-meteo.com/v1/air-quality?"
           f"latitude={lieu['lat']}&longitude={lieu['lon']}&timezone=auto&current="
           "european_aqi,pm2_5,pm10,ozone," + ",".join(_POLLENS))
    try:
        with urllib.request.urlopen(url, timeout=8) as r:
            actuel = json.loads(r.read().decode("utf-8"))["current"]
    except Exception as e:
        return f"La qualite de l'air n'est pas disponible ({e})."
    nom_lieu = lieu.get("ville") or ville or "chez toi"
    indice = actuel.get("european_aqi")
    texte = f"A {nom_lieu}, qualite de l'air {_niveau_air(indice)} (indice europeen {indice}"
    texte += f", particules fines {round(actuel.get('pm2_5') or 0)} µg/m³)."
    pollens = [(nom, actuel.get(cle)) for cle, nom in _POLLENS.items() if actuel.get(cle)]
    forts = [f"{nom} ({round(v)} grains/m³)" for nom, v in pollens if v >= 10]
    if forts:
        texte += " Pollens presents : " + ", ".join(forts) + "."
    elif pollens:
        texte += " Pollens faibles."
    else:
        texte += " Pas de pollen mesure."
    return texte


def il_fait_nuit():
    """Vrai s'il fait nuit dehors (avant le lever ou apres le coucher du soleil)."""
    try:
        d = _open_meteo("daily=sunrise,sunset&forecast_days=1")
        lever = datetime.fromisoformat(d["daily"]["sunrise"][0])
        coucher = datetime.fromisoformat(d["daily"]["sunset"][0])
        maintenant = datetime.now()
        return maintenant < lever or maintenant >= coucher
    except Exception:
        return False
