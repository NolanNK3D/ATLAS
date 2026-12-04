"""Etat « jeu en cours », pose par scripts/atlas_jeu_auto.sh.

- mode leger (drapeau ~/.cache/atlas/mode-jeu) : la carte graphique est au jeu ;
  Ollama tourne sur le PROCESSEUR avec un modele adapte (jeu.modele,
  qwen3:4b-instruct par defaut : 8/10 au banc d'outils contre 5/10 pour qwen3:1.7b ;
  qwen3.5 est ~10x plus lent a lire la consigne sur processeur). ATLAS continue d'ecouter, avec une consigne courte et un jeu
  d'outils fixe : sur processeur, relire une longue consigne couterait ~1 min,
  alors qu'un debut de requete identique d'un tour a l'autre reste en cache.
- pause (drapeau ~/.cache/atlas/pause-jeu) : ATLAS n'ecoute plus pendant le jeu.
"""
import time
from pathlib import Path

from core.config import reglage

DOSSIER = Path.home() / ".cache" / "atlas"
DRAPEAU_LEGER = DOSSIER / "mode-jeu"
DRAPEAU_PAUSE = DOSSIER / "pause-jeu"

# Outils utiles en jouant : musique, volume, minuteurs, rappels, meteo, recherche,
# actualites, memoire, notes, agenda, mails, presse-papiers. Pas de vision.
MODULES_JEU = ("media", "spotify", "temps", "rappels", "meteo", "web", "actualites",
               "memoire", "notes", "agenda", "mail", "presse_papiers", "calcul")

CONSIGNE = (
    "Tu es ATLAS, l'assistant vocal francais de l'utilisateur. Il joue en "
    "ce moment a un jeu video : reponds en une ou deux phrases courtes, parlees, sans "
    "markdown, sans liste ni emoji. Tutoie-le.\n"
    "Quand il demande d'AGIR ou une information RECENTE, appelle l'outil, ne fais pas "
    "semblant : chercher sur internet -> chercher_web ; actualites -> actualites ; "
    "reseaux sociaux -> reseaux_sociaux ; rappel -> creer_rappel ; agenda -> get_events, "
    "create_event, delete_event ; mails -> compte_rendu_mails, lire_mails, "
    "mettre_a_la_corbeille, archiver_mail ; noter une idee -> noter ; retenir une info "
    "sur lui -> remember ; heure ou date -> heure_et_date ; musique -> outils media. Sinon reponds directement. Ne repete jamais "
    "sa question. N'invente rien ; si tu ne sais pas, dis-le.")

_CACHE = [0.0, None]


def etat():
    """'leger', 'pause' ou None. Lu au plus une fois par seconde."""
    maintenant = time.monotonic()
    if maintenant - _CACHE[0] > 1.0:
        valeur = None
        if DRAPEAU_LEGER.exists():
            valeur = "leger"
        elif DRAPEAU_PAUSE.exists():
            valeur = "pause"
        _CACHE[:] = [maintenant, valeur]
    return _CACHE[1]


def leger():
    return etat() == "leger"


def en_pause():
    return etat() == "pause"


def modele():
    return str(reglage("jeu.modele", "qwen3:4b-instruct"))


def options():
    """Options Ollama du mode leger : peu de fils pour laisser le processeur au jeu."""
    return {"num_thread": int(reglage("jeu.fils", 6) or 6), "temperature": 0.3,
            "num_predict": 200}


def consigne(memoire_texte=""):
    """Consigne courte et STABLE : date du jour seulement (l'heure changerait a chaque
    minute et ferait relire consigne + outils au processeur ; heure_et_date la donne)."""
    t = time.localtime()
    jours = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
    mois = ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
            "septembre", "octobre", "novembre", "decembre")
    return (CONSIGNE + f"\n\nNous sommes le {jours[t.tm_wday]} {t.tm_mday} "
            f"{mois[t.tm_mon - 1]} {t.tm_year}." + (memoire_texte or ""))
