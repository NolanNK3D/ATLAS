"""Google Agenda : lecture de TOUS tes agendas + creation/suppression d'evenements.

Trois acces possibles, du plus simple au plus lourd :
- agenda.script_url + agenda.script_cle : petit script Google gratuit dans le compte
  de l'utilisateur (scripts/agenda_google_atlas.gs) -> lecture ET ecriture ;
- agenda.ical : adresse secrete iCal -> lecture seule ;
- API officielle google-api-python-client, OAuth2 (docs/agenda.md).

- get_events(periode) : lit tous les agendas inclus (config agenda.calendriers ;
  vide = tous), y compris les agendas abonnes iCal (ex. deadlines Loopstr).
- create_event : cree dans l'agenda principal seulement, avec confirmation vocale.
- delete_event : supprime avec confirmation ; refuse proprement sur un agenda
  abonne (lecture seule).

Identifiants stockes localement (google_credentials.json + google_token.json),
tous deux gitignores. Aucun secret versionne.

Premier lancement (lister tes agendas pour choisir dans config.yaml) :
    uv run python -m tools.agenda
"""
import datetime as dt
import json
import logging
import urllib.error
import urllib.request
from pathlib import Path

from core.config import reglage
from core.registre import outil
from core.util import sans_accents

LOG = logging.getLogger("jarvis")

SCOPES = ["https://www.googleapis.com/auth/calendar"]
_RACINE = Path(__file__).resolve().parent.parent
_SERVICE = None

_JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


# ------------------------------------------------------------------ connexion

def _chemin(cle, defaut):
    p = reglage(cle, defaut) or defaut
    p = Path(p)
    return p if p.is_absolute() else (_RACINE / p)


def _service():
    global _SERVICE
    if _SERVICE is not None:
        return _SERVICE
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:
        pass
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    fichier_ident = _chemin("agenda.credentials", "google_credentials.json")
    fichier_token = _chemin("agenda.token", "google_token.json")

    creds = None
    if fichier_token.exists():
        creds = Credentials.from_authorized_user_file(str(fichier_token), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not fichier_ident.exists():
                raise FileNotFoundError(
                    f"identifiants Google absents ({fichier_ident.name}). Voir docs/agenda.md.")
            flow = InstalledAppFlow.from_client_secrets_file(str(fichier_ident), SCOPES)
            creds = flow.run_local_server(port=0)
        fichier_token.write_text(creds.to_json(), encoding="utf-8")
    _SERVICE = build("calendar", "v3", credentials=creds, cache_discovery=False)
    return _SERVICE


def _calendriers(service):
    """Agendas a inclure : {id: {nom, role}}. config agenda.calendriers = ids OU noms
    (vide -> tous)."""
    items = service.calendarList().list().execute().get("items", [])
    tous = {c["id"]: {"nom": c.get("summary", ""), "role": c.get("accessRole", "")}
            for c in items}
    conf = reglage("agenda.calendriers", None)
    if not conf:
        return tous
    choisis = {cid: info for cid, info in tous.items()
               if cid in conf or info["nom"] in conf}
    return choisis or tous


# -------------------------------------------------------------------- periode

def _local(d):
    return d.astimezone()


def _periode(texte):
    """Renvoie (debut, fin, libelle) en datetimes locaux tz-aware."""
    t = sans_accents((texte or "").lower())
    maintenant = dt.datetime.now().astimezone()
    minuit = maintenant.replace(hour=0, minute=0, second=0, microsecond=0)
    jour = dt.timedelta(days=1)

    def bornes(debut, nb_jours, libelle):
        return debut, debut + dt.timedelta(days=nb_jours), libelle

    t = t.replace("apres demain", "apres-demain")
    mois = ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
            "septembre", "octobre", "novembre", "decembre")
    import re
    m = re.search(r"\b(\d{1,2})(?:er)?\s+(" + "|".join(mois) + r")\b", t) or \
        re.search(r"\ble\s+(\d{1,2})(?:er)?\b", t)
    if m:
        try:
            num_mois = mois.index(m.group(2)) + 1 if m.lastindex and m.lastindex >= 2 \
                else minuit.month
            d = minuit.replace(month=num_mois, day=int(m.group(1)))
            if d < minuit - 30 * jour:
                d = d.replace(year=d.year + 1)
            return bornes(d, 1, f"le {_jour_fr(d)}")
        except ValueError:
            pass
    if "apres-demain" in t:
        return bornes(minuit + 2 * jour, 1, "apres-demain")
    if "demain" in t:
        return bornes(minuit + jour, 1, "demain")
    if "week-end" in t or "weekend" in t:
        # prochain samedi 00h -> lundi 00h
        delta = (5 - minuit.weekday()) % 7
        sam = minuit + dt.timedelta(days=delta)
        return sam, sam + 2 * jour, "ce week-end"
    if "prochaine" in t and "semaine" in t:
        lundi = minuit + dt.timedelta(days=(7 - minuit.weekday()))
        return lundi, lundi + 7 * jour, "la semaine prochaine"
    if "semaine" in t:
        lundi = minuit - dt.timedelta(days=minuit.weekday())
        return lundi, lundi + 7 * jour, "cette semaine"
    for i, nom in enumerate(_JOURS):
        if nom in t and "semaine" not in t:
            d = minuit + dt.timedelta(days=(i - minuit.weekday()) % 7)
            return bornes(d, 1, nom)
    if "mois" in t:
        debut = minuit.replace(day=1)
        mois_suivant = (debut.replace(day=28) + 4 * jour).replace(day=1)
        return debut, mois_suivant, "ce mois-ci"
    return bornes(minuit, 1, "aujourd'hui")


