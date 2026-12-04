"""Ecran graphique d'ATLAS : cartes visuelles affichees dans le HUD.

Les outils appellent montrer(...) pour afficher un mail, une liste de mails, des
images, des resultats web ou un texte long. Le HUD les rend dans son panneau
« ecran ». Sans HUD (ou en cas d'erreur), l'appel ne fait rien : l'affichage
ne doit jamais casser un outil.

Le contenu vient souvent de l'exterieur (mails, web) : ici on ne garde que des
chaines bornees et des URL http(s) ; le HUD l'affiche en texte brut, jamais en HTML.
"""
import logging

LOG = logging.getLogger("jarvis.ecran")

TYPES = {"mail", "mails", "images", "web", "texte"}
_MAX_TEXTE = 8000
_MAX_ELEMENTS = 20


def _txt(valeur, maxi=500):
    return str(valeur or "").strip()[:maxi]


def _url(valeur):
    u = str(valeur or "").strip()
    return u[:2000] if u.lower().startswith(("https://", "http://")) else ""


def _nettoyer(type_, donnees):
    """Carte bornee, avec uniquement les champs connus du HUD."""
    carte = {"type": type_, "titre": _txt(donnees.get("titre"), 200)}
    if type_ == "texte":
        carte["contenu"] = _txt(donnees.get("contenu"), _MAX_TEXTE)
    elif type_ == "mail":
        for cle in ("de", "a", "objet", "date", "statut"):
            carte[cle] = _txt(donnees.get(cle), 300)
        carte["corps"] = _txt(donnees.get("corps"), _MAX_TEXTE)
    elif type_ == "mails":
        carte["elements"] = [
            {"numero": int(e.get("numero") or i + 1), "de": _txt(e.get("de"), 120),
             "objet": _txt(e.get("objet"), 200), "date": _txt(e.get("date"), 40),
             "extrait": _txt(e.get("extrait"), 300), "non_lu": bool(e.get("non_lu"))}
            for i, e in enumerate((donnees.get("elements") or [])[:_MAX_ELEMENTS])]
    elif type_ == "images":
        carte["images"] = [
            {"image": _url(e.get("image")), "miniature": _url(e.get("miniature")),
             "titre": _txt(e.get("titre"), 200), "lien": _url(e.get("lien"))}
            for e in (donnees.get("images") or [])[:_MAX_ELEMENTS]
            if _url(e.get("image")) or _url(e.get("miniature"))]
    elif type_ == "web":
        carte["resultats"] = [
            {"titre": _txt(e.get("titre"), 200), "lien": _url(e.get("lien")),
             "extrait": _txt(e.get("extrait"), 400)}
            for e in (donnees.get("resultats") or [])[:_MAX_ELEMENTS]]
    return carte


# Incremente a chaque affichage / modification / fermeture : permet de savoir si
# un tour de conversation a touche l'ecran (voir jarvis14._suivi_ecran).
version = 0
# Version au debut du tour en cours (posee par jarvis14) : une carte creee pendant
# ce tour ne doit pas etre ecrasee par un autre outil du meme tour.
version_debut_tour = 0


def debut_tour():
    global version_debut_tour
    version_debut_tour = version
    return version


def cree_ce_tour():
    """Vrai si la carte affichee a ete creee ou modifiee pendant le tour en cours."""
    return courante() is not None and version > version_debut_tour


def montrer(type_, **donnees):
    """Affiche une carte dans le HUD. Renvoie True si elle a ete envoyee."""
    global version
    if type_ not in TYPES:
        return False
    try:
        import hud
        hud.carte(_nettoyer(type_, donnees))
        version += 1
        return True
    except Exception:
        LOG.debug("ecran: affichage impossible", exc_info=True)
        return False


def fermer():
    global version
    try:
        import hud
        if hud._ETAT.get("carte") is not None:
            hud.carte(None)
            version += 1
    except Exception:
        pass


def evenement(donnees):
    """Action ponctuelle sur la carte affichee (ex. agrandir une image)."""
    global version
    try:
        import hud
        hud._diffuser(donnees)
        version += 1
        return True
    except Exception:
        return False


def courante():
    """Carte actuellement affichee (dict) ou None."""
    try:
        import hud
        return hud._ETAT.get("carte")
    except Exception:
        return None


