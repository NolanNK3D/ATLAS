"""Rappels en notification de bureau, qui sonnent meme si ATLAS est ferme.

Chaque rappel est un minuteur systemd UTILISATEUR (systemd-run --user, sans sudo)
qui lance notify-send + un son a l'heure dite. Il survit a la fermeture d'ATLAS
(pas a l'extinction du PC). Index local : ~/.cache/atlas/rappels.json.
"""
import datetime as dt
import json
import re
import subprocess
import time
from pathlib import Path

from core import plateforme
from core.registre import outil

INDEX = Path.home() / ".cache" / "atlas" / "rappels.json"
SON = "/usr/share/sounds/freedesktop/stereo/complete.oga"


def _charger():
    try:
        rappels = json.loads(INDEX.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in rappels if r.get("quand", 0) > time.time()]   # passes : oublies


def _sauver(rappels):
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(rappels, ensure_ascii=False, indent=1), encoding="utf-8")


_JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def _jour(texte, aujourd):
    """« 2026-10-03 », « demain », « apres-demain », « samedi » -> date, sinon None."""
    from core.util import sans_accents
    try:
        return dt.date.fromisoformat(texte[:10])
    except ValueError:
        pass
    t = sans_accents(texte.lower()).replace("-", " ")
    if "apres demain" in t:
        return aujourd + dt.timedelta(days=2)
    if "demain" in t:
        return aujourd + dt.timedelta(days=1)
    if "aujourd" in t:
        return aujourd
    for i, nom in enumerate(_JOURS):
        if nom in t:
            return aujourd + dt.timedelta(days=(i - aujourd.weekday()) % 7 or 7)
    return None


def _quand(dans_minutes=0, heure="", date=""):
    """Horodatage du rappel, ou None si la demande est invalide."""
    maintenant = dt.datetime.now()
    if dans_minutes:
        return maintenant + dt.timedelta(minutes=float(dans_minutes))
    m = re.match(r"^\s*(\d{1,2})\s*(?:h|:|H)\s*(\d{0,2})\s*$", str(heure or ""))
    if not m:
        return None
    jour = maintenant.date()
    if date:
        jour = _jour(str(date), maintenant.date())
        if jour is None:
            return None
    cible = dt.datetime.combine(jour, dt.time(int(m.group(1)) % 24, int(m.group(2) or 0)))
    if cible <= maintenant and not date:
        cible += dt.timedelta(days=1)            # « a 9h » dit le soir -> demain 9h
    return cible


def _parler_heure(t):
    jours = (t.date() - dt.date.today()).days
    jour = "aujourd'hui" if jours == 0 else "demain" if jours == 1 else t.strftime("le %d/%m")
    return f"{jour} a {t.hour} h {t.minute:02d}"


def programmer(secondes, titre, texte):
    """Notification + son dans `secondes` (minuteur systemd utilisateur, survit a la
    fermeture d'ATLAS). Renvoie None si c'est programme, sinon le message d'erreur."""
    unite = f"atlas-rappel-{time.time_ns()}"
    commande = (f'notify-send -a ATLAS -u critical -i appointment-soon {json.dumps(titre)} '
                f'{json.dumps(texte)}; paplay {SON} 2>/dev/null || true')
    argv = ["systemd-run", "--user", "--quiet", f"--unit={unite}",
            f"--on-active={int(secondes)}s", "--timer-property=AccuracySec=1s",
            f"--description=ATLAS : {texte}", "/bin/sh", "-c", commande]
    r = subprocess.run(plateforme.sur_hote(argv), capture_output=True, text=True, timeout=15)
    if r.returncode != 0:
        return (r.stderr or "").strip()[:120] or f"code {r.returncode}"
    rappels = _charger()
    rappels.append({"unite": unite, "texte": texte, "quand": time.time() + int(secondes)})
    _sauver(rappels)
    return None


@outil(
    nom="creer_rappel",
    description="Programme un rappel : une notification sur le PC (avec un son) au moment "
                "voulu, meme si ATLAS est ferme. Donne SOIT dans_minutes, SOIT heure "
                "(HH:MM, et date : 'demain', 'samedi' ou AAAA-MM-JJ). Pour "
                "'rappelle-moi dans 20 minutes de...', 'rappelle-moi a 18h30 de...'.",
    parametres={
        "type": "object",
        "properties": {
            "texte": {"type": "string", "description": "De quoi faut-il se souvenir."},
            "dans_minutes": {"type": "number", "description": "Dans combien de minutes."},
            "heure": {"type": "string", "description": "Heure HH:MM."},
            "date": {"type": "string",
                     "description": "Jour : 'demain', 'samedi' ou AAAA-MM-JJ (facultatif)."},
        },
        "required": ["texte"],
    },
)
def creer_rappel(texte: str, dans_minutes: float = 0, heure: str = "", date: str = "") -> str:
    texte = " ".join(str(texte or "").split())[:200]
    if not texte:
        return "De quoi dois-je te rappeler ?"
    try:
        quand = _quand(dans_minutes, heure, date)
    except (TypeError, ValueError):
        quand = None
    if quand is None:
        return "Dis-moi dans combien de minutes, ou a quelle heure."
    secondes = int((quand - dt.datetime.now()).total_seconds())
    if secondes < 10:
        return "Ce moment est deja passe."
    erreur = programmer(secondes, "Rappel ATLAS", texte)
    if erreur:
        return f"Je n'ai pas pu programmer le rappel ({erreur})."
    return f"C'est note : je te le rappelle {_parler_heure(quand)}."


@outil(
    nom="lister_rappels",
    description="Liste les rappels a venir. Pour 'quels sont mes rappels'.",
)
def lister_rappels() -> str:
    rappels = sorted(_charger(), key=lambda r: r["quand"])
    if not rappels:
        return "Tu n'as aucun rappel programme."
    return "Rappels a venir : " + " ; ".join(
        f"{i}. {_parler_heure(dt.datetime.fromtimestamp(r['quand']))} : {r['texte']}"
        for i, r in enumerate(rappels, 1))


@outil(
    nom="annuler_rappel",
    description="Annule un rappel par son numero (voir lister_rappels) ou par un mot de son texte.",
    parametres={
        "type": "object",
        "properties": {"quoi": {"type": "string", "description": "Numero ou mot du rappel."}},
        "required": ["quoi"],
    },
)
def annuler_rappel(quoi: str) -> str:
    rappels = sorted(_charger(), key=lambda r: r["quand"])
    quoi = str(quoi or "").strip().lower()
    cibles = ([rappels[int(quoi) - 1]] if quoi.isdigit() and 0 < int(quoi) <= len(rappels)
              else [r for r in rappels if quoi and quoi in r["texte"].lower()])
    if not cibles:
        return "Je ne trouve pas ce rappel."
    for r in cibles:
        subprocess.run(plateforme.sur_hote(["systemctl", "--user", "stop", r["unite"] + ".timer"]),
                       capture_output=True, timeout=15)
    _sauver([r for r in rappels if r not in cibles])
    return f"{len(cibles)} rappel(s) annule(s)."
