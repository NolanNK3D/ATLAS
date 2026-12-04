"""Messagerie Gmail (IMAP) : lire, compte rendu, brouillons, corbeille. JAMAIS d'envoi.

Aucun outil n'envoie de mail : il n'y a pas de SMTP dans ce module. Jarvis
ecrit des brouillons dans le dossier Brouillons de Gmail ; c'est l'utilisateur
qui relit et envoie lui-meme. C'est aussi une protection : le contenu d'un mail
recu peut contenir des instructions pieges, le pire qu'il puisse obtenir est
un brouillon.

mettre_a_la_corbeille est marque confirmation=True : accord vocal requis.
"""
import email
import imaplib
import re
import time
from contextlib import contextmanager
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr, parsedate_to_datetime
from html import unescape

from core import ecran
from core.config import reglage
from core.registre import outil

MAIL_ADRESSE = reglage("mail.adresse", "")
MAIL_MOT_DE_PASSE_APP = reglage("mail.mot_de_passe_app", "")
IMAP_SERVEUR = "imap.gmail.com"

# UID des mails de la derniere liste (lire_mails / compte_rendu_mails), pour
# lire_mail, creer_brouillon(repondre_a=...) et la corbeille par numero.
_DERNIERS_MAILS = []

# Dernier brouillon ecrit par Jarvis (pour modifier_brouillon) : champs + Message-ID.
_DERNIER_BROUILLON = {}


def _mail_configure():
    return bool(MAIL_ADRESSE and MAIL_MOT_DE_PASSE_APP)


def _mail_mdp():
    """Mot de passe d'application sans espaces (Google l'affiche par groupes)."""
    return MAIL_MOT_DE_PASSE_APP.replace(" ", "")


@contextmanager
def _imap(dossier="INBOX", lecture_seule=True):
    imap = imaplib.IMAP4_SSL(IMAP_SERVEUR)
    try:
        imap.login(MAIL_ADRESSE, _mail_mdp())
        if dossier:
            imap.select(dossier, readonly=lecture_seule)
        yield imap
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def _decoder_entete(valeur):
    """Rend lisible un en-tete de mail encode (sujet, expediteur)."""
    if not valeur:
        return ""
    try:
        return str(make_header(decode_header(valeur)))
    except Exception:
        return valeur


def _corps_texte(message):
    """Extrait le texte brut d'un message, multipart ou non."""
    if message.is_multipart():
        for partie in message.walk():
            disposition = str(partie.get("Content-Disposition", ""))
            if partie.get_content_type() == "text/plain" and "attachment" not in disposition:
                charge = partie.get_payload(decode=True) or b""
                return charge.decode(partie.get_content_charset() or "utf-8", "replace")
        return ""
    charge = message.get_payload(decode=True) or b""
    return charge.decode(message.get_content_charset() or "utf-8", "replace")


def _html_en_texte(html):
    html = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", html)
    return unescape(re.sub(r"<[^>]+>", " ", html))


def _texte_lisible(message):
    """Texte du mail ; a defaut de partie texte, version HTML nettoyee."""
    texte = _corps_texte(message)
    if not message.is_multipart() and message.get_content_type() == "text/html":
        texte = _html_en_texte(texte)
    elif not texte.strip():
        for partie in message.walk():
            if partie.get_content_type() == "text/html":
                charge = partie.get_payload(decode=True) or b""
                texte = _html_en_texte(
                    charge.decode(partie.get_content_charset() or "utf-8", "replace"))
                break
    # Retire les citations ("> ...") et compacte les espaces.
    lignes = [l for l in texte.splitlines() if not l.lstrip().startswith(">")]
    return re.sub(r"\s+", " ", " ".join(lignes)).strip()


def _entetes(imap, uid):
    _, d = imap.uid("fetch", uid,
                    "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID REFERENCES)])")
    brut = d[0][1] if d and d[0] and isinstance(d[0], tuple) else b""
    return email.message_from_bytes(brut)


def _expediteur(message):
    nom, adresse = parseaddr(_decoder_entete(message.get("From", "")))
    return nom or adresse, adresse


def _date_courte(message):
    try:
        return parsedate_to_datetime(message.get("Date", "")).strftime("%d/%m %H:%M")
    except Exception:
        return ""