# -------------------------------------------------------------- mise en forme

def _debut_ev(e):
    s = e.get("start", {})
    if "dateTime" in s:
        return dt.datetime.fromisoformat(s["dateTime"]), False
    if "date" in s:
        return dt.datetime.fromisoformat(s["date"]).replace(tzinfo=dt.timezone.utc).astimezone(), True
    return None, False


def _heure_fr(d):
    return f"{d.hour}h" if d.minute == 0 else f"{d.hour}h{d.minute:02d}"


def _jour_fr(d):
    auj = dt.datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    j = d.replace(hour=0, minute=0, second=0, microsecond=0)
    if j == auj:
        return "aujourd'hui"
    if j == auj + dt.timedelta(days=1):
        return "demain"
    return f"{_JOURS[d.weekday()]} {d.day}"


def _est_loopstr(nom):
    return "loopstr" in sans_accents(nom)


def _formuler(evenements, libelle):
    """Groupe par jour, phrase naturelle en francais."""
    par_jour = {}
    for d, tout_jour, titre, cal in evenements:
        cle = d.replace(hour=0, minute=0, second=0, microsecond=0)
        par_jour.setdefault(cle, []).append((d, tout_jour, titre, cal))

    phrases = []
    multi = len(par_jour) > 1
    for cle in sorted(par_jour):
        items = []
        for d, tout_jour, titre, cal in par_jour[cle]:
            quand = "toute la journee" if tout_jour else f"a {_heure_fr(d)}"
            marque = " (deadline)" if _est_loopstr(cal) else ""
            items.append(f"{quand} {titre}{marque}")
        prefixe = f"{_jour_fr(cle)} : " if multi else ""
        phrases.append(prefixe + " ; ".join(items) + ".")
    tete = "" if multi else f"{libelle.capitalize()}, tu as : "
    return (tete + " ".join(phrases)).strip()


# ---------------------------------------------------------------------- outils

# ------------------------------------------- script Google (lecture + ecriture)

def _script_configure():
    url = str(reglage("agenda.script_url", "") or "")
    return url.startswith("https://script.google.com/") and bool(reglage("agenda.script_cle", ""))


def _script(action, **params):
    """Appelle le script Google de l'utilisateur. Leve une erreur si refus."""
    corps = json.dumps({"cle": str(reglage("agenda.script_cle", "")), "action": action,
                        **params}).encode("utf-8")
    req = urllib.request.Request(str(reglage("agenda.script_url")), corps,
                                 {"Content-Type": "application/json"}, method="POST")
    # Google repond par une redirection : urllib la suit (en GET), c'est prevu ainsi.
    # Le script « dort » parfois (jusqu'a ~30 s) et la reponse se perd alors (404 sur la
    # redirection) ALORS QUE l'action a eu lieu. On ne relance donc que la LECTURE ;
    # une ecriture n'est jamais rejouee ici (create_event verifie lui-meme).
    essais = 3 if action == "lister" else 1
    for essai in range(1, essais + 1):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                rep = json.loads(r.read().decode("utf-8"))
            break
        except (TimeoutError, OSError) as e:
            if essai == essais:
                raise
            LOG.warning("agenda : script lent ou reponse perdue (%s), nouvel essai", e)
    if not rep.get("ok"):
        raise RuntimeError(rep.get("erreur") or "refus du script")
    return rep


