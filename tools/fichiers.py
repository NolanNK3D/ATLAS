"""Fichiers du PC : chercher, lister les recents, ouvrir, ranger les Telechargements.

Garde-fous : uniquement sous le dossier personnel, dossiers caches ignores,
AUCUNE suppression. Le rangement deplace (avec confirmation vocale) et garde un
journal qui permet de tout remettre en place (annuler_rangement).
"""
import datetime as dt
import json
import re
import shutil
import time
from pathlib import Path

from core import ecran, plateforme
from core.registre import outil
from core.util import sans_accents

MAISON = Path.home()
JOURNAL_RANGEMENT = MAISON / ".cache" / "atlas" / "dernier-rangement.json"
_IGNORES = {".venv", "node_modules", "__pycache__", ".git", "site-packages", "Steam",
            ".cache", ".local", ".var", "steamapps"}
_MAX_FICHIERS_PARCOURUS = 60000

# Derniere liste affichee (pour « ouvre le 2 »).
_DERNIERS = []


def _dossiers_utilisateur():
    """{cle: Path} des dossiers XDG (Bureau, Documents, Telechargements...)."""
    dossiers = {}
    try:
        texte = (MAISON / ".config" / "user-dirs.dirs").read_text(encoding="utf-8")
        for cle, chemin in re.findall(r'^XDG_(\w+)_DIR="([^"]+)"', texte, re.M):
            dossiers[cle.lower()] = Path(chemin.replace("$HOME", str(MAISON)))
    except OSError:
        pass
    for cle, nom in (("desktop", "Bureau"), ("documents", "Documents"),
                     ("download", "Téléchargements"), ("pictures", "Images"),
                     ("videos", "Vidéos"), ("music", "Musique")):
        dossiers.setdefault(cle, MAISON / nom)
    return {k: v for k, v in dossiers.items() if v.is_dir()}


_SYNONYMES = {
    "telechargements": "download", "telechargement": "download", "downloads": "download",
    "bureau": "desktop", "documents": "documents", "images": "pictures", "photos": "pictures",
    "videos": "videos", "video": "videos", "musique": "music", "musiques": "music",
}


def _dossier(nom):
    """Dossier XDG designe par son nom courant, ou tout le dossier personnel."""
    if not nom:
        return None
    cle = _SYNONYMES.get(sans_accents(nom).strip().lower(), sans_accents(nom).strip().lower())
    return _dossiers_utilisateur().get(cle)


def _sous_maison(chemin):
    try:
        Path(chemin).resolve().relative_to(MAISON.resolve())
        return True
    except ValueError:
        return False


def _parcourir(racines):
    vus = 0
    for racine in racines:
        pile = [racine]
        while pile:
            dossier = pile.pop()
            try:
                entrees = list(dossier.iterdir())
            except OSError:
                continue
            for e in entrees:
                if e.name.startswith(".") or e.name in _IGNORES:
                    continue
                vus += 1
                if vus > _MAX_FICHIERS_PARCOURUS:
                    return
                if e.is_dir() and not e.is_symlink():
                    pile.append(e)
                elif e.is_file():
                    yield e


def _quand(t):
    jours = (time.time() - t) / 86400
    if jours < 1:
        return "aujourd'hui"
    if jours < 2:
        return "hier"
    return dt.datetime.fromtimestamp(t).strftime("%d/%m/%Y")


def _afficher(titre, fichiers):
    _DERNIERS[:] = fichiers
    lignes = [f"{i}. {f.name} — {str(f.parent).replace(str(MAISON), '~')} ({_quand(f.stat().st_mtime)})"
              for i, f in enumerate(fichiers, 1)]
    ecran.montrer("texte", titre=titre, contenu="\n".join(lignes))
    resume = "; ".join(f"{i}. {f.name} ({_quand(f.stat().st_mtime)})" for i, f in enumerate(fichiers[:8], 1))
    return (f"{len(fichiers)} fichier(s), affiches a l'ecran et numerotes : {resume}. "
            "Pour en ouvrir un : ouvrir_fichier avec son numero.")


@outil(
    nom="chercher_fichiers",
    description="Cherche des fichiers du PC par leur NOM (pas leur contenu) dans les "
                "dossiers personnels, les plus recents d'abord, et les affiche a l'ecran. "
                "Pour 'trouve mon fichier devis', 'ou est la facture Decathlon'.",
    parametres={
        "type": "object",
        "properties": {
            "requete": {"type": "string", "description": "Mots du nom de fichier."},
            "dossier": {"type": "string",
                        "description": "Facultatif : telechargements, documents, bureau, images, videos, musique."},
        },
        "required": ["requete"],
    },
    lent=True,
    phrase_attente="Je cherche dans tes fichiers.",
)
def chercher_fichiers(requete: str, dossier: str = "") -> str:
    mots = sans_accents(str(requete or "")).lower().split()
    if not mots:
        return "Quel fichier dois-je chercher ?"
    racines = [_dossier(dossier)] if _dossier(dossier) else list(_dossiers_utilisateur().values()) or [MAISON]
    trouves = [f for f in _parcourir(racines)
               if all(m in sans_accents(f.name).lower() for m in mots)]
    if not trouves:
        return f"Aucun fichier dont le nom contient « {requete} »."
    trouves.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return _afficher(f"Fichiers « {requete} »", trouves[:15])


