"""Décision commune des routes prioritaires et des domaines d'outils.

Ce module ne réalise aucune action : il choisit seulement le chemin. Le micro
principal et les satellites consomment ainsi exactement la même décision, sans
dupliquer les heuristiques Alexa/média/Astra/Hermes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import logging
import re

from core.util import sans_accents

LOG = logging.getLogger("jarvis.routage_intentions")


@dataclass(frozen=True)
class Decision:
    """Route prioritaire à exécuter avant le LLM général."""

    type: str                         # "outil" | "vision" | "astra" | "hermes"
    outil: str = ""
    arguments: dict = field(default_factory=dict)
    tache: str = ""


def decider_prioritaire(phrase: str, piece: str = "") -> Decision | None:
    """Renvoie une route déterministe commune au PC et aux satellites."""
    phrase = str(phrase or "").strip()
    if not phrase:
        return None

    # Caméra/gestes : commandes locales explicites, avant toute interprétation
    # domotique ou média.
    try:
        from tools.gestes import (demande_calibration_gestes,
                                  demande_demo_gestes,
                                  demande_mode_regard,
                                  demande_mode_visio)
        regard = demande_mode_regard(phrase)
        visio = demande_mode_visio(phrase)
        if regard is True:
            return Decision("outil", "lancer_mode_regard")
        if regard is False:
            return Decision("outil", "quitter_mode_regard")
        if visio is True:
            return Decision("outil", "lancer_demo_gestes")
        if visio is False:
            return Decision("outil", "controler_gestes", {"actif": False})
        if demande_demo_gestes(phrase):
            return Decision("outil", "lancer_demo_gestes")
        if demande_calibration_gestes(phrase):
            return Decision("outil", "lancer_calibration_gestes")
    except Exception:
        LOG.exception("routage caméra et gestes")

    # Une invocation Astra explicite vaut autorisation pour la tâche sûre
    # demandée ; les garde-fous de l'opérateur restent appliqués ensuite.
    try:
        from tools.astra_pc import extraire_commande_explicite
        tache = extraire_commande_explicite(phrase)
        if tache is not None:
            return Decision("astra", tache=tache)
    except Exception:
        LOG.exception("routage Astra explicite")

    if est_demande_vision_ecran(phrase):
        return Decision("vision", tache=phrase)

    for module, fonction in (
        ("tools.alexa", "router_commande"),
        ("tools.media", "router_commande_media"),
        ("tools.apps", "router_ouverture_simple"),
        ("tools.memoire", "router_memorisation"),
    ):
        try:
            mod = __import__(module, fromlist=[fonction])
            route = getattr(mod, fonction)(phrase, piece=piece)
            if route:
                nom, arguments = route
                return Decision("outil", nom, arguments or {})
        except Exception:
            LOG.exception("routage prioritaire %s", module)

    try:
        from tools.deleguer_a_hermes import extraire_tache_contenu, hermes_disponible
        tache = extraire_tache_contenu(phrase) if hermes_disponible() else None
        if tache is not None:
            return Decision("hermes", tache=tache)
    except Exception:
        LOG.exception("routage Hermes contenu")

    return None


_REFERENCES_ECRAN = (
    "ecran", "affiche", "cette erreur", "ce message", "cette fenetre",
    "cette page", "ce texte", "ce qui est ouvert", "ce que tu vois",
)
_INTENTIONS_VISION = (
    "lis", "lire", "regarde", "voir", "decris", "decrire", "explique",
    "expliquer", "traduis", "traduire", "c est quoi", "qu est ce que",
    "que vois tu", "qu est ce qui",
)
_ACTIONS_ECRAN = (
    "clique", "double clique", "tape ", "saisis", "ouvre", "ferme", "deplace",
    "active", "desactive", "selectionne", "configure", "installe", "supprime",
)


def est_demande_vision_ecran(phrase: str) -> bool:
    """Vrai pour une lecture visuelle sans action sur l'interface."""
    p = " ".join(re.sub(
        r"[^a-z0-9]+", " ", sans_accents(str(phrase or "").lower())
    ).split())
    if any(action in p for action in _ACTIONS_ECRAN):
        return False
    return (any(ref in p for ref in _REFERENCES_ECRAN)
            and any(intent in p for intent in _INTENTIONS_VISION))