def _evenements_script(debut, fin):
    """Evenements de tous les agendas via le script : liste de dicts."""
    sortie = []
    for e in _script("lister", debut=debut.isoformat(), fin=fin.isoformat())["evenements"]:
        d = dt.datetime.fromisoformat(e["debut"].replace("Z", "+00:00")).astimezone()
        sortie.append({"titre": e.get("titre") or "(sans titre)", "debut": d,
                       "tout_jour": bool(e.get("tout_jour")), "agenda": e.get("agenda", ""),
                       "id": e.get("id"), "modifiable": bool(e.get("modifiable")),
                       "recurrent": bool(e.get("recurrent"))})
    return sortie


def _deja_la(titre, debut):
    """Un evenement de meme titre commence-t-il a cette heure ? (evite les doublons)"""
    cible = sans_accents(str(titre).lower()).strip()
    try:
        evenements = _evenements_script(debut - dt.timedelta(minutes=1),
                                        debut + dt.timedelta(minutes=1))
    except Exception:
        return None                    # inconnu
    return any(sans_accents(e["titre"].lower()).strip() == cible
               and abs((e["debut"] - debut).total_seconds()) < 60 for e in evenements)


def _creer_une_fois(titre, debut, fin):
    """Cree l'evenement s'il n'existe pas deja. Si Google perd la reponse (lenteur),
    on verifie s'il a ete cree au lieu de le recreer. Vrai si l'evenement existe."""
    if _deja_la(titre, debut):
        LOG.info("create_event : %r a %s existe deja, pas de doublon", titre, debut)
        return True
    try:
        _script("creer", titre=titre, debut=debut.isoformat(), fin=fin.isoformat())
        return True
    except Exception:
        LOG.exception("create_event: script")
        return bool(_deja_la(titre, debut))


def _msg_ecriture():
    return ("Je ne peux pas encore ecrire dans ton agenda. Il faut installer une fois le "
            "petit script Google gratuit : les etapes sont dans scripts/agenda_google_atlas.gs.")


def _msg_config(e):
    return ("Je n'accede pas encore a ton agenda. Le plus simple : dans Google Agenda > "
            "Parametres de l'agenda > « Adresse secrete au format iCal », copie l'adresse "
            "et ajoute-la dans config.yaml (agenda: ical: [adresse]).")


def _sources_ical():
    """Adresses iCal (agenda.ical) : liste d'URL ou {nom: URL}."""
    brut = reglage("agenda.ical", []) or []
    if isinstance(brut, dict):
        paires = list(brut.items())
    else:
        paires = [(f"agenda {i}", u) for i, u in enumerate(brut, 1)]
    return [(str(n), str(u).replace("webcal://", "https://", 1)) for n, u in paires
            if str(u).lower().startswith(("http://", "https://", "webcal://"))]


def _evenements_ical(debut, fin):
    """Evenements des adresses iCal secretes (lecture seule, sans OAuth)."""
    import urllib.request

    import icalendar
    import recurring_ical_events
    evenements = []
    for nom, url in _sources_ical():
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ATLAS"})
            with urllib.request.urlopen(req, timeout=20) as r:
                cal = icalendar.Calendar.from_ical(r.read())
        except Exception:
            LOG.exception("agenda iCal %s", nom)
            continue
        nom_cal = str(cal.get("X-WR-CALNAME", nom))
        for e in recurring_ical_events.of(cal).between(debut, fin):
            valeur = e.get("DTSTART").dt
            tout_jour = not isinstance(valeur, dt.datetime)
            if tout_jour:
                d = dt.datetime.combine(valeur, dt.time()).astimezone()
            else:
                d = (valeur if valeur.tzinfo else valeur.replace(tzinfo=dt.timezone.utc)).astimezone()
            evenements.append((d, tout_jour, str(e.get("SUMMARY", "(sans titre)")), nom_cal))
    return evenements


