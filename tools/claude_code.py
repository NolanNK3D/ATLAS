"""Confier une tache de CODE a Claude Code (abonnement Pro de l'utilisateur).

ATLAS reste local pour tout le reste ; seul ce qui demande de programmer (« fais-moi
un petit jeu », « une page web pour... ») part chez Claude Code, apres confirmation.

Garde-fous :
- travail dans ~/Bureau/ATLAS/creations/<projet>/ uniquement (dossier courant) ;
- outils autorises : lire / ecrire / modifier des fichiers ; PAS de commandes shell,
  PAS d'acces web (Bash, WebFetch, WebSearch interdits) ;
- une tache a la fois, 15 minutes maximum ;
- consomme le quota de l'abonnement Pro (aucun cout en plus, sauf si le
  « depassement facture » est active dans le compte Claude).
A la fin : notification du bureau, message dans le HUD, et ouverture d'index.html s'il existe.
"""
import json
import re
import subprocess
import threading
import time
from pathlib import Path

from core import ecran, plateforme
from core.config import reglage
from core.registre import outil
from core.util import sans_accents

CREATIONS = Path(__file__).resolve().parent.parent.parent / "creations"
CLAUDE = Path.home() / ".local" / "bin" / "claude"
DUREE_MAX = 15 * 60
_TACHE = {"en_cours": False}
_VERROU = threading.Lock()

CONSIGNE = (
    "Tu es appele par ATLAS, l'assistant vocal de l'utilisateur, qui n'est pas developpeur. "
    "Travaille UNIQUEMENT dans le dossier courant. Demande : {demande}\n\n"
    "Contraintes : si c'est un jeu, une page ou un outil visuel, produis un seul fichier "
    "index.html autonome (HTML/CSS/JS dans le fichier, aucune dependance reseau, "
    "jouable en double-cliquant), en francais, joli et soigne. Sinon, cree les "
    "fichiers necessaires et un LISEZMOI.md qui explique comment l'utiliser. "
    "Termine par un resume de deux phrases, simple, en francais."
)


def _nom_projet(demande, nom):
    base = sans_accents(nom or " ".join(str(demande).split()[:5])).lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:40] or "projet"
    dossier = CREATIONS / base
    n = 2
    while dossier.exists():
        dossier = CREATIONS / f"{base}-{n}"
        n += 1
    return dossier


def _hud(texte):
    try:
        import hud
        hud.dire_jarvis(texte)
    except Exception:
        pass


def _notifier(texte):
    try:
        subprocess.run(plateforme.sur_hote(["notify-send", "-a", "ATLAS", "-i", "applications-development",
                                            "Claude Code", texte]), capture_output=True, timeout=10)
    except Exception:
        pass


def _carte(titre, lignes):
    """Met a jour la carte d'avancement, sans en voler la place a une autre carte."""
    actuelle = ecran.courante() or {}
    if actuelle and not str(actuelle.get("titre", "")).startswith("Claude Code"):
        return
    ecran.montrer("texte", titre=titre, contenu="\n".join(lignes[-25:]))


