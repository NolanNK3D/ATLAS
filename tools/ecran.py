"""Capture d'écran et lecture visuelle ponctuelle, sans contrôle du PC."""
import logging

from core.registre import outil

LOG = logging.getLogger("jarvis.ecran")

# Côté le plus large envoyé au modèle de vision.
LARGEUR_CAPTURE = 1568
LARGEUR_VISION_LOCALE = 1280

# Derniere capture : geometrie du moniteur (pixels physiques) + dimensions de
# l'image ENVOYÉE au modèle. Sert à tools/souris.py pour convertir des coordonnées
# vues dans l'image -> coordonnees ecran reelles (cf. cliquer_ecran).
_DERNIERE = None


def derniere_capture():
    """Renvoie {moniteur, largeur, hauteur} de la derniere capture, ou None."""
    return _DERNIERE


def _fenetre_active(moniteur_global):
    """Rectangle borné de la fenêtre Windows active, ou None en repli."""
    try:
        import ctypes
        from ctypes import wintypes
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return None
        rect = wintypes.RECT()
        if not ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        gauche = max(int(rect.left), int(moniteur_global["left"]))
        haut = max(int(rect.top), int(moniteur_global["top"]))
        droite = min(int(rect.right),
                     int(moniteur_global["left"] + moniteur_global["width"]))
        bas = min(int(rect.bottom),
                  int(moniteur_global["top"] + moniteur_global["height"]))
        if droite - gauche < 80 or bas - haut < 80:
            return None
        return {"left": gauche, "top": haut,
                "width": droite - gauche, "height": bas - haut}
    except Exception:
        return None


@outil(
    nom="capture_screen",
    description="Capture l'ecran de l'utilisateur pour VOIR ce qui y est affiche. A "
                "utiliser des que la question fait reference a l'ecran ou a ce qui est "
                "visible : 'qu'est-ce que c'est', 'lis ca', 'cette erreur', 'mon ecran', "
                "'ce message', 'traduis ce texte', 'qu'est-ce qui est ouvert', etc. "
                "L'image est renvoyee et tu peux ensuite la decrire ou la lire.",
    parametres={
        "type": "object",
        "properties": {
            "ecran": {"type": "integer",
                      "description": "Ecran a capturer : 0 = principal (defaut), "
                                     "1 = premier, 2 = deuxieme."},
            "cible": {"type": "string", "enum": ["ecran", "fenetre_active"],
                      "description": "Zone à capturer. Par défaut : écran complet."},
        },
    },
    lent=True,
    phrase_attente="Je regarde ton ecran.",
)
def capture_screen(ecran: int = 0, cible: str = "ecran", largeur_max: int = LARGEUR_CAPTURE):
    """Capture l'écran et renvoie une image JPEG (base64) au modèle de vision.

    ecran : 0 = ecran principal (defaut), 1 = premier ecran, 2 = deuxieme...
    Renvoie un dict {"image": {...}, "apercu": ...} en cas de succes, sinon une
    chaine d'erreur. Le dispatch transforme l'image en bloc image.
    """
    try:
        import base64
        import io
        import mss
        from PIL import Image
    except ImportError:
        return "La capture d'ecran n'est pas installee (mss et Pillow)."

    from core import plateforme
    if not plateforme.WINDOWS:
        image = _capture_linux(str(cible).lower() == "fenetre_active")
        if image is None:
            return "Impossible de capturer l'ecran."
        return _encoder(image, {"left": 0, "top": 0, "width": image.size[0], "height": image.size[1]},
                        ecran, largeur_max)
    try:
        with mss.mss() as sct:
            # monitors[0] = tous les ecrans reunis ; [1] = principal, [2] = second...
            moniteurs = sct.monitors
            if ecran and 1 <= ecran < len(moniteurs):
                zone = moniteurs[ecran]
            else:
                zone = moniteurs[1] if len(moniteurs) > 1 else moniteurs[0]
            if str(cible).lower() == "fenetre_active":
                zone = _fenetre_active(moniteurs[0]) or zone
            brut = sct.grab(zone)

        image = Image.frombytes("RGB", brut.size, brut.rgb)
        return _encoder(image, zone, ecran)
    except Exception:
        LOG.exception("capture d'écran impossible")
        return "Impossible de capturer l'écran."


def _encoder(image, zone, ecran=0, largeur_max=LARGEUR_CAPTURE):
    """Redimensionne, memorise la geometrie (tools/souris.py) et encode en JPEG base64."""
    import base64
    import io
    largeur, hauteur = image.size
    if largeur > largeur_max:
        ratio = largeur_max / largeur
        image = image.resize((largeur_max, max(1, round(hauteur * ratio))))
    global _DERNIERE
    _DERNIERE = {"moniteur": dict(zone), "largeur": image.size[0], "hauteur": image.size[1]}
    tampon = io.BytesIO()
    image.convert("RGB").save(tampon, format="JPEG", quality=80)
    return {
        "image": {"media_type": "image/jpeg", "data": base64.b64encode(tampon.getvalue()).decode("ascii")},
        "apercu": f"Capture ecran {ecran or 1} ({image.size[0]}x{image.size[1]}).",
    }