@outil(
    nom="get_events",
    description="Lit l'agenda Google (TOUS les agendas inclus, y compris abonnes iCal) "
                "et repond naturellement. Pour 'j'ai quoi demain', 'mon planning de la "
                "semaine', 'qu'est-ce que j'ai aujourd'hui', 'ce week-end'.",
    parametres={
        "type": "object",
        "properties": {
            "periode": {"type": "string",
                        "description": "aujourd'hui, demain, cette semaine, la semaine "
                                       "prochaine, ce week-end, ce mois..."}
        },
    },
    lent=True,
    phrase_attente="Je regarde ton agenda.",
)
def get_events(periode: str = "aujourd'hui") -> str:
    debut, fin, libelle = _periode(periode)
    evenements = []
    erreur_google = None
    service = None
    if _script_configure():
        try:
            evenements += [(e["debut"], e["tout_jour"], e["titre"], e["agenda"])
                           for e in _evenements_script(debut, fin)]
        except Exception as e:
            LOG.exception("get_events: script")
            if not _sources_ical():
                return f"Ton agenda Google ne repond pas ({str(e)[:80]})."
    elif _chemin("agenda.credentials", "google_credentials.json").exists() or \
            _chemin("agenda.token", "google_token.json").exists() or not _sources_ical():
        try:
            service = _service()
        except Exception as e:
            LOG.exception("get_events: service")
            erreur_google = e
    if _sources_ical():
        evenements += _evenements_ical(debut, fin)
    elif service is None and not _script_configure():
        return _msg_config(erreur_google)
    for cid, info in (_calendriers(service).items() if service else []):
        try:
            res = service.events().list(
                calendarId=cid, timeMin=debut.isoformat(), timeMax=fin.isoformat(),
                singleEvents=True, orderBy="startTime", maxResults=50).execute()
        except Exception:
            continue
        for e in res.get("items", []):
            d, tout_jour = _debut_ev(e)
            if d is None:
                continue
            titre = e.get("summary", "(sans titre)")
            evenements.append((d, tout_jour, titre, info["nom"]))
    if not evenements:
        return f"Rien de prevu {libelle}."
    evenements.sort(key=lambda x: x[0])
    return _formuler(evenements, libelle)


# ---- creation

def _combiner(date_txt, heure_txt):
    """(date, heure) souples -> datetime local. date en ISO de preference."""
    maintenant = dt.datetime.now().astimezone()
    d = None
    date_txt = (date_txt or "").strip()
    try:
        d = dt.date.fromisoformat(date_txt[:10])
    except ValueError:
        t = sans_accents(date_txt.lower())
        base = maintenant.date()
        if "apres-demain" in t:
            d = base + dt.timedelta(days=2)
        elif "demain" in t:
            d = base + dt.timedelta(days=1)
        elif "aujourd" in t:
            d = base
        else:
            for i, nom in enumerate(_JOURS):
                if nom in t:
                    delta = (i - maintenant.weekday()) % 7 or 7
                    d = base + dt.timedelta(days=delta)
                    break
    if d is None:
        d = maintenant.date()
    # heure
    h, m = 9, 0
    ht = sans_accents((heure_txt or "").lower().replace("h", ":"))
    ht = ht.strip(": ")
    if ht:
        parts = ht.split(":")
        try:
            h = int(parts[0])
            m = int(parts[1]) if len(parts) > 1 and parts[1] else 0
        except ValueError:
            pass
    return dt.datetime(d.year, d.month, d.day, h, m).astimezone()


def _creneaux(date, heure, heure_fin="", duree_minutes=60, autres_dates=None):
    """[(debut, fin)] pour la date principale et les autres dates (meme horaire)."""
    dates = [date] + [d for d in (autres_dates or []) if str(d).strip()]
    sortie = []
    for d in dates:
        debut = _combiner(str(d), heure)
        fin = None
        if heure_fin:
            fin = _combiner(str(d), heure_fin)
            if fin <= debut:
                fin = None
        sortie.append((debut, fin or debut + dt.timedelta(minutes=int(duree_minutes or 60))))
    return sortie