@outil(
    nom="lire_mails",
    description="Liste les derniers mails recus (expediteur et objet) pour faire "
                "le tri. A utiliser pour 'lis mes mails', 'j'ai quoi comme mails', "
                "'fais le tri de ma boite'.",
    parametres={
        "type": "object",
        "properties": {
            "nombre": {"type": "integer",
                       "description": "Combien de mails lister (5 par defaut, max 10)."}
        },
    },
    lent=True,
    phrase_attente="D'accord, je regarde tes mails.",
)
def lire_mails(nombre: int = 5) -> str:
    """Liste les derniers mails recus (expediteur et objet) pour faire le tri."""
    if not _mail_configure():
        return "La messagerie n'est pas configuree."
    nombre = max(1, min(int(nombre), 10))
    try:
        with _imap() as imap:
            # On travaille en UID : stables meme apres une mise a la corbeille.
            _, donnees = imap.uid("search", None, "ALL")
            derniers = donnees[0].split()[-nombre:][::-1]   # les plus recents d'abord
            _DERNIERS_MAILS[:] = derniers
            lignes, elements = [], []
            for i, uid in enumerate(derniers, 1):
                m = _entetes(imap, uid)
                sujet = _decoder_entete(m.get("Subject", "")) or "sans objet"
                lignes.append(f"{i}. De {_expediteur(m)[0]} : « {sujet} »")
                elements.append({"numero": i, "de": _expediteur(m)[0], "objet": sujet,
                                 "date": _date_courte(m)})
        if not lignes:
            return "Ta boite de reception est vide."
        ecran.montrer("mails", titre="Derniers mails", elements=elements)
        return "Tes derniers mails. " + " ".join(lignes)
    except Exception as e:
        return f"Impossible de lire les mails : {e}"


@outil(
    nom="compte_rendu_mails",
    description="Recupere les mails recus (non lus par defaut) avec un extrait de "
                "chacun, pour faire un COMPTE RENDU a l'utilisateur : qui a ecrit, "
                "pourquoi, ce qui demande une reponse. Pour 'fais-moi un compte rendu "
                "de mes mails', 'resume mes mails', 'quoi de neuf dans ma boite'.",
    parametres={
        "type": "object",
        "properties": {
            "nombre": {"type": "integer",
                       "description": "Nombre maximum de mails (10 par defaut, max 15)."},
            "non_lus_seulement": {"type": "boolean",
                                  "description": "true (defaut) : seulement les non lus."},
        },
    },
    lent=True,
    phrase_attente="D'accord, je parcours tes mails.",
)
def compte_rendu_mails(nombre: int = 10, non_lus_seulement: bool = True) -> str:
    """Extraits des mails recents pour que le LLM en fasse un compte rendu."""
    if not _mail_configure():
        return "La messagerie n'est pas configuree."
    nombre = max(1, min(int(nombre), 15))
    try:
        with _imap() as imap:
            _, donnees = imap.uid("search", None, "UNSEEN" if non_lus_seulement else "ALL")
            tous = donnees[0].split()
            derniers = tous[-nombre:][::-1]
            _DERNIERS_MAILS[:] = derniers
            fiches, elements = [], []
            for i, uid in enumerate(derniers, 1):
                # BODY.PEEK : lire sans marquer le mail comme lu.
                _, d = imap.uid("fetch", uid, "(BODY.PEEK[])")
                m = email.message_from_bytes(d[0][1] if d and d[0] else b"")
                sujet = _decoder_entete(m.get("Subject", "")) or "sans objet"
                extrait = _texte_lisible(m)[:280]
                fiches.append(f"{i}. De {_expediteur(m)[0]}, le {_date_courte(m)}, "
                              f"objet « {sujet} » : {extrait}")
                elements.append({"numero": i, "de": _expediteur(m)[0], "objet": sujet,
                                 "date": _date_courte(m), "extrait": extrait,
                                 "non_lu": non_lus_seulement})
        if not fiches:
            return "Aucun mail non lu." if non_lus_seulement else "Ta boite est vide."
        ecran.montrer("mails", titre=f"{len(tous)} non lu(s)" if non_lus_seulement
                      else "Derniers mails", elements=elements)
        total = f"{len(tous)} mail(s) non lu(s)" if non_lus_seulement else "Derniers mails"
        return (f"{total}, voici les {len(fiches)} plus recents (numerotes pour y "
                "repondre). Fais-en un compte rendu oral : regroupe, signale ce qui "
                "demande une reponse, ignore le detail des newsletters et pubs. "
                + "\n".join(fiches))
    except Exception as e:
        return f"Impossible de lire les mails : {e}"