# Groupes utilisés uniquement pour réduire le catalogue d'outils transmis au
# LLM. Une action inconnue conserve le catalogue complet : le filtrage améliore
# les cas clairs sans rendre les formulations nouvelles impossibles.
_DOMAINES = (
    (("heure", "date", "minuteur", "chronometre", "chrono", "timer", "alarme", "rappel",
      "rappelle moi", "previens moi", "previens moi", "reveille moi", "sonne dans",
      "dans une heure", "dans une demi heure"),
     {"temps", "notes", "rappels"}),
    (("copie", "copier", "colle", "presse papier"), {"presse_papiers"}),
    (("bourse", "action ", "actions ", "cours de", "cac 40", "cac40", "nasdaq", "dow jones",
      "bitcoin", "ethereum", "crypto", "combien vaut le"), {"marches"}),
    (("jour ferie", "jours feries", "ferie", "pont ", "le 11 novembre", "toussaint", "noel tombe",
      "paques"), {"temps"}),
    (("qualite de l air", "pollution", "pollue", "pollen", "pollens", "allergie", "ozone"),
     {"meteo"}),
    (("brief", "briefing", "ma journee", "programme du jour", "ce qui m attend",
      "resume de ma journee", "compte rendu", "fais moi le point", "fais le point", "debriefing", "point sur ma journee"),
     {"brief", "agenda", "meteo", "mail"}),
    (("combien font", "combien fait", "calcule", "calcul", " fois ", "divise", "multiplie",
      "pourcent", " racine", "puissance", "convertis", "conversion", " en euros",
      " en dollars", " en miles", " en km", " en psi", " en bar", "fahrenheit", "pouces",
      "taux de change"), {"calcul"}),
    (("c est quoi", "qu est ce que c est", "qui est", "qui etait", "qui a invente",
      "parle moi de", "wikipedia", "definition", "capitale", "histoire de", "ne en",
      "date de naissance", "population"), {"savoir", "web"}),
    (("itineraire", "trajet", "combien de temps pour aller", "pour aller a", "distance",
      "kilometres jusqu", "route pour", "ou se trouve", "adresse de", "sur la carte",
      "a velo jusqu", "a pied jusqu"), {"carte"}),
    (("pres de chez moi", "plus proche", "autour de moi", "a cote de chez moi",
      "boulangerie", "pharmacie", "magasin de velo", "supermarche", "station essence",
      "distributeur", "restaurant", "pizzeria", "garage", "medecin"), {"autour", "carte"}),
    (("soleil", "coucher du soleil", "lever du soleil", "il fait nuit", "fait nuit a",
      "nuit tombe", "jusqu a quelle heure je peux rouler"), {"meteo"}),
    (("temps de jeu", "heures de jeu", "combien d heures j ai joue", "le plus joue",
      "derniere partie"), {"lanceur"}),
    (("batterie", "temperature du pc", "espace disque", "etat du pc", "processeur",
      "eteins le pc", "eteins l ordinateur", "eteindre le pc", "annule l extinction",
      "arrete l ordinateur"), {"stats", "systeme"}),
    (("meteo", "temperature", "pleut", "pluie", "pleuvoir", "pleuvra", "orage", "temps fait",
      "quel temps", "fera t il", "fera beau", "faire beau", "previsions",
      "temps qu il fait", "fait il beau", "fait beau", "fait chaud", "fait froid",
      " neige", " vent ", " soleil", "k way", "kway", "parapluie", "impermeable", "le temps pour",
      "le temps ce", "le temps demain", "pour rouler", "rouler aujourd", "rouler demain",
      "sortir en velo", "sortie velo", "y aura du vent", "orageux"), {"meteo"}),
    (("mail", "mails", "email", "emails", "courriel", "courriels", "gmail",
      "brouillon", "brouillons", "boite de reception", "ma boite"),
     {"mail", "factures", "brief"}),
    (("agenda", "calendrier", "rendez vous", " rdv ", "evenement", "deadline", "planning",
      "j ai quoi", "qu est ce que j ai", "de prevu", "mon programme", "emploi du temps",
      " reunion", " libre ", " dispo", "disponible", "occupe", "bloque moi", "creneau",
      "note dans mon agenda", "dans mon agenda"), {"agenda", "loopstr", "suivi"}),
    (("actu", "actus", "actualite", "actualites", " news", "infos", "quoi de neuf",
      "qu est ce qui se passe", "que se passe t il", "il se passe quoi", "derniere heure",
      "dernieres heures", "a la une", "journal", "les gros titres"),
     {"actualites", "web"}),
    (("reseaux sociaux", "reseau social", "reddit", "mastodon", "hacker news", "twitter",
      "bluesky", "ce qui se dit", "on dit de", "les gens disent", "tendance", "buzz"),
     {"actualites", "web"}),
    (("cherche", "recherche", "google", "trouve moi", "renseigne toi", "sur internet",
      "sur le net"), {"web", "actualites"}),
    (("je m nomme", "j aime ",   # « je m'appelle », reecrit plus bas "je prefere", "je deteste", "j adore", "retiens",
      "n oublie pas", "souviens toi", "mon frere", "ma soeur", "ma copine", "mon copain",
      "ma femme", "mon mari", "ma mere", "mon pere", "mon chien", "mon chat",
      "mon anniversaire", "tu sais quoi sur moi", "qu est ce que tu sais"), {"memoire"}),
    (("spotify", "playlist", "musique", "chanson", "morceau", "netflix",
      "volume", "pause", "lecture", "piste", "sortie audio"),
     {"spotify", "media", "musique", "audio", "systeme"}),
    (("lumiere", "lampe", "hue", "amaran", "clim", "climatisation",
      "ventilateur", "prise", "alexa", "echo", "domotique"),
     {"lumieres", "amaran", "alexa", "google_home", "modes", "scenes"}),
    (("ecran", "fenetre", "souris", "clique", "clic", "ordinateur", " pc ",
      "application", "logiciel", "dossier", "telechargements", "parametre"),
     {"ecran", "souris", "apps", "systeme", "astra_pc", "gestes", "stats"}),
    (("chrome", "brave", "firefox", "navigateur", "onglet", "site", "page web", "internet",
      " va sur ", " aller sur ", "ouvre youtube", "ouvre netflix",
      "cherche sur le web", "recherche web", "reserve", "reservation"),
     {"navigateur", "web", "reservation"}),
    (("script", "hook", "accroche", "storyboard", "contenu", "video",
      "youtube", "tiktok", "reel", "publication", "inspiration"),
     {"contenu", "suivi", "deleguer_a_hermes"}),
    (("hermes", "recherche de fond", "analyse approfondie", "compare",
      "comparaison", "synthese", "veille"), {"deleguer_a_hermes", "web"}),
    (("photo", "photos", "image", "images", "montre moi", "affiche moi",
      "a l ecran", "sur l ecran", "recette", "etapes", "tableau",
      "ferme l ecran", "a quoi ressemble"), {"affichage", "web"}),
    ((" jeu ", " jeux ", "jouer", "steam"), {"lanceur", "apps"}),
    (("petit jeu", "un jeu de", "cree un jeu", "code moi", "coder", "un programme", "page web",
      "site web", "script", "claude code", "application qui"), {"claude_code"}),
    (("n8n", "automatisation", "publie", "publier", "poste sur", "instagram", "tiktok"),
     {"n8n"}),
    (("youtube", "vues", "abonnes", "ma chaine", "ma video", "mes videos"), {"youtube"}),
    (("fichier", "fichiers", "dossier", "telecharg", "pdf", "document", "range mes",
      "ranger", "rangement", "devis", "contrat", " cv ", "trouve mon", "trouve ma",
      "trouve mes", "retrouve", "ou est mon", "ou est ma", "ou sont mes", "cherche mon",
      "cherche ma", "cherche mes"), {"fichiers"}),
    (("discord", "mention", "salon discord"), {"discord_bot"}),
    (("instagram", "abonne", "followers", "vues"), {"instagram"}),
    ((" appel", " appelle", "telephone", "raccroche", "portable", "iphone"),
     {"appels", "appel_direct", "telephone"}),
    (("obs", "stream", "direct", "replay", "scene"), {"obs", "scenes"}),
    (("memoire", "souviens", "rappelle toi", "oublie"), {"memoire"}),
    (("note", "notes", "idee", "pense bete"), {"notes"}),
    (("mode hybride", "mode qualite", "mode local", "mode cloud"),
     {"budget", "modes"}),
    (("budget", "cout", "depense", "consommation api"), {"budget"}),
    (("abonnement", "transaction", "releve", "finance"), {"finances", "factures"}),
    (("gpu", "cpu", "ram", "memoire vive", "statistiques pc"), {"stats"}),
    (("personnalite", "mode neutre", "mode concis", "sarcastique"),
     {"personnalite", "modes"}),
    (("presence", "je suis rentre", "je pars", "retour maison"),
     {"presence", "scenes"}),
)

