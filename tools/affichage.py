"""Outils d'affichage : montrer un texte, des photos, fermer l'ecran du HUD."""
from core import ecran
from core.registre import outil


@outil(
    nom="afficher_a_l_ecran",
    description="Affiche un texte long a l'ecran (recette, liste, etapes, tableau, "
                "code, brouillon de texte) quand l'utilisateur demande de montrer, "
                "d'afficher ou d'ecrire quelque chose. Donne le contenu COMPLET ici ; "
                "a l'oral, resume en une phrase et dis que c'est affiche.",
    parametres={
        "type": "object",
        "properties": {
            "titre": {"type": "string", "description": "Titre court."},
            "contenu": {"type": "string",
                        "description": "Texte complet a afficher (retours a la ligne permis)."},
        },
        "required": ["titre", "contenu"],
    },
)
def afficher_a_l_ecran(titre: str, contenu: str) -> str:
    if not str(contenu or "").strip():
        return "Il n'y a rien a afficher."
    deja = ecran.courante() or {}
    if ecran.cree_ce_tour() and deja.get("type") != "texte":
        # Ex. chercher_images vient d'afficher une galerie : ne pas la remplacer.
        return (f"Rien a faire : {deja.get('type')} deja affiche(s) a l'ecran. "
                "Reponds simplement a l'utilisateur.")
    if not ecran.montrer("texte", titre=titre, contenu=contenu):
        return "L'ecran n'est pas disponible (HUD ferme)."
    return f"C'est affiche a l'ecran : {titre}."


@outil(
    nom="chercher_images",
    description="Cherche des photos ou images sur le web et les AFFICHE a l'ecran. "
                "Pour 'montre-moi une photo de...', 'cherche des images de...', "
                "'a quoi ressemble...'.",
    parametres={
        "type": "object",
        "properties": {
            "requete": {"type": "string", "description": "Ce qu'il faut chercher."},
            "nombre": {"type": "integer", "description": "Nombre d'images (8 par defaut, max 16)."},
        },
        "required": ["requete"],
    },
    lent=True,
    phrase_attente="Je cherche des images.",
)
def chercher_images(requete: str, nombre: int = 8) -> str:
    requete = str(requete or "").strip()
    if not requete:
        return "Que dois-je chercher ?"
    nombre = max(1, min(int(nombre or 8), 16))
    try:
        from ddgs import DDGS
        resultats = list(DDGS().images(requete, region="fr-fr", safesearch="moderate",
                                       max_results=nombre))
    except Exception as e:
        return f"Recherche d'images impossible : {str(e)[:120]}"
    images = [{"image": r.get("image"), "miniature": r.get("thumbnail"),
               "titre": r.get("title"), "lien": r.get("url")} for r in resultats]
    if not images:
        return f"Je n'ai trouve aucune image pour « {requete} »."
    if not ecran.montrer("images", titre=requete, images=images):
        return "J'ai trouve des images mais l'ecran n'est pas disponible (HUD ferme)."
    return f"J'affiche {len(images)} images de « {requete} » a l'ecran."


@outil(
    nom="fermer_ecran",
    description="Ferme l'ecran graphique (photos, mail ou texte affiche). Pour "
                "'ferme l'ecran', 'enleve ca', 'cache l'image'.",
)
def fermer_ecran() -> str:
    ecran.fermer()
    return "Ecran ferme."


@outil(
    nom="modifier_ecran",
    description="Modifie le texte actuellement affiche a l'ecran (recette, liste, "
                "note...) selon la demande : 'pour 6 personnes', 'ajoute...', 'enleve...', "
                "'traduis-le'. Donne le contenu COMPLET mis a jour, pas seulement le changement.",
    parametres={
        "type": "object",
        "properties": {
            "contenu": {"type": "string", "description": "Nouveau contenu complet."},
            "titre": {"type": "string", "description": "Nouveau titre (facultatif)."},
        },
        "required": ["contenu"],
    },
)
def modifier_ecran(contenu: str, titre: str = "") -> str:
    c = ecran.courante()
    if not c:
        return "Rien n'est affiche a l'ecran."
    if c.get("type") == "mail":
        return "C'est un mail : utilise modifier_brouillon."
    if c.get("type") != "texte":
        return "Ce qui est affiche ne se modifie pas ainsi (images ou liste)."
    if not str(contenu or "").strip():
        return "Il me faut le nouveau contenu."
    ecran.montrer("texte", titre=titre or c.get("titre"), contenu=contenu)
    return "C'est mis a jour a l'ecran."


def _element(numero, cle):
    c = ecran.courante() or {}
    elements = c.get(cle) or []
    try:
        n = int(numero)
    except (TypeError, ValueError):
        return None, len(elements)
    return (elements[n - 1] if 1 <= n <= len(elements) else None), len(elements)


@outil(
    nom="agrandir_image",
    description="Agrandit une des images affichees, par son numero (1 = la premiere, "
                "en lisant de gauche a droite). Pour 'montre la troisieme en grand', "
                "'agrandis la deuxieme'. numero 0 = revenir a la galerie.",
    parametres={
        "type": "object",
        "properties": {"numero": {"type": "integer", "description": "Numero de l'image."}},
        "required": ["numero"],
    },
)
def agrandir_image(numero: int) -> str:
    if (ecran.courante() or {}).get("type") != "images":
        return "Aucune galerie d'images n'est affichee."
    if int(numero or 0) == 0:
        ecran.evenement({"t": "agrandir", "index": -1})
        return "Retour a la galerie."
    image, total = _element(numero, "images")
    if image is None:
        return f"Il n'y a que {total} images."
    ecran.evenement({"t": "agrandir", "index": int(numero) - 1})
    return f"Image {numero} agrandie : {image.get('titre') or 'sans titre'}."


@outil(
    nom="ouvrir_lien",
    description="Ouvre dans le navigateur un resultat de recherche affiche a l'ecran "
                "(ou la page source d'une image), par son numero.",
    parametres={
        "type": "object",
        "properties": {"numero": {"type": "integer", "description": "Numero du resultat."}},
        "required": ["numero"],
    },
)
def ouvrir_lien(numero: int) -> str:
    c = ecran.courante() or {}
    cle = {"web": "resultats", "images": "images"}.get(c.get("type"))
    if not cle:
        return "Aucun lien n'est affiche a l'ecran."
    element, total = _element(numero, cle)
    if element is None or not element.get("lien"):
        return f"Je n'ai pas de lien numero {numero} (il y en a {total})."
    from core import plateforme
    plateforme.ouvrir(element["lien"])
    return f"J'ouvre {element.get('titre') or element['lien']}."