@outil(
    nom="lire_mail",
    description="Lit en detail le contenu d'un mail de la derniere liste, par son "
                "numero. A utiliser avant de repondre a un mail, pour en connaitre "
                "le contenu et l'adresse de l'expediteur.",
    parametres={
        "type": "object",
        "properties": {
            "numero": {"type": "integer",
                       "description": "Numero du mail dans la liste (1 = le plus recent)."}
        },
        "required": ["numero"],
    },
    lent=True,
    phrase_attente="D'accord, je regarde tes mails.",
)
def lire_mail(numero: int = 1) -> str:
    """Lit en detail un mail de la derniere liste, par son numero."""
    if not _mail_configure():
        return "La messagerie n'est pas configuree."
    if not _DERNIERS_MAILS:
        return "Demande-moi d'abord de lister tes mails."
    numero = int(numero)
    if numero < 1 or numero > len(_DERNIERS_MAILS):
        return f"Je n'ai pas de mail numero {numero}."
    try:
        with _imap() as imap:
            _, d = imap.uid("fetch", _DERNIERS_MAILS[numero - 1], "(BODY.PEEK[])")
        message = email.message_from_bytes(d[0][1] if d and d[0] else b"")
        nom, adresse = _expediteur(message)
        sujet = _decoder_entete(message.get("Subject", ""))
        corps = _texte_lisible(message)
        ecran.montrer("mail", titre="Mail", de=f"{nom} <{adresse}>", objet=sujet,
                      date=_date_courte(message), corps=_corps_texte(message).strip()
                      or corps)
        if len(corps) > 1500:
            corps = corps[:1500] + "..."
        return f"Mail de {nom} ({adresse}), objet « {sujet} ». Contenu : {corps}"
    except Exception as e:
        return f"Impossible de lire ce mail : {e}"


def _dossier_brouillons(imap):
    """Nom du dossier Brouillons (drapeau IMAP \\Drafts, quelle que soit la langue)."""
    _, lignes = imap.list()
    for ligne in lignes or []:
        texte = ligne.decode("utf-8", "replace")
        if "\\Drafts" in texte:
            m = re.search(r'"([^"]+)"\s*$', texte) or re.search(r"(\S+)\s*$", texte)
            if m:
                return m.group(1)
    return "[Gmail]/Drafts"