_VERBES_ACTION_GENERIQUES = {
    "active", "activer", "affiche", "afficher", "ajoute", "ajoutes", "ajouter",
    "rajoute", "rajouter", "mets", "inscris", "bloque", "reserve",
    "baisse", "baisser", "change",
    "changer", "controle", "controler", "corrige", "corriger", "cree", "creer",
    "demarre", "demarrer", "envoie", "envoyer", "eteins", "eteindre", "ferme",
    "fermer", "fais", "faire", "lance", "lancer", "lis", "lire", "mets",
    "mettre", "modifie", "modifier", "montre", "montrer", "note", "noter",
    "ouvre", "ouvrir", "planifie", "planifier", "prepare", "preparer",
    "programme", "programmer", "cherche", "chercher", "supprime", "supprimer",
    "trouve", "trouver", "retrouve", "annule", "annuler", "archive", "archiver",
}


def modules_pour_phrase(phrase: str) -> set[str] | None:
    """Modules utiles au LLM, ensemble vide pour une réponse sans outil.

    ``None`` signifie « catalogue complet » : repli conservateur lorsqu'une action
    est demandée mais que son domaine n'est pas reconnu.
    """
    normalise = " ".join(re.sub(
        r"[^a-z0-9]+", " ", sans_accents(str(phrase or "").lower())
    ).split())
    enveloppe = f" {normalise} "
    # « il s'appelle », « je m'appelle » : un nom, pas un appel telephonique.
    enveloppe = re.sub(r" (s|m|t) appel(le|les|lent) ", r" \1 nomme ", enveloppe)
    modules = set()
    if re.search(r"\bdans \d+ ?(min|minutes?|heures?|h|secondes?)\b", enveloppe):
        modules.update({"temps", "rappels"})
    for expressions, candidats in _DOMAINES:
        if any(expr in enveloppe for expr in expressions):
            modules.update(candidats)
    if modules:
        # Ces outils transverses sont petits et fréquemment nécessaires après une
        # action spécialisée (réponse, changement de mode, état des tâches).
        modules.update({"reponses"})
        return modules

    mots = set(normalise.split())
    if mots & _VERBES_ACTION_GENERIQUES:
        return None
    return set()
