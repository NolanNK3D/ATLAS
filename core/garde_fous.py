"""Garde-fous qui ne dependent pas de la bonne volonte du petit modele local.

Constats de tests (conversation reelle + banc de 41 tours) : le modele
annoncait « c'est ajoute / annule » sans appeler d'outil, inventait une heure, se
trompait de jour (« demain » -> aujourd'hui, « apres-demain » -> vendredi) et
decoupait « le 3 et le 4 » en deux ajouts (deux confirmations).
"""
import logging
import re

from core.util import sans_accents

LOG = logging.getLogger("jarvis")

# « J'ai ajoute », « c'est note », « rendez-vous annule »... sans outil = mensonge.
ANNONCE_ACTION = re.compile(
    r"\b(c['’]est (fait|not[ée]|ajout[ée]|programm[ée]|lanc[ée]|enregistr[ée])|"
    r"j['’]ai (bien )?(ajout|annul|supprim|not|programm|lanc|mis|cr[ée][ée]|enregistr|archiv|"
    r"envoy|planifi|r[ée]gl|pris en compte)|"
    r"(est|sont) (bien )?(ajout|annul|supprim|programm|not|enregistr|archiv|planifi)|"
    r"\b(ajout|annul|supprim|programm|archiv|planifi)[ée]e?s?\b)", re.IGNORECASE)

# Le modele du mode jeu recopie parfois l'ordre au lieu d'appeler l'outil :
# « Mets le mail 3 a la corbeille. », « Sors-moi une idee. », « Note cette idee : ... ».
ORDRE_RECOPIE = re.compile(
    r"^\s*(mets|sors|note|ajoute|lance|supprime|archive|cherche|lis|donne|cree|annule|"
    r"rappelle|programme|envoie|ouvre|joue)(-moi|-la|-le|-les)?\b", re.IGNORECASE)


def action_pretendue(texte):
    """Vrai si la reponse annonce ou recopie une action (a verifier : aucun outil appele)."""
    return bool(ANNONCE_ACTION.search(texte or "") or ORDRE_RECOPIE.match(texte or ""))


# Une heure dite par l'utilisateur (sinon create_event est refuse : il l'inventait).
HEURE_DITE = re.compile(r"\b\d{1,2}\s*h(\s*\d{2})?\b|\b\d{1,2}\s*heures?\b|\b\d{1,2}[:.]\d{2}\b|\bmidi\b|"
                        r"\bminuit\b|\btoute la journ[ée]e\b", re.IGNORECASE)

JOURS_RELATIFS = ("apres demain", "demain", "aujourd hui", "lundi", "mardi", "mercredi",
                  "jeudi", "vendredi", "samedi", "dimanche")
DATE_EXPLICITE = re.compile(r"\b\d{1,2}(er)?\s+(janvier|fevrier|mars|avril|mai|juin|juillet|"
                            r"aout|septembre|octobre|novembre|decembre)\b|\ble\s+\d{1,2}(er)?\b|"
                            r"\b\d{1,2}/\d{1,2}\b")


def jour_dit(texte):
    """Le seul jour relatif dit par l'utilisateur (« demain », « jeudi »...), sous la
    forme comprise par les outils ; None s'il n'y en a pas, plusieurs, ou une date
    chiffree (« le 3 », « 4 octobre » : le modele les convertit bien)."""
    n = " ".join(re.sub(r"[^a-z0-9/]+", " ", sans_accents(str(texte).lower())).split())
    if DATE_EXPLICITE.search(n) or "semaine" in n or "week end" in n:
        return None
    trouves = [mot for mot in JOURS_RELATIFS if re.search(rf"\b{mot}\b", n)]
    if "apres demain" in trouves and "demain" in trouves:
        trouves.remove("demain")
    if len(trouves) != 1:
        return None
    return trouves[0].replace("apres demain", "apres-demain").replace("aujourd hui", "aujourd'hui")


def _remplacer(arguments, champ, mot):
    if mot and sans_accents(str(arguments.get(champ, "")).lower()).replace(" ", "-") != mot:
        LOG.info("%s : %r remplace par %r (dit par l'utilisateur)", champ,
                 arguments.get(champ), mot)
        return {**arguments, champ: mot}
    return arguments


def corriger_date_evenement(arguments, texte):
    """Le modele calcule mal « demain » / « jeudi » (il a mis aujourd'hui) : le jour dit
    sur le sujet en cours fait foi (tools/agenda.py:_combiner le convertit)."""
    if arguments.get("autres_dates"):
        return arguments
    return _remplacer(arguments, "date", jour_dit(texte))


# Outils dont un champ porte le jour demande : corrige d'apres la phrase de l'utilisateur.
CHAMP_JOUR = {"get_events": "periode", "delete_event": "periode", "meteo": "jour"}


def corriger_jour(arguments, champ, question):
    """« Et apres-demain ? » rendu en periode « vendredi » (faux) : le jour dit fait foi."""
    return _remplacer(arguments, champ, jour_dit(question))