def _quand(creneaux):
    debut, fin = creneaux[0]
    jours = " et ".join(_jour_fr(d) for d, _ in creneaux)
    return f"{jours}, de {_heure_fr(debut)} a {_heure_fr(fin)}"


def _annonce_creation(args):
    creneaux = _creneaux(args.get("date", ""), args.get("heure", ""), args.get("heure_fin", ""),
                         args.get("duree_minutes", 60), args.get("autres_dates"))
    return f"Je vais ajouter « {args.get('titre', '')} » {_quand(creneaux)}."


@outil(
    nom="create_event",
    description="Ajoute un evenement dans l'agenda Google. Pour 'ajoute rdv coiffeur "
                "jeudi 15h', 'mets-moi du travail le 3 et le 4 de 18h a 21h'. Date en "
                "AAAA-MM-JJ (convertis les dates relatives avec la date du jour), heures en "
                "HH:MM. Plusieurs jours avec le meme horaire : un seul appel, avec "
                "autres_dates. N'invente JAMAIS l'heure : si l'utilisateur ne l'a pas "
                "dite, demande-la avant d'appeler cet outil.",
    parametres={
        "type": "object",
        "properties": {
            "titre": {"type": "string", "description": "Sujet court (ex. Reunion projet)."},
            "date": {"type": "string", "description": "AAAA-MM-JJ (ou 'demain', 'jeudi')."},
            "heure": {"type": "string", "description": "Heure de debut HH:MM (ou '15h')."},
            "heure_fin": {"type": "string", "description": "Heure de fin HH:MM (facultatif)."},
            "duree_minutes": {"type": "integer",
                              "description": "Duree si pas d'heure de fin (defaut 60)."},
            "autres_dates": {"type": "array", "items": {"type": "string"},
                             "description": "Autres jours AAAA-MM-JJ, meme horaire (facultatif)."},
        },
        "required": ["titre", "date", "heure"],
    },
    confirmation=True,
    annonce=_annonce_creation,
)
def create_event(titre: str, date: str, heure: str, duree_minutes: int = 60,
                 heure_fin: str = "", autres_dates: list = None) -> str:
    creneaux = _creneaux(date, heure, heure_fin, duree_minutes, autres_dates)
    if _script_configure():
        rates = []
        for debut, fin in creneaux:
            if not _creer_une_fois(titre, debut, fin):
                rates.append(debut)
        if rates:
            jours = " et ".join(_jour_fr(d) for d in rates)
            if len(rates) == len(creneaux):
                return f"Je n'ai pas pu creer l'evenement : Google Agenda ne repond pas ({jours})."
            return (f"C'est ajoute sauf pour {jours} : Google Agenda n'a pas repondu, "
                    "redemande-le-moi dans un instant.")
        return f"C'est ajoute dans ton agenda : {titre}, {_quand(creneaux)}."
    try:
        service = _service()
    except Exception:
        return _msg_ecriture()
    cal = reglage("agenda.calendrier_principal", "primary")
    try:
        for debut, fin in creneaux:
            service.events().insert(calendarId=cal, body={
                "summary": titre,
                "start": {"dateTime": debut.isoformat()},
                "end": {"dateTime": fin.isoformat()},
            }).execute()
    except Exception as e:
        LOG.exception("create_event")
        return f"Je n'ai pas pu creer l'evenement ({e})."
    return f"C'est ajoute : {titre}, {_quand(creneaux)}."


# ---- suppression

def _trouver(service, recherche, periode):
    """Renvoie la liste des (cid, event, role, nom) correspondants dans la periode."""
    debut, fin, _ = _periode(periode)
    cible = sans_accents((recherche or "").lower())
    trouves = []
    for cid, info in _calendriers(service).items():
        try:
            res = service.events().list(
                calendarId=cid, timeMin=debut.isoformat(), timeMax=fin.isoformat(),
                singleEvents=True, orderBy="startTime", maxResults=50).execute()
        except Exception:
            continue
        for e in res.get("items", []):
            if cible in sans_accents(e.get("summary", "")):
                trouves.append((cid, e, info["role"], info["nom"]))
    return trouves