def _travailler(demande, dossier):
    titre = f"Claude Code — {dossier.name}"
    court = "~/" + str(dossier.relative_to(Path.home().resolve())) \
        if dossier.is_relative_to(Path.home().resolve()) else str(dossier)
    journal = [f"Demande : {demande}", f"Dossier : {court}", ""]
    _carte(titre, journal + ["Claude Code reflechit..."])
    argv = [str(CLAUDE), "-p", CONSIGNE.format(demande=demande),
            "--output-format", "stream-json", "--verbose",
            "--permission-mode", "acceptEdits",
            "--allowedTools", "Read", "Write", "Edit", "Glob", "Grep",
            "--disallowedTools", "Bash", "WebFetch", "WebSearch"]
    if reglage("claude_code.modele", ""):
        argv += ["--model", str(reglage("claude_code.modele"))]
    resume, erreur = "", None
    debut = time.time()
    try:
        proc = subprocess.Popen(argv, cwd=dossier, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                stdin=subprocess.DEVNULL, text=True)
        for ligne in proc.stdout:
            if time.time() - debut > DUREE_MAX:
                proc.kill()
                erreur = "temps maximum depasse (15 min)"
                break
            try:
                ev = json.loads(ligne)
            except ValueError:
                continue
            if ev.get("type") == "assistant":
                for bloc in (ev.get("message") or {}).get("content", []):
                    if bloc.get("type") == "tool_use":
                        cible = (bloc.get("input") or {}).get("file_path") or ""
                        journal.append(f"• {bloc.get('name')} {Path(cible).name}".rstrip())
                        _carte(titre, journal)
            elif ev.get("type") == "result":
                resume = str(ev.get("result") or "").strip()
                if ev.get("is_error"):
                    erreur = resume[:200] or "erreur de Claude Code"
        proc.wait(timeout=30)
        if proc.returncode and not erreur:
            erreur = (proc.stderr.read() or "")[:200] or f"code {proc.returncode}"
    except Exception as e:
        erreur = str(e)[:200]
    finally:
        with _VERROU:
            _TACHE.update(en_cours=False, fin=time.time(), dossier=str(dossier))
    duree = int(time.time() - debut)
    if erreur:
        journal += ["", f"Echec : {erreur}"]
        _carte(titre, journal)
        _hud(f"Claude Code n'a pas pu terminer : {erreur}")
        _notifier(f"Echec : {erreur}")
        return
    page = dossier / "index.html"
    journal += ["", f"Termine en {duree // 60} min {duree % 60:02d} s.", resume]
    _carte(titre, journal)
    if page.exists():
        plateforme.ouvrir(str(page))
    message = f"C'est pret : {dossier.name}." + (" Je l'ouvre." if page.exists() else "")
    _hud(f"{message} {resume[:300]}")
    _notifier(message)


def _annonce(args):
    return (f"Je vais demander a Claude Code, avec ton abonnement Pro, de : "
            f"{str(args.get('demande', ''))[:150]}. Il travaillera dans un dossier "
            "a part, dans creations")


@outil(
    nom="coder_avec_claude",
    description="Confie une tache de PROGRAMMATION a Claude Code : creer un petit jeu, "
                "une page web, un script, un outil. Pour 'fais-moi un petit jeu de...', "
                "'code-moi une page qui...', 'cree un programme pour...'. Le travail se "
                "fait en arriere-plan (plusieurs minutes) ; l'utilisateur est prevenu a la "
                "fin. Pas pour les questions simples.",
    parametres={
        "type": "object",
        "properties": {
            "demande": {"type": "string", "description": "Ce qu'il faut programmer, en detail."},
            "nom": {"type": "string", "description": "Nom court du projet (facultatif)."},
        },
        "required": ["demande"],
    },
    confirmation=True,
    annonce=_annonce,
)
def coder_avec_claude(demande: str, nom: str = "") -> str:
    demande = " ".join(str(demande or "").split())[:2000]
    if not demande:
        return "Que dois-je faire programmer ?"
    if not CLAUDE.exists():
        return "Claude Code n'est pas installe (voir README.md)."
    with _VERROU:
        if _TACHE.get("en_cours"):
            return "Claude Code travaille deja sur une autre tache. Attends qu'elle soit finie."
        dossier = _nom_projet(demande, nom)
        dossier.mkdir(parents=True)
        _TACHE.update(en_cours=True, debut=time.time(), demande=demande, dossier=str(dossier))
    threading.Thread(target=_travailler, args=(demande, dossier), daemon=True,
                     name="claude-code").start()
    return (f"C'est lance : Claude Code travaille sur {dossier.name}. Ca prend souvent deux a "
            "cinq minutes, je te previens quand c'est pret et l'avancement est a l'ecran.")


@outil(
    nom="etat_claude_code",
    description="Ou en est la tache confiee a Claude Code. Pour 'il a fini ?', 'ou en est le jeu'.",
)
def etat_claude_code() -> str:
    if _TACHE.get("en_cours"):
        minutes = int((time.time() - _TACHE["debut"]) // 60)
        return f"Claude Code travaille encore sur {Path(_TACHE['dossier']).name} (depuis {minutes} min)."
    if _TACHE.get("fin"):
        return f"La derniere tache est terminee : {Path(_TACHE['dossier']).name}."
    return "Aucune tache n'a ete confiee a Claude Code."