def _capture_linux(fenetre_active=False):
    """Capture d'ecran Linux, sans fenetre ni son ; le fichier est supprime aussitot.

    KDE : spectacle. Cinnamon/Mint et GNOME : gnome-screenshot. Sinon scrot ou grim
    (Wayland wlroots). Dernier recours sous X11 : Pillow (ImageGrab).
    """
    import subprocess
    from pathlib import Path

    from PIL import Image

    from core import plateforme
    chemin = Path.home() / ".cache" / "atlas" / "capture-ecran.png"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.unlink(missing_ok=True)
    candidats = [
        ["spectacle", "-b", "-n", "-a" if fenetre_active else "-f", "-o", str(chemin)],
        ["gnome-screenshot", *(["-w"] if fenetre_active else []), "-f", str(chemin)],
        ["scrot", *(["-u"] if fenetre_active else []), "-o", str(chemin)],
        ["grim", str(chemin)],
    ]
    try:
        argv = plateforme.premiere_commande(candidats)
        if argv:
            subprocess.run(plateforme.sur_hote(argv), capture_output=True, timeout=20)
        if chemin.exists():
            with Image.open(chemin) as img:
                return img.convert("RGB")
        if not plateforme.session_wayland():
            from PIL import ImageGrab
            return ImageGrab.grab().convert("RGB")
        return None
    except Exception:
        LOG.exception("capture d'ecran impossible")
        return None
    finally:
        chemin.unlink(missing_ok=True)


def _vision_locale(question, image_b64):
    """Analyse l'image avec le modele Ollama local (qwen3.5 sait lire une image)."""
    import json
    import urllib.request

    from core.config import reglage
    hote = str(reglage("ollama.hote", "http://localhost:11434")).rstrip("/")
    corps = {
        "model": reglage("ollama.modele", "qwen3.5:4b"), "stream": False, "think": False,
        "options": {"temperature": 0.2, "num_predict": 220},
        "messages": [
            {"role": "system", "content": (
                "Tu regardes une capture de l'ecran de l'utilisateur. Reponds en francais, "
                "en deux ou trois phrases parlees (pas de listes ni de markdown), uniquement "
                "sur ce qui repond a sa question. Lis les textes visibles quand c'est utile. "
                "Si tu ne vois pas assez bien, dis-le. Ne recopie pas de mot de passe.")},
            {"role": "user", "content": question or "Que vois-tu sur mon ecran ?",
             "images": [image_b64]},
        ],
    }
    req = urllib.request.Request(hote + "/api/chat", json.dumps(corps).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read()).get("message", {}).get("content", "").strip()


def analyser_ecran(question: str) -> str:
    """Analyse une seule capture avec le modèle quotidien, jamais avec Astra."""
    from core import cloud
    from core.routage import mode_actuel

    if mode_actuel() == "local":
        import time
        debut = time.monotonic()
        # 1280 px : le texte reste lisible, ~35 % de calcul en moins qu'en 1568 px.
        capture = capture_screen(cible="ecran", largeur_max=LARGEUR_VISION_LOCALE)
        if not isinstance(capture, dict) or not capture.get("image"):
            return f"Je ne peux pas voir l'ecran : {capture}"
        try:
            texte = _vision_locale(question, capture["image"]["data"])
            LOG.info("vision locale %.1fs", time.monotonic() - debut)
            return texte or "Je n'arrive pas a lire ce qu'il y a a l'ecran."
        except Exception:
            LOG.exception("vision locale")
            return "Le modele local ne repond pas pour l'analyse de l'ecran (Ollama est-il lance ?)."
    capture = capture_screen(cible="fenetre_active")
    if not isinstance(capture, dict) or not capture.get("image"):
        return f"Je ne peux pas voir l'écran : {capture}"
    if not cloud.disponible():
        return "Aucun fournisseur cloud avec vision n'est configuré."
    systeme = (
        "Tu aides l'utilisateur à comprendre une capture de sa fenêtre active. "
        "Réponds en français, brièvement et précisément. Décris seulement ce qui "
        "est utile à sa question. Ne prétends effectuer aucune action. Si une "
        "information sensible apparaît, ne la recopie pas intégralement."
    )
    try:
        return cloud.repondre_vision(
            systeme, question, capture["image"]["data"], qualite=False)
    except Exception:
        LOG.exception("analyse ponctuelle de l'écran impossible")
        return "Je n'arrive pas à analyser l'écran pour le moment."
