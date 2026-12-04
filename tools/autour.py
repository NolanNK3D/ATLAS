"""Commerces et lieux autour de chez soi (OpenStreetMap, gratuit, sans cle).

Nominatim comprend les categories en anglais (« bicycle shop near Lyon ») : les
categories francaises sont traduites. Overpass sert de secours (serveur public
souvent sature). Distance calculee a vol d'oiseau depuis la ville demandee, ou
depuis assistant.domicile (a definir en config).
"""
import json
import math
import urllib.parse
import urllib.request

from core.config import reglage
from core.registre import outil
from core.util import sans_accents

UA = "ATLAS/1.0 (assistant vocal local)"

# categorie francaise -> (expression Nominatim, filtre Overpass)
_CATEGORIES = {
    "magasin de velo": ("bicycle shop", '"shop"="bicycle"'),
    "velo": ("bicycle shop", '"shop"="bicycle"'),
    "boulangerie": ("bakery", '"shop"="bakery"'),
    "pharmacie": ("pharmacy", '"amenity"="pharmacy"'),
    "supermarche": ("supermarket", '"shop"="supermarket"'),
    "restaurant": ("restaurant", '"amenity"="restaurant"'),
    "pizzeria": ("pizza", '"cuisine"="pizza"'),
    "cafe": ("cafe", '"amenity"="cafe"'),
    "bar": ("bar", '"amenity"="bar"'),
    "station essence": ("fuel", '"amenity"="fuel"'),
    "essence": ("fuel", '"amenity"="fuel"'),
    "garage": ("car repair", '"shop"="car_repair"'),
    "medecin": ("doctors", '"amenity"="doctors"'),
    "hopital": ("hospital", '"amenity"="hospital"'),
    "banque": ("bank", '"amenity"="bank"'),
    "distributeur": ("atm", '"amenity"="atm"'),
    "poste": ("post office", '"amenity"="post_office"'),
    "magasin de sport": ("sports shop", '"shop"="sports"'),
    "bricolage": ("doityourself", '"shop"="doityourself"'),
    "cinema": ("cinema", '"amenity"="cinema"'),
    "parking": ("parking", '"amenity"="parking"'),
}


def _get(url, donnees=None, timeout=12):
    req = urllib.request.Request(url, data=donnees, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _categorie(texte):
    t = sans_accents(str(texte or "").lower())
    for cle in sorted(_CATEGORIES, key=len, reverse=True):
        if cle in t:
            return cle
    return None


def _distance_km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * \
        math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _centre(ville):
    r = _get("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
        {"q": ville, "format": "jsonv2", "limit": 1}))
    return (float(r[0]["lat"]), float(r[0]["lon"])) if r else None


def _nominatim(expression, ville):
    lieux = []
    for e in _get("https://nominatim.openstreetmap.org/search?" + urllib.parse.urlencode(
            {"q": f"{expression} near {ville}", "format": "jsonv2", "limit": 8,
             "extratags": 1, "addressdetails": 1})):
        adresse = e.get("address") or {}
        rue = " ".join(x for x in (adresse.get("house_number"), adresse.get("road")) if x)
        lieux.append({"nom": e.get("name") or e.get("display_name", "").split(",")[0],
                      "pos": (float(e["lat"]), float(e["lon"])), "adresse": rue,
                      "horaires": (e.get("extratags") or {}).get("opening_hours", "")})
    return lieux


def _overpass(filtre, centre, rayon_m=5000):
    requete = f"[out:json][timeout:15];nwr[{filtre}](around:{rayon_m},{centre[0]},{centre[1]});out center 10;"
    d = _get("https://overpass-api.de/api/interpreter",
             urllib.parse.urlencode({"data": requete}).encode(), timeout=20)
    lieux = []
    for e in d.get("elements", []):
        tags = e.get("tags") or {}
        if not tags.get("name"):
            continue
        lat = e.get("lat") or (e.get("center") or {}).get("lat")
        lon = e.get("lon") or (e.get("center") or {}).get("lon")
        rue = " ".join(x for x in (tags.get("addr:housenumber"), tags.get("addr:street")) if x)
        lieux.append({"nom": tags["name"], "pos": (lat, lon), "adresse": rue,
                      "horaires": tags.get("opening_hours", "")})
    return lieux


@outil(
    nom="autour_de_moi",
    description="Trouve des commerces ou lieux proches (magasin de velo, boulangerie, "
                "pharmacie, supermarche, restaurant, cafe, station essence, garage, "
                "medecin, banque, distributeur, poste, magasin de sport, cinema, parking), "
                "avec la distance. Pour 'ou est le magasin de velo le plus proche', 'une "
                "pharmacie pres de chez moi', 'une boulangerie a Lyon'.",
    parametres={
        "type": "object",
        "properties": {
            "quoi": {"type": "string", "description": "Type de lieu (ex. magasin de velo)."},
            "ville": {"type": "string", "description": "Ville (vide = chez l'utilisateur)."},
        },
        "required": ["quoi"],
    },
    lent=True,
    phrase_attente="Je regarde autour de toi.",
)
def autour_de_moi(quoi: str, ville: str = "") -> str:
    cle = _categorie(quoi)
    if cle is None:
        connues = ", ".join(sorted({c for c in _CATEGORIES if " " in c or len(c) > 5})[:10])
        return f"Je ne sais pas encore chercher « {quoi} ». Je connais par exemple : {connues}."
    ville = (ville or "").strip() or str(reglage("assistant.domicile", ""))
    if not ville:
        return "Dis-moi la ville, ou renseigne assistant.domicile dans config.yaml."
    expression, filtre = _CATEGORIES[cle]
    try:
        centre = _centre(ville)
        if not centre:
            return f"Je ne trouve pas la ville « {ville} »."
        lieux = _nominatim(expression, ville)
        if not lieux:
            lieux = _overpass(filtre, centre)
    except Exception as e:
        return f"La carte ne repond pas ({str(e)[:80]})."
    if not lieux:
        return f"Je ne trouve pas de {cle} pres de {ville}."
    for l in lieux:
        l["km"] = _distance_km(centre, l["pos"])
    lieux = sorted(lieux, key=lambda l: l["km"])[:5]
    try:
        from core import ecran
        ecran.montrer("web", titre=f"{cle.capitalize()} pres de {ville}", resultats=[
            {"titre": l["nom"], "extrait": f"{l['km']:.1f} km · {l['adresse'] or ''} {l['horaires']}".strip(),
             "lien": f"https://www.openstreetmap.org/?mlat={l['pos'][0]}&mlon={l['pos'][1]}#map=18/"
                     f"{l['pos'][0]}/{l['pos'][1]}"} for l in lieux])
    except Exception:
        pass
    lignes = [f"- {l['nom']} a {l['km']:.1f} km" + (f", {l['adresse']}" if l["adresse"] else "")
              + (f" (horaires : {l['horaires']})" if l["horaires"] else "") for l in lieux]
    return f"{cle.capitalize()} pres de {ville}, du plus proche au plus loin :\n" + "\n".join(lignes)