@outil(
    nom="fichiers_recents",
    description="Liste les fichiers les plus recents d'un dossier (Telechargements par "
                "defaut) et les affiche a l'ecran. Pour 'mes derniers telechargements', "
                "'le dernier PDF que j'ai telecharge'.",
    parametres={
        "type": "object",
        "properties": {
            "dossier": {"type": "string", "description": "telechargements (defaut), documents, bureau, images..."},
            "extension": {"type": "string", "description": "Facultatif : pdf, jpg, mp4..."},
            "nombre": {"type": "integer", "description": "Combien (10 par defaut)."},
        },
    },
)
def fichiers_recents(dossier: str = "telechargements", extension: str = "", nombre: int = 10) -> str:
    racine = _dossier(dossier or "telechargements")
    if racine is None:
        return f"Je ne connais pas le dossier {dossier}."
    ext = "." + extension.lower().lstrip(".") if extension else ""
    fichiers = [f for f in _parcourir([racine]) if not ext or f.suffix.lower() == ext]
    if not fichiers:
        return "Aucun fichier trouve."
    fichiers.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return _afficher(f"Recents — {racine.name}", fichiers[:max(1, min(int(nombre or 10), 20))])


@outil(
    nom="ouvrir_fichier",
    description="Ouvre un fichier de la derniere liste affichee (par son numero) avec "
                "l'application par defaut.",
    parametres={
        "type": "object",
        "properties": {"numero": {"type": "integer", "description": "Numero dans la liste."}},
        "required": ["numero"],
    },
)
def ouvrir_fichier(numero: int) -> str:
    try:
        f = _DERNIERS[int(numero) - 1]
    except (IndexError, ValueError, TypeError):
        return "Demande-moi d'abord de chercher ou lister des fichiers."
    if not f.exists() or not _sous_maison(f):
        return "Ce fichier n'est plus disponible."
    plateforme.ouvrir(str(f))
    return f"J'ouvre {f.name}."


# --------------------------------------------------------- rangement des telechargements

_CLASSES = {
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".svg", ".bmp", ".avif"},
    "Vidéos": {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"},
    "Audio": {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac"},
    "Documents": {".pdf", ".doc", ".docx", ".odt", ".txt", ".md", ".xls", ".xlsx", ".ods",
                  ".ppt", ".pptx", ".odp", ".csv", ".epub"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".xz", ".bz2", ".zst"},
    "Installeurs": {".appimage", ".deb", ".rpm", ".flatpakref", ".exe", ".msi", ".iso"},
}


def _plan_rangement():
    racine = _dossier("telechargements")
    if racine is None:
        return None, []
    plan = []
    for f in racine.iterdir():
        if not f.is_file() or f.name.startswith(".") or f.suffix in (".part", ".crdownload"):
            continue
        for classe, exts in _CLASSES.items():
            if f.suffix.lower() in exts:
                plan.append((f, racine / classe / f.name))
                break
    return racine, plan


def _annonce_rangement(_args):
    _, plan = _plan_rangement()
    return (f"Je vais ranger {len(plan)} fichier(s) de tes Telechargements dans des "
            "sous-dossiers (Images, Documents, Videos...). Rien n'est supprime, et je peux annuler.")


@outil(
    nom="ranger_telechargements",
    description="Range les fichiers du dossier Telechargements dans des sous-dossiers par "
                "type (Images, Documents, Videos, Audio, Archives, Installeurs). Ne "
                "supprime rien. Pour 'range mes telechargements'.",
    confirmation=True,
    annonce=_annonce_rangement,
)
def ranger_telechargements() -> str:
    racine, plan = _plan_rangement()
    if racine is None:
        return "Je ne trouve pas ton dossier Telechargements."
    if not plan:
        return "Rien a ranger : tes Telechargements sont deja propres."
    faits = []
    for source, cible in plan:
        cible.parent.mkdir(exist_ok=True)
        if cible.exists():                      # jamais d'ecrasement
            cible = cible.with_name(f"{cible.stem} ({int(time.time())}){cible.suffix}")
        shutil.move(str(source), str(cible))
        faits.append([str(source), str(cible)])
    JOURNAL_RANGEMENT.parent.mkdir(parents=True, exist_ok=True)
    JOURNAL_RANGEMENT.write_text(json.dumps(faits, ensure_ascii=False, indent=1), encoding="utf-8")
    par_classe = {}
    for _, cible in faits:
        par_classe[Path(cible).parent.name] = par_classe.get(Path(cible).parent.name, 0) + 1
    detail = ", ".join(f"{n} dans {c}" for c, n in sorted(par_classe.items()))
    return f"C'est range : {detail}. Dis « annule le rangement » pour tout remettre."


@outil(
    nom="annuler_rangement",
    description="Remet a leur place les fichiers deplaces par le dernier rangement des "
                "Telechargements.",
)
def annuler_rangement() -> str:
    try:
        faits = json.loads(JOURNAL_RANGEMENT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "Je n'ai aucun rangement a annuler."
    remis = 0
    for source, cible in faits:
        if Path(cible).exists() and not Path(source).exists():
            shutil.move(cible, source)
            remis += 1
    JOURNAL_RANGEMENT.unlink(missing_ok=True)
    return f"{remis} fichier(s) remis a leur place."