@outil(
    nom="creer_brouillon",
    description="Ecrit un BROUILLON dans le dossier Brouillons de Gmail. N'envoie "
                "JAMAIS : l'utilisateur relira et enverra lui-meme. Pour 'reponds a ce "
                "mail', 'prepare une reponse', 'ecris un mail a...'. Pour repondre a un "
                "mail de la derniere liste, donne son numero dans repondre_a : "
                "destinataire, objet et fil de discussion sont remplis automatiquement.",
    parametres={
        "type": "object",
        "properties": {
            "corps": {"type": "string", "description": "Texte du message."},
            "destinataire": {"type": "string",
                             "description": "Adresse email (inutile si repondre_a)."},
            "sujet": {"type": "string", "description": "Objet (inutile si repondre_a)."},
            "repondre_a": {"type": "integer",
                           "description": "Numero du mail auquel repondre (0 = aucun)."},
        },
        "required": ["corps"],
    },
    lent=True,
    phrase_attente="J'ecris le brouillon.",
)
def creer_brouillon(corps: str, destinataire: str = "", sujet: str = "",
                    repondre_a: int = 0) -> str:
    """Ajoute un brouillon dans Gmail (IMAP APPEND). Aucun envoi possible."""
    if not _mail_configure():
        return "La messagerie n'est pas configuree."
    corps = (corps or "").strip()
    if not corps:
        return "Il me faut le texte du message."
    msg = EmailMessage()
    try:
        with _imap(dossier=None) as imap:
            if repondre_a:
                n = int(repondre_a)
                if not _DERNIERS_MAILS or not 1 <= n <= len(_DERNIERS_MAILS):
                    return f"Je n'ai pas de mail numero {n} dans la derniere liste."
                imap.select("INBOX", readonly=True)
                orig = _entetes(imap, _DERNIERS_MAILS[n - 1])
                destinataire = destinataire or _expediteur(orig)[1]
                sujet_orig = _decoder_entete(orig.get("Subject", ""))
                if not sujet:
                    sujet = sujet_orig if sujet_orig.lower().startswith("re:") \
                        else f"Re: {sujet_orig}"
                mid = (orig.get("Message-ID") or "").strip()
                if mid:
                    msg["In-Reply-To"] = mid
                    msg["References"] = f"{(orig.get('References') or '').strip()} {mid}".strip()
            if not destinataire:
                return "A qui dois-je adresser ce brouillon ?"
            msg["From"] = MAIL_ADRESSE
            msg["To"] = destinataire.strip()
            msg["Subject"] = (sujet or "").strip() or "(sans objet)"
            msg["Date"] = formatdate(localtime=True)
            msg["Message-ID"] = make_msgid()
            msg.set_content(corps)
            dossier = _dossier_brouillons(imap)
            statut, _ = imap.append(f'"{dossier}"', "(\\Draft)",
                                    imaplib.Time2Internaldate(time.time()),
                                    msg.as_bytes())
        if statut != "OK":
            return "Gmail a refuse le brouillon."
        _DERNIER_BROUILLON.clear()
        _DERNIER_BROUILLON.update({
            "a": str(msg["To"]), "objet": str(msg["Subject"]), "corps": corps,
            "message_id": str(msg["Message-ID"]),
            "in_reply_to": msg.get("In-Reply-To"), "references": msg.get("References"),
        })
        ecran.montrer("mail", titre="Brouillon", a=str(msg["To"]),
                      objet=str(msg["Subject"]), corps=corps,
                      statut="Brouillon enregistre dans Gmail · non envoye")
        return (f"Brouillon enregistre pour {msg['To']}, objet « {msg['Subject']} ». "
                "Il t'attend dans tes brouillons Gmail, rien n'a ete envoye.")
    except Exception as e:
        return f"Impossible de creer le brouillon : {e}"


@outil(
    nom="modifier_brouillon",
    description="Modifie le dernier brouillon ecrit (celui affiche a l'ecran) : texte, "
                "objet ou destinataire. Le brouillon Gmail est remplace par la nouvelle "
                "version ; rien n'est envoye. Pour 'change l'objet', 'sois plus poli', "
                "'ajoute que...'. Donne le texte COMPLET mis a jour dans corps.",
    parametres={
        "type": "object",
        "properties": {
            "corps": {"type": "string", "description": "Nouveau texte complet (facultatif)."},
            "sujet": {"type": "string", "description": "Nouvel objet (facultatif)."},
            "destinataire": {"type": "string", "description": "Nouvelle adresse (facultatif)."},
        },
    },
    lent=True,
    phrase_attente="Je modifie le brouillon.",
)
def modifier_brouillon(corps: str = "", sujet: str = "", destinataire: str = "") -> str:
    """Ecrit la nouvelle version du brouillon puis supprime l'ancienne (dans Brouillons)."""
    if not _mail_configure():
        return "La messagerie n'est pas configuree."
    ancien = dict(_DERNIER_BROUILLON)
    if not ancien:
        return "Je n'ai pas de brouillon en cours a modifier."
    nouveau_corps = (corps or "").strip() or ancien["corps"]
    msg = EmailMessage()
    msg["From"] = MAIL_ADRESSE
    msg["To"] = (destinataire or "").strip() or ancien["a"]
    msg["Subject"] = (sujet or "").strip() or ancien["objet"]
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()
    if ancien.get("in_reply_to"):
        msg["In-Reply-To"] = ancien["in_reply_to"]
    if ancien.get("references"):
        msg["References"] = ancien["references"]
    msg.set_content(nouveau_corps)
    try:
        with _imap(dossier=None) as imap:
            dossier = _dossier_brouillons(imap)
            statut, _ = imap.append(f'"{dossier}"', "(\\Draft)",
                                    imaplib.Time2Internaldate(time.time()), msg.as_bytes())
            if statut != "OK":
                return "Gmail a refuse la nouvelle version du brouillon."
            # Nouvelle version en place : on retire l'ancienne (et seulement elle).
            imap.select(f'"{dossier}"')
            _, trouve = imap.uid("search", None, "HEADER", "Message-ID",
                                 ancien["message_id"])
            for uid in (trouve[0].split() if trouve and trouve[0] else []):
                imap.uid("store", uid, "+FLAGS", "(\\Deleted)")
            imap.expunge()
    except Exception as e:
        return f"Impossible de modifier le brouillon : {e}"
    _DERNIER_BROUILLON.update({"a": str(msg["To"]), "objet": str(msg["Subject"]),
                               "corps": nouveau_corps, "message_id": str(msg["Message-ID"])})
    ecran.montrer("mail", titre="Brouillon", a=str(msg["To"]), objet=str(msg["Subject"]),
                  corps=nouveau_corps, statut="Brouillon mis a jour dans Gmail · non envoye")
    return "Brouillon mis a jour dans Gmail, rien n'a ete envoye."


