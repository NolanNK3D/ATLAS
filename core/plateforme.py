"""Actions systeme multi-plateformes : ouvrir une app/URI, controler le media.

Windows : os.startfile et touches multimedia (comportement d'origine).
Linux   : xdg-open / playerctl / wpctl (ou pactl), sous Wayland comme X11. Si Jarvis tourne dans une distrobox (ou
un Flatpak), les commandes qui visent le bureau sont executees sur l'hote.
"""
import os
import shutil
import subprocess

WINDOWS = os.name == "nt"

# Utilitaires integres : premiere commande disponible (KDE, Cinnamon/Mint, GNOME, Flatpak).
UTILITAIRES_LINUX = {
    "calculatrice": [["gnome-calculator"], ["kcalc"], ["mate-calc"], ["galculator"],
                     ["flatpak", "run", "org.kde.kcalc"],
                     ["flatpak", "run", "org.gnome.Calculator"]],
    "bloc-notes": [["xed"], ["kwrite"], ["gnome-text-editor"], ["gedit"], ["mousepad"]],
    "explorateur": [["nemo"], ["dolphin"], ["nautilus"], ["thunar"], ["caja"]],
    "parametres": [["cinnamon-settings"], ["systemsettings"], ["gnome-control-center"]],
    "discord": [["discord"], ["flatpak", "run", "com.discordapp.Discord"]],
}


def session_wayland():
    """Vrai sous Wayland (KDE/GNOME recents), faux sous X11 (Linux Mint Cinnamon par defaut)."""
    if WINDOWS:
        return False
    if os.environ.get("WAYLAND_DISPLAY"):
        return True
    return os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"


def _dans_conteneur():
    return os.path.exists("/.flatpak-info") or os.path.exists("/run/.containerenv")


def commande_existe(nom):
    """La commande existe-t-elle (sur l'hote si Jarvis tourne dans un conteneur) ?"""
    if shutil.which(nom):
        return True
    if not _dans_conteneur():
        return False
    try:
        r = subprocess.run(sur_hote(["sh", "-c", f'command -v "{nom}"']),
                           capture_output=True, timeout=5)
        return r.returncode == 0
    except Exception:
        return False


def premiere_commande(candidats):
    """Premier argv dont l'executable existe (flatpak : l'appli doit etre installee)."""
    for argv in candidats:
        if argv[0] == "flatpak":
            if not commande_existe("flatpak"):
                continue
            r = subprocess.run(sur_hote(["flatpak", "info", argv[2]]), capture_output=True, timeout=5)
            if r.returncode == 0:
                return argv
        elif commande_existe(argv[0]):
            return argv
    return None


def utilitaire_linux(nom):
    """argv de l'utilitaire `nom` (calculatrice, bloc-notes...), ou None."""
    return premiere_commande(UTILITAIRES_LINUX.get(nom, []))


def sur_hote(argv):
    """Prefixe argv pour l'executer sur l'hote quand on est dans un conteneur."""
    if WINDOWS:
        return list(argv)
    if os.path.exists("/.flatpak-info"):
        return ["flatpak-spawn", "--host", *argv]
    if os.path.exists("/run/.containerenv") and shutil.which("distrobox-host-exec"):
        return ["distrobox-host-exec", *argv]
    return list(argv)


def lancer(argv):
    """Lance une commande de bureau en arriere-plan (sans shell, sans attendre).

    Linux : via `systemd-run --user`, l'app devient un service de la session
    graphique, independant de Jarvis. Sinon, lancee depuis une distrobox, elle
    meurt avec le relais distrobox-host-exec (constate avec Brave).
    """
    if not WINDOWS:
        argv = ["systemd-run", "--user", "--collect", "--quiet", *argv]
    subprocess.Popen(sur_hote(argv), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def ouvrir(cible):
    """Ouvre un fichier, une URL ou une URI (spotify:, steam://...)."""
    if WINDOWS:
        os.startfile(cible)  # noqa: S606 (pas de shell)
    else:
        lancer(["xdg-open", str(cible)])


# Navigateurs capables d'ouvrir une page en fenetre d'app (--app=URL) : paquets
# natifs (Mint/Ubuntu : .deb) puis Flatpak.
NAVIGATEURS_APP = ("com.brave.Browser", "com.google.Chrome", "org.chromium.Chromium")
NAVIGATEURS_APP_NATIFS = ("brave-browser", "google-chrome", "google-chrome-stable",
                          "chromium", "chromium-browser")


def ouvrir_fenetre_app(url):
    """Ouvre une page locale (HUD, cockpit) en fenetre dediee, sinon dans le navigateur."""
    if not WINDOWS:
        argv = premiere_commande([[n] for n in NAVIGATEURS_APP_NATIFS]
                                 + [["flatpak", "run", app] for app in NAVIGATEURS_APP])
        if argv:
            lancer([*argv, f"--app={url}"])
            return
        ouvrir(url)
        return
    import webbrowser
    webbrowser.open(url)


# ------------------------------------------------------------- media (Linux)

_PLAYERCTL = {
    "pause": "play-pause",
    "lecture": "play",
    "suivant": "next",
    "precedent": "previous",
}


def media_linux(action, crans=5):
    """Lecture/pause/pistes via MPRIS (playerctl), volume/muet via PipeWire (wpctl),
    ou PulseAudio (pactl) si wpctl est absent (anciennes Mint)."""
    sortie = "@DEFAULT_AUDIO_SINK@"
    if action in _PLAYERCTL:
        argv = ["playerctl", _PLAYERCTL[action]]
        if not shutil.which("playerctl"):
            argv = sur_hote(argv)
        r = subprocess.run(argv, capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or "aucun lecteur actif").strip())
        return
    if action not in ("muet", "monter", "baisser"):
        raise ValueError(f"action media inconnue : {action}")
    pourcent = 2 * max(1, int(crans))
    if commande_existe("wpctl"):
        if action == "muet":
            argv = ["wpctl", "set-mute", sortie, "toggle"]
        else:
            argv = ["wpctl", "set-volume", "-l", "1.0", sortie,
                    f"{pourcent}%{'+' if action == 'monter' else '-'}"]
    elif action == "muet":
        argv = ["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"]
    else:
        argv = ["pactl", "set-sink-volume", "@DEFAULT_SINK@",
                f"{'+' if action == 'monter' else '-'}{pourcent}%"]
    subprocess.run(sur_hote(argv), check=True, capture_output=True, timeout=5)
