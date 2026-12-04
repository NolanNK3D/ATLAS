"""Lancer un jeu Steam ou une application installee par son nom (Linux).

- Jeux : bibliotheque Steam lue dans steamapps/appmanifest_*.acf (toutes les
  bibliotheques de libraryfolders.vdf), outils Steam/Proton exclus. Lancement par
  steam://rungameid/<id>.
- Applications : raccourcis .desktop (menu du bureau, Flatpak, ~/.local/share/applications).
  Lancement par gtk-launch sur l'hote.

Utilise aussi par tools/apps.launch_app quand une app n'est pas dans config.yaml.
"""
import difflib
import re
from pathlib import Path

from core import plateforme
from core.registre import outil
from core.util import sans_accents

# Steam natif (.deb sur Mint, Bazzite) ou Flatpak.
_STEAMS = (Path.home() / ".local" / "share" / "Steam",
           Path.home() / ".steam" / "steam",
           Path.home() / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam")
STEAM = next((d for d in _STEAMS if (d / "steamapps").is_dir()), _STEAMS[0])
# Depuis la distrobox, le systeme de fichiers de l'hote est sous /run/host.
_DOSSIERS_APPS = [
    Path.home() / ".local" / "share" / "applications",
    Path.home() / ".local" / "share" / "flatpak" / "exports" / "share" / "applications",
]
for _racine in (Path("/"), Path("/run/host")):
    _DOSSIERS_APPS += [_racine / "var/lib/flatpak/exports/share/applications",
                       _racine / "usr/share/applications"]

# Outils Steam (runtimes, Proton, redistribuables) : pas des jeux.
_PAS_DES_JEUX = re.compile(r"proton|steam linux runtime|steamworks|redistributable|"
                           r"steamvr|soundtrack|dedicated server", re.I)


def _norm(texte):
    return re.sub(r"[^a-z0-9]+", " ", sans_accents(str(texte or "").lower())).strip()


def jeux_steam():
    """{nom: appid} des jeux installes."""
    bibliotheques = {STEAM}
    vdf = STEAM / "steamapps" / "libraryfolders.vdf"
    try:
        for chemin in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(errors="ignore")):
            bibliotheques.add(Path(chemin))
    except OSError:
        pass
    jeux = {}
    for biblio in bibliotheques:
        for acf in (biblio / "steamapps").glob("appmanifest_*.acf"):
            try:
                texte = acf.read_text(errors="ignore")
            except OSError:
                continue
            nom = re.search(r'"name"\s+"([^"]+)"', texte)
            appid = re.search(r'"appid"\s+"(\d+)"', texte)
            if nom and appid and not _PAS_DES_JEUX.search(nom.group(1)):
                jeux[nom.group(1)] = appid.group(1)
    return jeux


def applications():
    """{nom affiche: id .desktop} des applications visibles dans le menu."""
    apps, secondaires = {}, {}
    for dossier in _DOSSIERS_APPS:
        if not dossier.is_dir():
            continue
        for fichier in dossier.glob("*.desktop"):
            try:
                texte = fichier.read_text(errors="ignore")
            except OSError:
                continue
            entree = texte.split("[Desktop Entry]", 1)[-1].split("\n[", 1)[0]
            if re.search(r"^NoDisplay\s*=\s*true", entree, re.M | re.I):
                continue
            if not re.search(r"^Type\s*=\s*Application", entree, re.M):
                continue
            noms = re.findall(r"^Name(?:\[fr\])?\s*=\s*(.+)$", entree, re.M)
            for nom in noms:
                apps.setdefault(nom.strip(), fichier.stem)
            # Noms secondaires : description generique (« Calculatrice ») et mots-cles
            # (« vscode ») ; ils ne remplacent jamais un vrai nom d'application.
            for ligne in re.findall(r"^(?:GenericName|Keywords)(?:\[fr\])?\s*=\s*(.+)$",
                                    entree, re.M):
                for alias in ligne.split(";"):
                    if len(alias.strip()) >= 3:
                        secondaires.setdefault(alias.strip(), fichier.stem)
    for alias, ident in secondaires.items():
        apps.setdefault(alias, ident)
    return apps


_ALIAS = {"vs code": "visual studio code", "vscode": "visual studio code",
          "code": "visual studio code", "explorateur": "dolphin",
          "calculette": "calculatrice"}


def _meilleur(demande, candidats, seuil=0.8):
    """Nom le plus proche de `demande` parmi `candidats` (ou None)."""
    cible = _norm(demande)
    cible = _ALIAS.get(cible, cible)
    if not cible:
        return None
    normes = {_norm(c): c for c in candidats}
    if cible in normes:
        return normes[cible]
    contient = [c for n, c in normes.items() if cible in n.split() or (len(cible) >= 4 and cible in n)]
    if contient:
        return min(contient, key=len)
    proches = difflib.get_close_matches(cible, list(normes), n=1, cutoff=seuil)
    return normes[proches[0]] if proches else None


