"""Pont vers n8n (gratuit, auto-heberge) : ATLAS declenche un workflow par webhook.

C'est n8n qui parle ensuite aux plateformes (publication Instagram, TikTok, mail...).
Chaque declenchement demande TOUJOURS une confirmation (niveau N3 : action visible
a l'exterieur).

Config (config.yaml) — un webhook par automatisation, cree dans n8n
(noeud « Webhook », methode POST) :
  n8n:
    webhooks:
      publier: "http://192.168.1.20:5678/webhook/publier"
      autre: "http://192.168.1.20:5678/webhook/autre"
ATLAS envoie en JSON : {"message": ..., "plateforme": ..., "source": "atlas"}.
"""
import json
import urllib.request

from core.config import reglage
from core.registre import outil
from core.util import sans_accents


def _webhooks():
    brut = reglage("n8n.webhooks", {}) or {}
    return {str(k): str(v) for k, v in brut.items()
            if str(v).lower().startswith(("http://", "https://"))}


def _trouver(nom):
    webhooks = _webhooks()
    cible = sans_accents(str(nom or "")).strip().lower()
    for cle in webhooks:
        if sans_accents(cle).lower() == cible:
            return cle
    for cle in webhooks:
        if cible and (cible in sans_accents(cle).lower() or sans_accents(cle).lower() in cible):
            return cle
    return None


def _annonce(args):
    cle = _trouver(args.get("automatisation")) or args.get("automatisation", "?")
    message = str(args.get("message", ""))[:120]
    plateforme = f" sur {args['plateforme']}" if args.get("plateforme") else ""
    return f"Je vais declencher l'automatisation n8n « {cle} »{plateforme} avec : {message}"


@outil(
    nom="declencher_n8n",
    description="Declenche une automatisation n8n (ex. publier un post sur les reseaux "
                "sociaux) en lui envoyant un message. L'utilisateur confirmera avant. Pour "
                "'publie ... sur Instagram', 'lance l'automatisation ...'. Utilise "
                "lister_automatisations pour connaitre les noms.",
    parametres={
        "type": "object",
        "properties": {
            "automatisation": {"type": "string", "description": "Nom du webhook (ex. publier)."},
            "message": {"type": "string", "description": "Texte a transmettre (ex. le post)."},
            "plateforme": {"type": "string", "description": "Facultatif : instagram, tiktok..."},
        },
        "required": ["automatisation", "message"],
    },
    confirmation=True,
    annonce=_annonce,
)
def declencher_n8n(automatisation: str, message: str, plateforme: str = "") -> str:
    cle = _trouver(automatisation)
    if cle is None:
        noms = ", ".join(_webhooks()) or "aucune"
        return f"Je ne connais pas l'automatisation « {automatisation} ». Disponibles : {noms}."
    corps = json.dumps({"message": str(message or ""), "plateforme": str(plateforme or ""),
                        "source": "atlas"}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(_webhooks()[cle], corps, {"Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            reponse = r.read(500).decode("utf-8", "replace").strip()
    except Exception as e:
        return f"n8n ne repond pas ({str(e)[:100]}). Le Mac et n8n sont-ils allumes ?"
    return f"Automatisation « {cle} » lancee." + (f" n8n repond : {reponse[:200]}" if reponse else "")


@outil(
    nom="lister_automatisations",
    description="Liste les automatisations n8n configurees.",
)
def lister_automatisations() -> str:
    noms = list(_webhooks())
    if not noms:
        return ("Aucune automatisation n8n configuree. Ajoute dans config.yaml : "
                "n8n: webhooks: nom: URL du webhook n8n.")
    return "Automatisations disponibles : " + ", ".join(noms) + "."