def regrouper_creations(blocs):
    """« le 3 et le 4 de 18h a 21h » rendu en deux create_event : un seul appel (une
    seule confirmation) avec autres_dates."""
    sortie, vus = [], {}
    for b in blocs:
        if getattr(b, "type", None) == "tool_use" and b.name == "create_event":
            a = b.input or {}
            cle = (a.get("titre"), a.get("heure"), a.get("heure_fin"), a.get("duree_minutes"))
            if cle in vus:
                premier = vus[cle].input
                premier["autres_dates"] = list(premier.get("autres_dates") or []) + \
                    [a.get("date")] + list(a.get("autres_dates") or [])
                continue
            vus[cle] = b
        sortie.append(b)
    return sortie


# --------------------------------------------------------------- transcription

# Whisper entend « Mais le troisieme mail » pour « Mets le troisieme mail ».
_MAIS_POUR_METS = re.compile(r"^mais\s+(le|la|les|l'|un|une|du|des|moi|nous|ca|ça|pause|"
                             r"de la|en)\b", re.IGNORECASE)
# Mots mal transcrits par Whisper (vus en test).
_CORRECTIONS = (
    # « descendez » est un vrai mot : corrige seulement apres un verbe de jeu.
    (re.compile(r"\b(jou[ée]s?|jouais|jouer|lance|lancer|ouvre|sur)( a| à)? descendez\b",
                re.IGNORECASE), lambda m: f"{m.group(1)}{m.group(2) or ''} Descenders"),
    # Vu en vrai (2026-10-02) : « Fais le point » -> « Fais le poing ! », « c'est le pont »,
    # puis le modele calculait (4.1, 100 * 100).
    # « faire le pont » (jour de conge) existe : « pont » n'est corrige que dans l'ordre
    # seul (« Fais le pont ! »), « poing » toujours.
    (re.compile(r"\b(fais|fait|faire)([- ]moi)? le poin[g]?\b", re.IGNORECASE),
     lambda m: f"{m.group(1)}{m.group(2) or ''} le point"),
    (re.compile(r"^(fais|fait)([- ]moi)? le pont\s*([.!?]*)$", re.IGNORECASE),
     lambda m: f"{m.group(1)}{m.group(2) or ''} le point{m.group(3)}"),
    (re.compile(r"\banul(e|er|es)\b", re.IGNORECASE), r"annul\1"),
    (re.compile(r"\bouvres? (?:les )?braves?\b", re.IGNORECASE), "Ouvre Brave"),
    (re.compile(r"\bfar crysis\b", re.IGNORECASE), "Far Cry"),
    # « Lance Riders Republic » colle : « Lancerie des republiques », « L'Anse-Ride Republic ».
    (re.compile(r"\b(?:lan[cs]e?rie?s?|l'anse[- ]rid[ée]e?) (?:des? )?r[ée]publi(?:c|que)s?\b",
                re.IGNORECASE), "Lance Riders Republic"),
    (re.compile(r"\bnuit haine\b|\bn huit n\b", re.IGNORECASE), "n8n"),
)


def corriger_transcription(texte):
    """Corrige les erreurs de Whisper les plus frequentes sur les commandes vocales."""
    t = _MAIS_POUR_METS.sub(lambda m: "Mets " + m.group(1), str(texte or "").strip(), count=1)
    for motif, remplacement in _CORRECTIONS:
        t = motif.sub(remplacement, t)
    return t


def nom_outil_proche(nom, noms):
    """« cherche_web » (vu au banc) -> « chercher_web » : nom d'outil mal orthographie
    par le modele. Seulement si un seul nom est tres proche."""
    import difflib
    proches = difflib.get_close_matches(str(nom or ""), list(noms), n=2, cutoff=0.85)
    if len(proches) == 1 or (len(proches) == 2 and
                             difflib.SequenceMatcher(None, nom, proches[0]).ratio() >
                             difflib.SequenceMatcher(None, nom, proches[1]).ratio() + 0.05):
        return proches[0]
    return None


# ---------------------------------------------------------------- noms de jeux

def _plat(texte):
    return re.sub(r"[^a-z0-9]", "", sans_accents(str(texte).lower()))


def jeu_dans_phrase(phrase, noms, seuil=0.65, marge=0.15):
    """Jeu installe dont le nom ressemble le plus a un morceau de la phrase, ou None.

    Whisper ecrit « Lancerie des republiques » pour « Lance Riders Republic » et le
    modele en deduisait... Descenders. On compare la phrase (sans espaces, par fenetres
    de mots) a chaque nom ; il faut un score net ET une avance sur le deuxieme."""
    import difflib
    mots = re.sub(r"[^a-z0-9 ]", " ", sans_accents(str(phrase).lower())).split()
    scores = []
    for nom in noms:
        cible, n = _plat(nom), len(str(nom).split())
        meilleur = 0.0
        for debut in range(len(mots)):
            for longueur in {max(1, n - 1), n, n + 1}:
                fenetre = "".join(mots[debut:debut + longueur])
                if fenetre:
                    meilleur = max(meilleur, difflib.SequenceMatcher(None, fenetre, cible).ratio())
        scores.append((meilleur, nom))
    scores.sort(reverse=True)
    if not scores or scores[0][0] < seuil:
        return None
    if len(scores) > 1 and scores[0][0] - scores[1][0] < marge:
        return None
    return scores[0][1]