def _annonce_corbeille(args):
    return f"Je vais mettre le mail numero {args.get('numero', 1)} a la corbeille."


@outil(
    nom="mettre_a_la_corbeille",
    description="Deplace un mail de la derniere liste vers la corbeille (recuperable "
                "30 jours) quand l'utilisateur dit 'supprime' ou 'jette' un mail. Ne "
                "supprime jamais definitivement.",
    parametres={
        "type": "object",
        "properties": {
            "numero": {"type": "integer",
                       "description": "Numero du mail dans la liste (1 = le plus recent)."}
        },
        "required": ["numero"],
    },
    confirmation=True,
    annonce=_annonce_corbeille,
)
def mettre_a_la_corbeille(numero: int = 1) -> str:
    """Deplace un mail vers la corbeille Gmail (recuperable 30 jours)."""
    if not _mail_configure():
        return "La messagerie n'est pas configuree."
    if not _DERNIERS_MAILS:
        return "Demande-moi d'abord de lister tes mails."
    numero = int(numero)
    if numero < 1 or numero > len(_DERNIERS_MAILS):
        return f"Je n'ai pas de mail numero {numero}."
    try:
        with _imap(lecture_seule=False) as imap:
            # Gmail : ajouter le libelle \Trash deplace le message vers la corbeille.
            imap.uid("store", _DERNIERS_MAILS[numero - 1], "+X-GM-LABELS", "\\Trash")
        return "Mail mis a la corbeille, recuperable pendant trente jours."
    except Exception as e:
        return f"Impossible de mettre a la corbeille : {e}"


@outil(
    nom="archiver_mail",
    description="Archive un mail de la derniere liste (il quitte la boite de reception "
                "mais reste dans Gmail, rien n'est supprime). Pour 'archive le mail 2', "
                "'range ce mail'.",
    parametres={
        "type": "object",
        "properties": {
            "numero": {"type": "integer",
                       "description": "Numero du mail dans la liste (1 = le plus recent)."}
        },
        "required": ["numero"],
    },
)
def archiver_mail(numero: int = 1) -> str:
    """Retire le libelle Boite de reception (reversible : le mail reste dans « Tous les messages »)."""
    if not _mail_configure():
        return "La messagerie n'est pas configuree."
    if not _DERNIERS_MAILS:
        return "Demande-moi d'abord de lister tes mails."
    numero = int(numero)
    if numero < 1 or numero > len(_DERNIERS_MAILS):
        return f"Je n'ai pas de mail numero {numero}."
    try:
        with _imap(lecture_seule=False) as imap:
            imap.uid("store", _DERNIERS_MAILS[numero - 1], "-X-GM-LABELS", "\\Inbox")
        return "Mail archive : il n'est plus dans ta boite de reception, mais reste dans Gmail."
    except Exception as e:
        return f"Impossible d'archiver : {e}"