def _candidats(recherche, periode):
    """Evenements correspondants : dicts {titre, debut, modifiable, recurrent, agenda,
    supprimer} quel que soit l'acces (script Google ou API officielle)."""
    if _script_configure():
        debut, fin, _ = _periode(periode)
        cible = sans_accents((recherche or "").lower())
        sortie = []
        for e in _evenements_script(debut, fin):
            if cible and cible in sans_accents(e["titre"].lower()):
                e["supprimer"] = (lambda e=e: _script("supprimer", id=e["id"],
                                                      debut=e["debut"].isoformat()))
                sortie.append(e)
        return sortie
    service = _service()
    sortie = []
    for cid, e, role, nom in _trouver(service, recherche, periode):
        d, _tj = _debut_ev(e)
        sortie.append({"titre": e.get("summary", ""), "debut": d, "agenda": nom,
                       "modifiable": role in ("owner", "writer"),
                       "recurrent": bool(e.get("recurringEventId")),
                       "supprimer": (lambda cid=cid, e=e: service.events().delete(
                           calendarId=cid, eventId=e["id"]).execute())})
    return sortie


def _annonce_suppression(args):
    try:
        trouves = _candidats(args.get("recherche", ""), args.get("periode", "cette semaine"))
    except Exception:
        trouves = []
    if not trouves:
        return "Je ne trouve aucun evenement correspondant a supprimer."
    if len(trouves) > 1:
        titres = ", ".join(e["titre"] for e in trouves[:4])
        return f"Plusieurs evenements correspondent ({titres}). Precise lequel."
    e = trouves[0]
    jour = _jour_fr(e["debut"]) if e["debut"] else ""
    quand = (f" {'' if jour in ('demain', 'aujourd' + chr(39) + 'hui') else 'le '}{jour} "
             f"a {_heure_fr(e['debut'])}") if jour else ""
    return f"Je vais supprimer : {e['titre']}{quand}."


@outil(
    nom="delete_event",
    description="Supprime un evenement de l'agenda. Pour 'annule mon rdv coiffeur', "
                "'supprime la reunion de jeudi'. Cherche par mot-cle sur la periode.",
    parametres={
        "type": "object",
        "properties": {
            "recherche": {"type": "string", "description": "Mot-cle du titre a supprimer."},
            "periode": {"type": "string", "description": "Ou chercher (defaut : cette semaine)."},
        },
        "required": ["recherche"],
    },
    confirmation=True,
    annonce=_annonce_suppression,
)
def delete_event(recherche: str, periode: str = "cette semaine") -> str:
    try:
        trouves = _candidats(recherche, periode)
    except Exception as e:
        LOG.exception("delete_event")
        return _msg_ecriture() if not _script_configure() else \
            f"Ton agenda ne repond pas ({str(e)[:80]})."
    if not trouves:
        return "Je n'ai trouve aucun evenement correspondant."
    if len(trouves) > 1:
        return ("Plusieurs evenements correspondent, je prefere ne rien supprimer. "
                "Precise le titre ou la date.")
    e = trouves[0]
    if not e["modifiable"]:
        return (f"'{e['titre']}' est dans l'agenda abonne \"{e['agenda']}\" (lecture "
                "seule) : je ne peux pas l'y supprimer, c'est a gerer a la source.")
    if e["recurrent"]:
        return (f"'{e['titre']}' est un evenement qui se repete : je ne le supprime pas "
                "moi-meme (ca effacerait toute la serie). Fais-le dans Google Agenda.")
    try:
        e["supprimer"]()
    except Exception as ex:
        LOG.exception("delete_event")
        return f"Je n'ai pas pu supprimer ({str(ex)[:100]})."
    return f"C'est supprime : {e['titre']}."


# -------------------------------------- premier lancement : lister les agendas

if __name__ == "__main__":
    try:
        svc = _service()
        items = svc.calendarList().list().execute().get("items", [])
    except Exception as ex:
        print("Erreur :", ex)
        raise SystemExit(1)
    print(f"\n{len(items)} agenda(s) trouve(s) :\n")
    for c in items:
        print(f"  - {c.get('summary','')}   [{c.get('accessRole','')}]")
        print(f"      id: {c['id']}")
    print("\nDans config.yaml, sous agenda.calendriers, mets les noms (ou ids) a "
          "inclure, ex :\n")
    print("agenda:")
    print("  calendriers:")
    for c in items:
        print(f"    - \"{c.get('summary','')}\"")
    print("\n(Laisse la liste vide pour tout inclure.)")
