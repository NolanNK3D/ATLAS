"""Outils systeme Windows : lancer une application, controler le media, le volume,
et l'extinction propre du PC (N3, avec delai annulable)."""
import ctypes
import os
import subprocess
import time
from pathlib import Path

from core import plateforme
from core.config import reglage
from core.registre import outil

# Codes des touches multimedia Windows
_TOUCHES = {
    "muet": 0xAD,
    "baisser": 0xAE,
    "monter": 0xAF,
    "suivant": 0xB0,
    "precedent": 0xB1,
    "pause": 0xB3,
}


def _presser(code, fois=1):
    for _ in range(fois):
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)
        time.sleep(0.02)


@outil(
    nom="ouvrir_application",
    description="Lance un utilitaire du systeme (calculatrice, bloc-notes, explorateur de "
                "fichiers, parametres) ou une application installee. Pour un jeu, utilise "
                "lancer_jeu. Pour un site, une URL ou une recherche, "
                "utilise TOUJOURS browser_open.",
    parametres={
        "type": "object",
        "properties": {
            "nom": {
                "type": "string",
                "description": "Nom de l'utilitaire Windows "
                               "(calculatrice, bloc-notes, explorateur, parametres).",
            }
        },
        "required": ["nom"],
    },
)
def ouvrir_application(nom: str) -> str:
    """Lance un utilitaire ; reroute par securite les demandes web mal classees."""
    nom_min = nom.lower().strip()

    # Filet de securite contre un mauvais tool-call (frequent avec les petits LLM) :
    # une URL ou un site connu ne doit jamais etre passe a os.startfile comme un exe.
    from tools.navigateur import est_demande_web
    if est_demande_web(nom):
        from tools.navigateur import browser_open
        return browser_open(url=nom)

    if not plateforme.WINDOWS:
        try:
            if nom_min == "spotify":
                plateforme.ouvrir("spotify:")
            elif nom_min in plateforme.UTILITAIRES_LINUX:
                argv = plateforme.utilitaire_linux(nom_min)
                if not argv:
                    return f"Aucune application « {nom} » installee sur ce PC."
                plateforme.lancer(argv)
            else:
                # Toute appli ou jeu installe, par son nom (menu du bureau, Steam).
                from tools.lanceur import lancer
                return lancer(nom) or f"Je ne trouve pas d'application « {nom} » sur ce PC."
            return f"{nom} lance."
        except Exception as e:
            return f"Impossible de lancer {nom} : {e}"

    raccourcis = {
        "spotify": "spotify:",
        "discord": None,  # traite plus bas
        "calculatrice": "calc",
        "bloc-notes": "notepad",
        "explorateur": "explorer",
        "parametres": "ms-settings:",
    }

    if nom_min == "discord":
        base = Path(os.environ.get("LOCALAPPDATA", "")) / "Discord"
        maj = base / "Update.exe"
        if maj.exists():
            subprocess.Popen([str(maj), "--processStart", "Discord.exe"])
            return "Discord lance."
        return "Discord introuvable."

    cible = raccourcis.get(nom_min, nom)

    try:
        # os.startfile (pas de shell) -> évite l'injection de commande via un
        # nom piégé (ex. 'x" & calc & "'). Repli argv-list si indisponible.
        try:
            os.startfile(cible)                        # noqa: S606 (pas de shell)
        except AttributeError:
            subprocess.Popen(["cmd", "/c", "start", "", cible], shell=False)
        return f"{nom} lance."
    except Exception as e:
        return f"Impossible de lancer {nom} : {e}"


@outil(
    nom="controler_media",
    description="Controle la lecture audio ou video en cours",
    parametres={
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["pause", "suivant", "precedent", "muet"],
                "description": "Action a effectuer",
            }
        },
        "required": ["action"],
    },
)
def controler_media(action: str) -> str:
    """Controle la lecture et le volume.

    action : pause, suivant, precedent, monter, baisser, muet
    """
    action = action.lower().strip()
    if action not in _TOUCHES:
        return f"Action inconnue : {action}"

    fois = 5 if action in ("monter", "baisser") else 1
    if not plateforme.WINDOWS:
        try:
            plateforme.media_linux(action, fois)
        except Exception as e:
            return f"Impossible : {e}"
        return f"Fait : {action}."
    _presser(_TOUCHES[action], fois)
    return f"Fait : {action}."


@outil(
    nom="regler_volume",
    description="Monte ou baisse le volume du systeme",
    parametres={
        "type": "object",
        "properties": {
            "sens": {"type": "string", "enum": ["monter", "baisser"]},
            "crans": {
                "type": "integer",
                "description": "Nombre de crans, 2 % chacun. 10 par defaut.",
            },
        },
        "required": ["sens"],
    },
)
def regler_volume(sens: str, crans: int = 10) -> str:
    """Monte ou baisse le volume d'un nombre de crans (2 % par cran)."""
    sens = sens.lower().strip()
    if sens not in ("monter", "baisser"):
        return "Sens invalide."
    if not plateforme.WINDOWS:
        try:
            plateforme.media_linux(sens, max(1, min(crans, 50)))
        except Exception as e:
            return f"Impossible de regler le volume : {e}"
        return f"Volume {sens}."
    _presser(_TOUCHES[sens], max(1, min(crans, 50)))
    return f"Volume {sens}."


