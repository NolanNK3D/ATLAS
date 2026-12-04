"""Telephone via KDE Connect (gratuit, reseau local) : faire sonner, envoyer un
message, un lien, un texte ou un fichier.

Prerequis : appli « KDE Connect » sur le telephone (App Store / Play Store), meme
Wi-Fi que le PC, telephone associe depuis Parametres KDE > KDE Connect.
Certaines fonctions (sonnerie...) dependent de ce que l'appli iPhone autorise.
"""
import subprocess

from core import plateforme
from core.registre import outil

_AIDE = ("Aucun telephone connecte a KDE Connect. Installe l'appli KDE Connect sur ton "
         "telephone, mets-le sur le meme Wi-Fi que le PC, puis associe-le dans "
         "Parametres systeme > KDE Connect.")


def _cli(*args, timeout=15):
    return subprocess.run(plateforme.sur_hote(["kdeconnect-cli", *args]),
                          capture_output=True, text=True, timeout=timeout)


def _appareil():
    """(id, nom) du premier telephone associe et joignable, ou None."""
    try:
        r = _cli("--list-available", "--id-name-only")
    except Exception:
        return None
    for ligne in r.stdout.splitlines():
        morceaux = ligne.strip().split(" ", 1)
        if len(morceaux[0]) >= 8:                # identifiant de l'appareil
            return morceaux[0], (morceaux[1] if len(morceaux) > 1 else "telephone")
    return None


def _envoyer(*args, ok="C'est fait."):
    appareil = _appareil()
    if appareil is None:
        return _AIDE
    ident, nom = appareil
    r = _cli("--device", ident, *args)
    if r.returncode != 0:
        return f"{nom} n'a pas accepte la demande ({(r.stderr or '').strip()[:100]})."
    return ok.format(nom=nom)


@outil(
    nom="sonner_telephone",
    description="Fait sonner le telephone pour le retrouver. Pour 'ou est mon telephone', "
                "'fais sonner mon telephone'.",
)
def sonner_telephone() -> str:
    return _envoyer("--ring", ok="Je fais sonner {nom}.")


@outil(
    nom="message_telephone",
    description="Envoie une petite notification sur le telephone (ex. un pense-bete).",
    parametres={"type": "object",
                "properties": {"texte": {"type": "string", "description": "Message court."}},
                "required": ["texte"]},
)
def message_telephone(texte: str) -> str:
    texte = " ".join(str(texte or "").split())[:300]
    if not texte:
        return "Quel message dois-je envoyer ?"
    return _envoyer("--ping-msg", texte, ok="Message envoye sur {nom}.")


@outil(
    nom="envoyer_au_telephone",
    description="Envoie au telephone un lien, un texte, ou un fichier de la derniere liste "
                "de fichiers affichee (numero). Pour 'envoie ce lien sur mon telephone', "
                "'envoie le fichier 2 sur mon telephone'.",
    parametres={
        "type": "object",
        "properties": {
            "lien_ou_texte": {"type": "string", "description": "URL ou texte a envoyer."},
            "numero_fichier": {"type": "integer", "description": "Numero du fichier (liste affichee)."},
        },
    },
)
def envoyer_au_telephone(lien_ou_texte: str = "", numero_fichier: int = 0) -> str:
    if numero_fichier:
        from tools import fichiers
        try:
            f = fichiers._DERNIERS[int(numero_fichier) - 1]
        except (IndexError, ValueError):
            return "Demande-moi d'abord de lister tes fichiers."
        return _envoyer("--share", str(f), ok=f"{f.name} envoye sur {{nom}}.")
    contenu = str(lien_ou_texte or "").strip()
    if not contenu:
        return "Que dois-je envoyer ?"
    if contenu.startswith(("http://", "https://")):
        return _envoyer("--share", contenu, ok="Lien envoye sur {nom}.")
    return _envoyer("--share-text", contenu[:2000], ok="Texte envoye sur {nom}.")