# ------------------------------------------------------------- contexte pour le LLM

def _description(c, maxi):
    t = c.get("type")
    lignes = [f"Type : {t}. Titre : {c.get('titre') or '-'}."]
    if t == "texte":
        lignes.append("Contenu :\n" + (c.get("contenu") or ""))
    elif t == "mail":
        for cle, lib in (("statut", "Statut"), ("de", "De"), ("a", "A"),
                         ("objet", "Objet"), ("date", "Date")):
            if c.get(cle):
                lignes.append(f"{lib} : {c[cle]}")
        lignes.append("Texte :\n" + (c.get("corps") or ""))
    elif t == "mails":
        for e in c.get("elements", []):
            lignes.append(f"{e['numero']}. {e['de']} - {e['objet']} ({e['date']})")
    elif t == "images":
        for i, e in enumerate(c.get("images", []), 1):
            lignes.append(f"Image {i} : {e.get('titre') or 'sans titre'}")
    elif t == "web":
        for i, e in enumerate(c.get("resultats", []), 1):
            lignes.append(f"{i}. {e.get('titre')} ({e.get('lien')})")
    texte = "\n".join(lignes)
    return texte if len(texte) <= maxi else texte[:maxi] + " [...]"


def contexte_pour_llm():
    """Bloc a ajouter a la consigne systeme quand l'ecran est ouvert ("" sinon)."""
    c = courante()
    if not c:
        return ""
    aide = {
        "texte": "Pour le modifier, appelle modifier_ecran avec le contenu COMPLET mis a jour.",
        "mail": "Si c'est un brouillon, modifie-le avec modifier_brouillon (le brouillon "
                "Gmail est remplace, rien n'est envoye).",
        "mails": "Pour ouvrir un mail, appelle lire_mail avec son numero.",
        "images": "Pour en agrandir une, appelle agrandir_image avec son numero ; pour "
                  "d'autres images, chercher_images.",
        "web": "Pour ouvrir un resultat, appelle ouvrir_lien avec son numero.",
    }.get(c.get("type"), "")
    return ("\n\nECRAN ACTUEL (ce que l'utilisateur voit en ce moment ; s'il en parle, "
            "c'est de ca) :\n" + _description(c, 3000) + "\n" + aide
            + " Pour le fermer : fermer_ecran.")


def modules_etendus(modules):
    """Ajoute les outils de l'ecran au catalogue du tour quand une carte est ouverte."""
    c = courante()
    if not c or modules is None:
        return modules
    extra = {"affichage"}
    if c.get("type") in ("mail", "mails"):
        extra.add("mail")
    return set(modules) | extra


# ------------------------------------------------------------- changement de sujet

def concerne_ecran(question):
    """La demande porte-t-elle sur la carte affichee ? Petit classement par le LLM local.

    En cas de doute ou d'erreur on garde l'ecran (mieux vaut le laisser que le
    fermer a tort) ; seul un NON explicite le ferme.
    """
    c = courante()
    if not c:
        return False
    import json
    import urllib.request
    from core.config import reglage
    hote = str(reglage("ollama.hote", "http://localhost:11434")).rstrip("/")
    corps = {
        "model": reglage("ollama.modele", "qwen3.5:4b"), "stream": False, "think": False,
        "options": {"temperature": 0, "num_predict": 4},
        "messages": [
            {"role": "system", "content": "Tu classes des demandes. Reponds uniquement OUI ou NON."},
            {"role": "user", "content": (
                "A l'ecran de l'utilisateur :\n" + _description(c, 600)
                + f"\n\nIl vient de dire : « {question} »\n"
                "Parle-t-il de ce qui est affiche (le modifier, poser une question dessus, "
                "le commenter, choisir un element, continuer ce meme sujet) ? OUI ou NON.")},
        ],
    }
    try:
        req = urllib.request.Request(hote + "/api/chat", json.dumps(corps).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            rep = json.loads(r.read())
        verdict = str(rep.get("message", {}).get("content", "")).strip().upper()
        LOG.info("ecran: « %s » concerne l'ecran ? %s", question[:60], verdict[:10])
        return not verdict.startswith("NON")
    except Exception:
        LOG.debug("ecran: classement impossible", exc_info=True)
        return True