# -------------------------------------------------- extinction du PC (N3, physique)

def _annonce_extinction(_args):
    delai = int(reglage("assistant.delai_extinction", 30))
    return (f"Je vais couper les lumieres puis eteindre le PC dans {delai} secondes, "
            "annulable en disant « annule l'extinction »")


_MINUTEUR_ARRET = "atlas-extinction.timer"


def _eteindre_linux(delai):
    """Linux : minuteur systemd utilisateur qui lance « systemctl poweroff » (autorise
    sans mot de passe pour l'utilisateur de la session, verifie : CanPowerOff = yes)."""
    actif = subprocess.run(plateforme.sur_hote(["systemctl", "--user", "is-active", _MINUTEUR_ARRET]),
                           capture_output=True, text=True)
    if actif.stdout.strip() == "active":
        return "Une extinction est deja en cours. Dis « annule l'extinction » pour l'arreter."
    try:
        r = subprocess.run(plateforme.sur_hote(
            ["systemd-run", "--user", "--unit=atlas-extinction", f"--on-active={delai}",
             "--description=ATLAS : extinction du PC", "systemctl", "poweroff"]),
            capture_output=True, text=True, timeout=15)
    except Exception as e:
        return f"Je n'ai pas pu programmer l'extinction ({e})."
    if r.returncode != 0:
        return f"Je n'ai pas pu programmer l'extinction ({(r.stderr or '').strip()[:120]})."
    try:
        subprocess.run(plateforme.sur_hote(
            ["notify-send", "-a", "ATLAS", "-i", "system-shutdown", "Extinction du PC",
             f"Dans {delai} secondes. Dis « Atlas, annule l'extinction » pour l'arreter."]),
            capture_output=True, timeout=10)
    except Exception:
        pass
    return (f"Le PC s'eteint dans {delai} secondes. "
            "Dis « annule l'extinction » si tu changes d'avis.")


@outil(
    nom="eteindre_pc",
    description="Eteint proprement l'ordinateur. A n'utiliser QUE si "
                "l'utilisateur demande explicitement d'eteindre le PC/l'ordinateur "
                "('eteins le PC', 'arrete l'ordinateur', 'coupe le PC'). Coupe d'abord les "
                "lumieres (scene d'extinction), puis programme l'arret avec un delai "
                "annulable en disant « annule l'extinction ». N'est JAMAIS declenchable a "
                "distance.",
    confirmation=True,
    annonce=_annonce_extinction,
)
def eteindre_pc() -> str:
    """Scene d'extinction (lumieres) PUIS arret Windows programme, annulable (shutdown /a)."""
    # 1) Scene d'extinction AVANT l'arret (coupe les lumieres, etc.).
    try:
        from tools import modes
        modes.activer(reglage("assistant.scene_extinction", "off"))
    except Exception:
        pass
    # 2) Arret programme, annulable pendant le delai.
    delai = max(5, int(reglage("assistant.delai_extinction", 30)))
    if not plateforme.WINDOWS:
        return _eteindre_linux(delai)
    try:
        r = subprocess.run(
            ["shutdown", "/s", "/t", str(delai), "/c",
             "Extinction demandee via Jarvis. Dis « annule l'extinction » pour l'arreter."],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0x45B:  # 1115 : un arret est deja programme
            return "Une extinction est deja en cours. Dis « annule l'extinction » pour l'arreter."
        if r.returncode != 0:
            return f"Je n'ai pas pu programmer l'extinction ({(r.stderr or '').strip()[:120]})."
    except Exception as e:
        return f"Je n'ai pas pu programmer l'extinction ({e})."
    return (f"Lumieres coupees. Le PC s'eteint dans {delai} secondes. "
            "Dis « annule l'extinction » si tu changes d'avis.")


@outil(
    nom="annuler_extinction",
    description="Annule une extinction du PC deja programmee (par 'eteins le PC'). Pour "
                "'annule l'extinction', 'n'eteins pas', 'annule l'arret', 'finalement non'.",
)
def annuler_extinction() -> str:
    """Annule l'arret programme (shutdown /a ; sous Linux, le minuteur systemd)."""
    if not plateforme.WINDOWS:
        r = subprocess.run(plateforme.sur_hote(["systemctl", "--user", "stop", _MINUTEUR_ARRET]),
                           capture_output=True, text=True)
        actif = subprocess.run(plateforme.sur_hote(["systemctl", "--user", "is-active",
                                                    _MINUTEUR_ARRET]), capture_output=True, text=True)
        if r.returncode == 0 and actif.stdout.strip() != "active":
            return "C'est annule, le PC reste allume."
        return "Il n'y avait aucune extinction en cours."
    try:
        r = subprocess.run(["shutdown", "/a"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if r.returncode == 0:
            return "C'est annule, le PC reste allume."
        return "Il n'y avait aucune extinction en cours."
    except Exception as e:
        return f"Je n'ai pas pu annuler l'extinction ({e})."
