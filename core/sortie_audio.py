"""Sortie de la voix d'ATLAS sur Linux : une enceinte precise, sans toucher au reste.

Cas d'usage : micro du casque Bluetooth, voix sur l'enceinte de
l'ecran (ou du PC quand l'ecran n'est pas branche). La sortie par defaut du systeme
reste celle de ses autres applications ; seule la voix d'ATLAS est dirigee, via
`pw-cat --target <sortie PipeWire>`.

audio.sortie (config.yaml) :
  - vide / absent : comportement d'avant (sortie par defaut, sounddevice) ;
  - "ecran"       : la sortie HDMI/DisplayPort ou un moniteur est branche, sinon
                    audio.sortie_repli (defaut : haut-parleurs du PC, « Speaker ») ;
  - autre texte   : premier nom de sortie PipeWire qui le contient.
"""
import glob
import json
import re
import shutil
import subprocess
import time

from core.config import reglage

_CACHE = {"quand": 0.0, "choix": None, "cle": None}
_DUREE_CACHE = 10.0


def _commande(argv):
    """Directement si l'outil existe ici (distrobox : PipeWire partage), sinon sur l'hote."""
    if shutil.which(argv[0]):
        return list(argv)
    from core.plateforme import sur_hote
    return sur_hote(argv)


def _sorties():
    r = subprocess.run(_commande(["pactl", "-f", "json", "list", "sinks"]),
                       capture_output=True, text=True, timeout=5)
    return json.loads(r.stdout or "[]")


def _lire(chemin):
    try:
        with open(chemin, errors="ignore") as f:
            return f.read()
    except OSError:
        return ""


def _ecrans_nvidia():
    """{numero de pcm: True} pour les prises HDMI de la carte NVIDIA ou un moniteur est
    branche. Ses sorties « Pro » n'ont pas de port : on lit l'ELD de chaque prise
    (eld#C.N, dans l'ordre des pcm 3, 7, 8, 9)."""
    branches = set()
    for carte in glob.glob("/proc/asound/card*"):
        if "nvidia" not in _lire(f"{carte}/id").lower():
            continue
        pcms = sorted(int(m.group(1)) for p in glob.glob(f"{carte}/pcm*p")
                      if (m := re.search(r"pcm(\d+)p$", p)))
        elds = sorted(glob.glob(f"{carte}/eld#*"),
                      key=lambda p: int(p.rsplit(".", 1)[-1]))
        for pcm, eld in zip(pcms, elds):
            if re.search(r"monitor_present\s+1", _lire(eld)):
                branches.add(pcm)
    return branches


def _sortie_ecran(sorties):
    nvidia = _ecrans_nvidia()
    for s in sorties:
        nom = s.get("name", "")
        ports = s.get("ports") or []
        if "hdmi" in nom.lower() and any(p.get("availability") == "available" for p in ports):
            return nom
        m = re.search(r"pro-output-(\d+)$", nom)
        if m and int(m.group(1)) in nvidia:
            return nom
    return None


def choisir():
    """Nom de la sortie PipeWire pour la voix, ou None (sortie par defaut)."""
    voulu = str(reglage("audio.sortie", "") or "").strip()
    if not voulu:
        return None
    maintenant = time.monotonic()
    if _CACHE["cle"] == voulu and maintenant - _CACHE["quand"] < _DUREE_CACHE:
        return _CACHE["choix"]
    try:
        sorties = _sorties()
    except Exception:
        sorties = []
    choix = None
    if voulu.lower() == "ecran":
        choix = _sortie_ecran(sorties)
        if choix is None:
            voulu = str(reglage("audio.sortie_repli", "Speaker") or "")
    if choix is None and voulu:
        choix = next((s["name"] for s in sorties if voulu.lower() in s.get("name", "").lower()
                      or voulu.lower() in str(s.get("description", "")).lower()), None)
    _CACHE.update(quand=maintenant, choix=choix, cle=str(reglage("audio.sortie", "")))
    return choix


def commande_lecture(sortie, frequence, canaux=1):
    """pw-cat qui lit du PCM 16 bits sur l'entree standard, vers `sortie`."""
    return _commande(["pw-cat", "--playback", "--target", sortie, "--rate", str(int(frequence)),
                     "--channels", str(canaux), "--format", "s16", "--latency", "100ms", "-"])