def trouver(nom):
    """('jeu', nom, appid) ou ('app', nom, desktop_id) ou None."""
    jeux = jeux_steam()
    jeu = _meilleur(nom, jeux)
    if jeu:
        return "jeu", jeu, jeux[jeu]
    apps = applications()
    app = _meilleur(nom, apps)
    if app:
        return "app", app, apps[app]
    # Dernier recours : nom deforme par la transcription (« rie des republiques »).
    from core.garde_fous import jeu_dans_phrase
    jeu = jeu_dans_phrase(nom, jeux)
    if jeu:
        return "jeu", jeu, jeux[jeu]
    return None


def lancer(nom):
    """Lance un jeu ou une application ; renvoie la phrase de resultat, ou None si inconnu."""
    trouve = trouver(nom)
    if trouve is None:
        return None
    genre, libelle, ident = trouve
    if genre == "jeu":
        plateforme.ouvrir(f"steam://rungameid/{ident}")
        return f"Je lance {libelle}. Bon jeu !"
    plateforme.lancer(["gtk-launch", ident])
    return f"{libelle} est lance."


@outil(
    nom="lancer_jeu",
    description="Lance un jeu Steam installe ou une application du PC par son nom "
                "(Descenders, Riders Republic, Brave, VS Code, Discord...). Le nom peut "
                "etre approximatif. Pour 'lance Descenders', 'ouvre Firefox'.",
    parametres={
        "type": "object",
        "properties": {"nom": {"type": "string", "description": "Nom du jeu ou de l'application."}},
        "required": ["nom"],
    },
)
def lancer_jeu(nom: str) -> str:
    try:
        resultat = lancer(nom)
    except Exception as e:
        return f"Impossible de lancer {nom} : {str(e)[:120]}"
    return resultat or (f"{nom} n'est pas installe sur ce PC : je ne trouve ni jeu ni "
                        "application a ce nom. Dis-le a l'utilisateur.")


@outil(
    nom="lister_jeux",
    description="Liste les jeux Steam installes. Pour 'quels jeux j'ai', 'a quoi je peux jouer'.",
)
def lister_jeux() -> str:
    jeux = sorted(jeux_steam())
    if not jeux:
        return "Je ne trouve aucun jeu Steam installe."
    return f"Tu as {len(jeux)} jeu(x) installe(s) : " + ", ".join(jeux) + "."


def _temps_steam():
    """{appid: (minutes, dernier_lancement)} lus dans userdata/*/config/localconfig.vdf."""
    temps = {}
    for vdf in (STEAM / "userdata").glob("*/config/localconfig.vdf"):
        try:
            texte = vdf.read_text(errors="ignore")
        except OSError:
            continue
        # Un bloc d'appli peut contenir des sous-blocs (« cloud »...) : on decoupe d'un
        # identifiant numerique au suivant plutot que d'accolade a accolade.
        reperes = list(re.finditer(r'\n\t+"(\d+)"\n\t+\{', texte))
        for i, m in enumerate(reperes):
            bloc = texte[m.end(): reperes[i + 1].start() if i + 1 < len(reperes) else None]
            minutes = re.search(r'"Playtime"\s+"(\d+)"', bloc)
            dernier = re.search(r'"LastPlayed"\s+"(\d+)"', bloc)
            if minutes and int(minutes.group(1)) >= temps.get(m.group(1), (0, 0))[0]:
                temps[m.group(1)] = (int(minutes.group(1)), int(dernier.group(1)) if dernier else 0)
    return temps


def _duree(minutes):
    heures, reste = divmod(int(minutes), 60)
    return f"{heures} h {reste:02d}" if heures else f"{reste} min"


@outil(
    nom="temps_de_jeu",
    description="Temps de jeu Steam : total d'un jeu et derniere partie, ou classement "
                "des jeux installes. Pour 'combien d'heures j'ai joue a Descenders', "
                "'a quoi j'ai le plus joue', 'quand ai-je joue a Far Cry pour la derniere fois'.",
    parametres={
        "type": "object",
        "properties": {"jeu": {"type": "string", "description": "Nom du jeu (vide = tous)."}},
    },
)
def temps_de_jeu(jeu: str = "") -> str:
    import datetime as dt
    jeux = jeux_steam()
    temps = _temps_steam()
    if not temps:
        return "Je ne trouve pas les statistiques de jeu de Steam sur ce PC."
    if jeu:
        nom = _meilleur(jeu, jeux)
        if nom is None:
            return f"Je ne trouve pas « {jeu} » dans tes jeux Steam installes."
        minutes, dernier = temps.get(jeux[nom], (0, 0))
        if not minutes:
            return f"Steam ne compte pas encore de temps de jeu sur {nom}."
        quand = dt.datetime.fromtimestamp(dernier).strftime("%d/%m/%Y") if dernier else "?"
        return f"{nom} : {_duree(minutes)} de jeu au total, derniere partie le {quand}."
    classes = sorted(((temps.get(appid, (0, 0))[0], nom) for nom, appid in jeux.items()),
                     reverse=True)
    lignes = [f"{nom} : {_duree(m)}" for m, nom in classes if m]
    if not lignes:
        return "Steam ne compte pas encore de temps de jeu sur tes jeux installes."
    return "Ton temps de jeu (jeux installes) : " + " ; ".join(lignes) + "."
