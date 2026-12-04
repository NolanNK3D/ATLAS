"""Presse-papiers du bureau : lire ce que l'utilisateur a copie, y ecrire.

Wayland : wl-paste / wl-copy. X11 (Linux Mint Cinnamon) : xclip, sinon xsel.
Windows : PowerShell Get-Clipboard / clip. Le texte lu est renvoye au
modele, qui peut alors le resumer, le traduire, le corriger...
"""
import subprocess

from core import plateforme
from core.registre import outil

_MAX = 6000


def _commande(ecrire):
    """argv pour lire (ecrire=False) ou ecrire le presse-papiers selon la session."""
    if plateforme.WINDOWS:
        return (["clip"] if ecrire else
                ["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"])
    if plateforme.session_wayland():
        return ["wl-copy"] if ecrire else ["wl-paste", "--no-newline", "--type", "text/plain"]
    if plateforme.commande_existe("xclip") or not plateforme.commande_existe("xsel"):
        return (["xclip", "-selection", "clipboard", "-in"] if ecrire else
                ["xclip", "-selection", "clipboard", "-out", "-target", "UTF8_STRING"])
    return ["xsel", "--clipboard", "--input"] if ecrire else ["xsel", "--clipboard", "--output"]


@outil(
    nom="lire_presse_papiers",
    description="Lit le texte que l'utilisateur a copie (presse-papiers). A utiliser pour "
                "'resume ce que j'ai copie', 'traduis ce que j'ai copie', 'corrige le texte "
                "copie', 'c'est quoi ce que j'ai copie'.",
)
def lire_presse_papiers() -> str:
    try:
        r = subprocess.run(plateforme.sur_hote(_commande(False)),
                           capture_output=True, timeout=10)
    except Exception as e:
        return f"Presse-papiers inaccessible : {str(e)[:100]}"
    texte = r.stdout.decode("utf-8", "replace").strip()
    if r.returncode != 0 or not texte:
        return "Le presse-papiers ne contient pas de texte."
    coupe = " [...] (texte coupe)" if len(texte) > _MAX else ""
    return f"Texte copie par l'utilisateur ({len(texte)} caracteres) :\n{texte[:_MAX]}{coupe}"


@outil(
    nom="copier_dans_presse_papiers",
    description="Met un texte dans le presse-papiers pour que l'utilisateur puisse le coller "
                "(Ctrl+V). Pour 'copie-moi ca', 'mets-le dans le presse-papiers'.",
    parametres={
        "type": "object",
        "properties": {"texte": {"type": "string", "description": "Texte a copier."}},
        "required": ["texte"],
    },
)
def copier_dans_presse_papiers(texte: str) -> str:
    texte = str(texte or "")
    if not texte.strip():
        return "Rien a copier."
    try:
        r = subprocess.run(plateforme.sur_hote(_commande(True)), input=texte.encode("utf-8"),
                           capture_output=True, timeout=10)
    except Exception as e:
        return f"Presse-papiers inaccessible : {str(e)[:100]}"
    return "C'est copie, tu peux le coller." if r.returncode == 0 else "Je n'ai pas pu copier."
