"""Fil de la conversation : quand repartir de zero, et quoi garder des tours passes.

Le petit modele local se laisse entrainer par l'historique : apres « lis mes mails »,
une question sur la meteo ressortait encore les mails. Regles (sans appel au modele,
donc sans latence) :
  - plus de ``oubli_s`` secondes depuis le dernier echange : nouvelle conversation ;
  - la phrase reprend la precedente (« et le deuxieme ? », « resume-la », « pourquoi ? »,
    « cette idee »...) : on garde le fil ;
  - sinon, si le domaine change (mails -> meteo, question libre -> musique...) :
    nouvelle conversation.
Des tours passes, on ne garde que les phrases (question / reponse finale) : les
appels d'outils et leurs resultats bruts (listes de mails, pages web) restent dans
le tour qui les a produits.
"""
import re

from core.routage_intentions import modules_pour_phrase
from core.util import sans_accents

# Debuts de phrase qui enchainent sur la precedente.
_DEBUTS_SUITE = ("et ", "mais ", "ou ", "alors ", "du coup", "pourquoi", "comment ca",
                 "oui", "non", "ok", "d accord", "vas y", "continue", "encore", "plutot",
                 "sinon", "pareil", "ensuite", "puis ", "aussi")
# Mots qui renvoient a ce qui vient d'etre dit.
_MOTS_SUITE = {
    "ca", "cela", "ceci", "celui", "celle", "ceux", "celles", "lequel", "laquelle",
    "lesquels", "lesquelles", "cet", "cette", "ces", "premier", "premiere",
    "deuxieme", "second", "seconde", "troisieme", "quatrieme", "cinquieme", "dernier",
    "derniere", "suivant", "suivante", "precedent", "precedente", "aussi", "encore",
    "plutot", "pareil", "dessus", "dedans", "lui", "leur", "eux", "detail", "details",
    "developpe", "precise", "reformule", "resume", "traduis", "repete", "autrement", "plus", "moins", "mieux", "pourquoi", "numero",
}
# Imperatif + pronom : « resume-le », « lis-la », « envoie-les », « dis-moi en plus ».
_IMPERATIF_PRONOM = re.compile(r"\b\w+-(le|la|les|lui|leur|en|y)\b")
# Outils transverses ajoutes a tous les domaines : ils ne disent rien du sujet.
_TRANSVERSES = {"reponses"}


def _normaliser(phrase):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sans_accents(str(phrase or "").lower())).split())


def enchaine(phrase):
    """Vrai si la phrase reprend visiblement la precedente."""
    brut = str(phrase or "").lower()
    if _IMPERATIF_PRONOM.search(brut):
        return True
    n = _normaliser(phrase)
    if not n:
        return False
    if any(n == d.strip() or n.startswith(d) for d in _DEBUTS_SUITE):
        return True
    mots = n.split()
    # « ce », « il », « elle » sont exclus : « qu'est-ce que », « fait-il » sont partout.
    return bool(set(mots) & _MOTS_SUITE) or (len(mots) <= 2 and not _domaine(phrase))


def _domaine(phrase):
    m = modules_pour_phrase(phrase)
    return None if m is None else (set(m) - _TRANSVERSES)


# Reponse breve faite de details : heure, date, nombre (« de 18h a 21h », « jeudi »).
_DETAILS = re.compile(r"\d|\b(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|demain|"
                      r"aujourd hui|apres demain|midi|minuit|janvier|fevrier|mars|avril|mai|"
                      r"juin|juillet|aout|septembre|octobre|novembre|decembre)\b")


def nouveau_sujet(question, precedente, ecart_s, oubli_s=180, question_posee=False):
    """Vrai s'il faut repartir d'un historique vide avant de traiter ``question``.

    question_posee : la derniere reponse d'ATLAS etait une question (« a quelle heure ? »).
    """
    if not precedente:
        return False
    if ecart_s is not None and ecart_s > oubli_s:
        return True
    if enchaine(question):
        return False
    avant, apres = _domaine(precedente), _domaine(question)
    n = _normaliser(question)
    if not apres and (question_posee or (len(n.split()) <= 12 and _DETAILS.search(n))):
        # Reponse a la question d'ATLAS, ou precision (heure, date) : meme sujet.
        return False
    if not avant and not apres:
        # Deux questions « libres » (ni action ni domaine connu) : discussion suivie.
        return False
    return not (avant and apres and (avant & apres))


def question_posee(historique):
    """Vrai si la derniere reponse d'ATLAS pose une question (souvent au milieu :
    « Quel evenement et quand ? Je te demanderai l'heure aussi. »)."""
    for m in reversed(historique):
        if m.get("role") == "assistant" and isinstance(m.get("content"), str):
            return "?" in m["content"]
    return False


def derniere_question(historique):
    for m in reversed(historique):
        if m.get("role") == "user" and isinstance(m.get("content"), str):
            return m["content"]
    return ""


def compacter(historique):
    """Ne garde des tours passes que les phrases (sans appels ni resultats d'outils)."""
    historique[:] = [m for m in historique if isinstance(m.get("content"), str)
                     and (m.get("role") == "user" or m.get("content"))]
