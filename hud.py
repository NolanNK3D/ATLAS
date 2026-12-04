"""
Interface visuelle facon reacteur arc pour l'assistant vocal.

Sert une petite page web en local et lui pousse l'etat en temps reel
via Server-Sent Events. Bibliotheque standard uniquement : aucun paquet
a installer. Le serveur tourne dans un thread daemon, donc importer ce
module et appeler demarrer() n'empeche jamais le programme de quitter.

Exemple :

    import hud
    hud.demarrer()
    hud.config("qwen3.5:4b", "whisper medium")
    hud.etat("ecoute")
    hud.niveau(0.6)
    hud.dire_vous("allume la lumiere de la chambre")
    hud.outil("allumer_lumiere", "chambre -> on")
    hud.dire_jarvis("C'est fait, la chambre est allumee.")

Lance directement (python hud.py) il joue un scenario en boucle pour
voir le rendu sans le reste de l'assistant.
"""

import json
import queue
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# ---------------------------------------------------------------- reglages

PORT = 8770
_FICHIER_HTML = Path(__file__).parent / "hud.html"

# Etats possibles, envoyes tels quels a la page.
VEILLE = "veille"
ECOUTE = "ecoute"
REFLEXION = "reflexion"
PAROLE = "parole"

# ---------------------------------------------------------------- etat partage

# Instantane courant, renvoye a chaque nouveau client pour qu'il affiche
# tout de suite le bon etat sans attendre le prochain evenement.
_ETAT = {
    "etat": VEILLE,
    "niveau": 0.0,
    "modele": "",
    "stt": "",
    "routage": "",
    "budget": None,
    "hermes": None,
    "micro": False,
    "carte": None,
}

# Une file par onglet connecte. Le verrou protege l'ensemble.
_CLIENTS = set()
_VERROU = threading.Lock()

# Dernieres lignes de transcription, rejouees a la reconnexion d'un client.
_HISTORIQUE = deque(maxlen=40)

_SERVEUR = None

# Fonction appelee avec le texte d'un message tape dans le chat du HUD
# (branchee par jarvis14 via sur_message). None = pas de Jarvis derriere (demo).
_GESTIONNAIRE_MESSAGE = None

RACINE = Path(__file__).resolve().parent
PROMPT_PERSO = RACINE / "prompt_systeme.md"


def _diffuser(evenement):
    """Envoie un evenement (dict) a tous les clients connectes."""
    donnees = json.dumps(evenement, ensure_ascii=False)
    with _VERROU:
        morts = []
        for fil in _CLIENTS:
            try:
                fil.put_nowait(donnees)
            except queue.Full:
                # Client qui ne lit plus : on l'abandonne.
                morts.append(fil)
        for fil in morts:
            _CLIENTS.discard(fil)


# ---------------------------------------------------------------- API publique


def etat(nom):
    """Change l'etat visuel : veille, ecoute, reflexion ou parole."""
    _ETAT["etat"] = nom
    _diffuser({"t": "etat", "v": nom})


def niveau(valeur):
    """Regle le niveau du micro, entre 0 et 1. Fait enfler le coeur."""
    v = max(0.0, min(float(valeur), 1.0))
    _ETAT["niveau"] = v
    _diffuser({"t": "niveau", "v": v})


def dire_vous(texte):
    """Ajoute une ligne de transcription cote utilisateur."""
    evenement = {"t": "vous", "texte": str(texte)}
    _HISTORIQUE.append(evenement)
    _diffuser(evenement)


def dire_jarvis(texte):
    """Ajoute une ligne de transcription cote assistant."""
    evenement = {"t": "jarvis", "texte": str(texte)}
    _HISTORIQUE.append(evenement)
    _diffuser(evenement)


def outil(nom, detail=""):
    """Signale un appel d'outil dans la transcription."""
    evenement = {"t": "outil", "nom": str(nom), "detail": str(detail)}
    _HISTORIQUE.append(evenement)
    _diffuser(evenement)


def config(modele, stt):
    """Renseigne le releve d'etat : modele de langage et moteur d'ecoute."""
    _ETAT["modele"] = modele
    _ETAT["stt"] = stt
    _diffuser({"t": "config", "modele": modele, "stt": stt})


def routage(mode):
    """Mode de routage courant (local / hybride / qualite)."""
    _ETAT["routage"] = mode
    _diffuser({"t": "routage", "v": mode})


def budget(cout_jour, plafond=None, pct=0.0):
    """Budget consomme du jour (cout $, plafond $, fraction 0..1)."""
    _ETAT["budget"] = {"cout": cout_jour, "plafond": plafond, "pct": pct}
    _diffuser({"t": "budget", "cout": cout_jour, "plafond": plafond, "pct": pct})


def hermes(taches, tokens=None):
    """Activite Hermes : nb de taches en cours + tokens consommes (part Hermes)."""
    _ETAT["hermes"] = {"taches": taches, "tokens": tokens}
    _diffuser({"t": "hermes", "taches": taches, "tokens": tokens})


def confirmation(actif):
    """Indicateur d'attente d'une confirmation vocale (bandeau)."""
    _diffuser({"t": "confirmation", "v": bool(actif)})


def micro(muet):
    """Micro coupe (wake word en pause) ou non."""
    _ETAT["micro"] = bool(muet)
    _diffuser({"t": "micro", "v": bool(muet)})


def carte(donnees):
    """Affiche une carte dans le panneau « ecran » (None = fermer). Voir core/ecran.py."""
    _ETAT["carte"] = donnees
    _diffuser({"t": "carte", "carte": donnees})


def reveil(phrase):
    """Phrase d'activation chargee (affichee par la page : « Dis Atlas »)."""
    _ETAT["reveil"] = str(phrase)
    _diffuser({"t": "reveil", "v": str(phrase)})


def demo(actif):
    """Affiche un badge DEMO (scenario de demonstration, rien de reel)."""
    _diffuser({"t": "demo", "v": bool(actif)})


def sur_message(fonction):
    """Branche le traitement des messages ecrits du chat (fonction(texte))."""
    global _GESTIONNAIRE_MESSAGE
    _GESTIONNAIRE_MESSAGE = fonction


def _recevoir_message(donnees):
    texte = " ".join(str((donnees or {}).get("texte", "")).split())
    if not texte:
        return {"ok": False, "message": "Message vide."}
    if len(texte) > 2000:
        return {"ok": False, "message": "Message trop long (2000 caracteres max)."}
    if _GESTIONNAIRE_MESSAGE is None:
        dire_vous(texte)
        dire_jarvis("(Demo) Jarvis n'est pas lance : je ne peux pas repondre.")
        return {"ok": True}
    threading.Thread(target=_GESTIONNAIRE_MESSAGE, args=(texte,),
                     daemon=True, name="hud-chat").start()
    return {"ok": True}


# ------------------------------------------------------ controles rapides HUD


def _libelle_modele_actif():
    """Libelle public du LLM actif, sans lire ni exposer aucune cle API."""
    from core.config import reglage
    from core.routage import mode_actuel

    mode = mode_actuel()
    if mode == "local":
        return f"Ollama · {reglage('ollama.modele', 'qwen2.5:7b')}"

    from core import cloud
    fournisseur = cloud.fournisseur()
    marque = "OpenAI" if fournisseur == "openai" else "Claude"
    return f"{marque} · {cloud.modele(qualite=(mode == 'qualite'))}"


def _synchroniser_controles():
    """Actualise le releve du HUD apres une bascule faite dans son tiroir."""
    from core.routage import mode_actuel

    config(_libelle_modele_actif(), _ETAT.get("stt", ""))
    routage(mode_actuel())


def _etat_controles():
    """Etat strictement non sensible utilise par le tiroir de configuration."""
    from core import cloud, panneau
    from core.config import reglage
    from core.routage import mode_actuel

    mode = mode_actuel()
    fournisseur = cloud.fournisseur()
    openai = panneau._openai_etat()
    eleven = panneau._elevenlabs_voix()
    installes = panneau._ollama_installes()

    modeles_openai = list(openai.get("catalogue", []))
    noms_openai = {m.get("nom") for m in modeles_openai}
    for nom in (reglage("openai.modele", "gpt-5.6-terra"),
                reglage("openai.modele_qualite", "gpt-6-astra")):
        if nom and nom not in noms_openai:
            modeles_openai.append({"nom": nom, "role": "Configure manuellement",
                                    "accessible": None})
            noms_openai.add(nom)

    modeles_anthropic = []
    for nom in (reglage("anthropic.modele", "claude-haiku-4-5"),
                reglage("anthropic.modele_qualite", "claude-sonnet-4-5")):
        if nom and nom not in modeles_anthropic:
            modeles_anthropic.append(nom)

    locaux = [m.get("nom", "") for m in installes if m.get("nom")]
    local_actif = str(reglage("ollama.modele", "qwen2.5:7b"))
    if local_actif and local_actif not in locaux:
        locaux.insert(0, local_actif)

    return {
        "ok": True,
        "mode": mode,
        "modele_actif": _libelle_modele_actif(),
        "cloud": {
            "fournisseur": fournisseur,
            "configure": {
                "openai": bool(openai.get("configure")),
                "anthropic": bool(reglage("anthropic.cle", "")),
            },
            "courants": {
                "openai": {
                    "hybride": reglage("openai.modele", "gpt-5.6-terra"),
                    "qualite": reglage("openai.modele_qualite", "gpt-6-astra"),
                },
                "anthropic": {
                    "hybride": reglage("anthropic.modele", "claude-haiku-4-5"),
                    "qualite": reglage("anthropic.modele_qualite", "claude-sonnet-4-5"),
                },
            },
            "modeles": {
                "openai": modeles_openai,
                "anthropic": [{"nom": n, "role": "Configure dans Jarvis",
                                "accessible": None} for n in modeles_anthropic],
            },
            "openai_joignable": bool(openai.get("joignable")),
        },
        "local": {
            "modele": local_actif,
            "modeles": locaux,
            "joignable": panneau._ollama_joignable(),
        },
        "voix": {
            "moteur": reglage("tts.moteur", "auto"),
            "elevenlabs_voix": reglage("elevenlabs.voix", ""),
            "elevenlabs_modele": reglage("elevenlabs.modele", "eleven_flash_v2_5"),
            "elevenlabs": eleven,
            "moteurs": ["auto", "elevenlabs", "piper", "kokoro", "windows"],
            "modeles_elevenlabs": ["eleven_flash_v2_5", "eleven_multilingual_v2"],
        },
        "panneau_url": f"http://127.0.0.1:{int(reglage('serveur.port', 8790))}/panneau",
        "piper": {
            "voix": _voix_piper(),
            "actuelle": f"{reglage('piper.modele', '')}#{reglage('piper.locuteur', '') or ''}",
            "vitesse": float(reglage("piper.vitesse", 1.0) or 1.0),
        },
        "assistant": {
            "personnalite": reglage("assistant.personnalite", "neutre"),
            "personnalites": _personnalites(),
            "chat_voix": bool(reglage("hud.chat_voix", False)),
            "prompt_systeme": _lire_prompt(),
        },
        "ecoute": {
            "whisper": str(reglage("whisper.modele", "medium")),
            "whispers": list(_WHISPERS),
            "seuil_reveil": float(reglage("assistant.seuil_reveil", 0.5)),
            "silence_fin": float(reglage("assistant.silence_fin", 3.0)),
            "duree_suite": float(reglage("assistant.duree_suite", 10)),
            "fin_intelligente": bool(reglage("assistant.fin_intelligente", True)),
        },
    }


_WHISPERS = ("tiny", "base", "small", "medium")
# Reglages numeriques : (cle config, min, max). silence_fin est relu a chaque phrase.
_NUMERIQUES = {
    "seuil_reveil": ("assistant.seuil_reveil", 0.2, 0.9),
    "silence_fin": ("assistant.silence_fin", 0.5, 4.0),
    "duree_suite": ("assistant.duree_suite", 0.0, 30.0),
}


def _voix_piper():
    """Voix Piper installees dans voix/ : [{valeur: 'voix/x.onnx#locuteur', nom}]."""
    voix = []
    for onnx in sorted((RACINE / "voix").glob("*.onnx")):
        nom = onnx.stem.replace("fr_FR-", "").replace("-medium", "").replace("-low", " (basse qualite)")
        locuteurs = {}
        try:
            locuteurs = json.loads(onnx.with_suffix(".onnx.json").read_text()).get("speaker_id_map") or {}
        except (OSError, ValueError):
            pass
        relatif = f"voix/{onnx.name}"
        if len(locuteurs) > 1:
            for qui, num in sorted(locuteurs.items(), key=lambda x: x[1]):
                voix.append({"valeur": f"{relatif}#{num}", "nom": f"{nom} · {qui}"})
        else:
            voix.append({"valeur": f"{relatif}#", "nom": nom})
    return voix


def _personnalites():
    from core import personnalite
    return list(personnalite.PRESETS)


def _lire_prompt():
    try:
        return PROMPT_PERSO.read_text(encoding="utf-8")
    except OSError:
        return ""


def _appliquer_controle(donnees):
    """Applique une action whitelistée du HUD et renvoie un resultat JSON."""
    from core import panneau

    action = str((donnees or {}).get("action", "")).strip().lower()
    if action == "mode":
        resultat = panneau._definir_reglage("mode", donnees.get("valeur", ""))
    elif action == "modele_local":
        resultat = panneau._definir_actif("local", str(donnees.get("modele", "")).strip())
    elif action == "modele_cloud":
        resultat = panneau._definir_actif(
            "cloud", str(donnees.get("modele", "")).strip(),
            profil=str(donnees.get("profil", "hybride")).strip().lower(),
            fournisseur=str(donnees.get("fournisseur", "openai")).strip().lower())
    elif action == "moteur_voix":
        resultat = panneau._definir_reglage("tts.moteur", donnees.get("valeur", ""))
    elif action == "voix_elevenlabs":
        resultat = panneau._definir_reglage(
            "elevenlabs.voix", donnees.get("valeur", ""))
    elif action == "modele_elevenlabs":
        resultat = panneau._definir_reglage(
            "elevenlabs.modele", donnees.get("valeur", ""))
    elif action == "tester_voix":
        from core import voix
        threading.Thread(
            target=voix.parler,
            args=("Bonjour, je suis Atlas. Voici ma voix.",),
            daemon=True,
            name="hud-test-voix",
        ).start()
        resultat = {"ok": True, "message": "Test vocal lance."}
    elif action == "fermer_ecran":
        carte(None)
        return {"ok": True, "message": ""}
    elif action == "personnalite":
        from core.config import definir
        valeur = str(donnees.get("valeur", "")).strip()
        if valeur not in _personnalites():
            return {"ok": False, "message": "Personnalite inconnue."}
        definir("assistant.personnalite", valeur)
        resultat = {"ok": True, "message": f"Personnalite {valeur} active."}
    elif action == "voix_piper":
        from core import tts
        from core.config import definir
        valeur = str(donnees.get("valeur", ""))
        if valeur not in {v["valeur"] for v in _voix_piper()}:
            return {"ok": False, "message": "Voix inconnue."}
        fichier, _, locuteur = valeur.partition("#")
        definir("piper.modele", fichier)
        definir("piper.locuteur", int(locuteur) if locuteur else None)
        tts.reinitialiser()
        resultat = {"ok": True, "message": "Voix changee. Clique sur Tester pour l'entendre."}
    elif action == "vitesse_voix":
        from core import tts
        from core.config import definir
        try:
            vitesse = float(donnees.get("valeur"))
        except (TypeError, ValueError):
            return {"ok": False, "message": "Valeur invalide."}
        if not 0.6 <= vitesse <= 1.6:
            return {"ok": False, "message": "Vitesse entre 0.6 et 1.6."}
        definir("piper.vitesse", vitesse)
        tts.reinitialiser()
        resultat = {"ok": True, "message": "Vitesse enregistree."}
    elif action == "fin_intelligente":
        from core.config import definir
        actif = bool(donnees.get("valeur"))
        definir("assistant.fin_intelligente", actif)
        resultat = {"ok": True, "message": "Fin de phrase intelligente activee."
                    if actif else "Attente fixe apres chaque phrase."}
    elif action == "chat_voix":
        from core.config import definir
        actif = bool(donnees.get("valeur"))
        definir("hud.chat_voix", actif)
        resultat = {"ok": True, "message": "Reponses du chat lues a voix haute."
                    if actif else "Reponses du chat en texte seulement."}
    elif action == "prompt_systeme":
        texte = str(donnees.get("valeur", ""))
        if len(texte) > 20000:
            return {"ok": False, "message": "Prompt trop long (20 000 caracteres max)."}
        PROMPT_PERSO.write_text(texte, encoding="utf-8")
        resultat = {"ok": True, "message": "Prompt enregistre, actif des la prochaine question."}
    elif action == "whisper":
        from core.config import definir
        valeur = str(donnees.get("valeur", "")).strip()
        if valeur not in _WHISPERS:
            return {"ok": False, "message": "Modele Whisper inconnu."}
        definir("whisper.modele", valeur)
        resultat = {"ok": True, "message": f"Whisper {valeur} au prochain demarrage."}
    elif action in _NUMERIQUES:
        from core.config import definir
        cle, mini, maxi = _NUMERIQUES[action]
        try:
            valeur = float(donnees.get("valeur"))
        except (TypeError, ValueError):
            return {"ok": False, "message": "Valeur invalide."}
        if not mini <= valeur <= maxi:
            return {"ok": False, "message": f"Valeur entre {mini} et {maxi}."}
        definir(cle, valeur)
        resultat = {"ok": True, "message": "Enregistre, actif au prochain demarrage."}
    else:
        return {"ok": False, "message": "Controle inconnu."}

    if resultat.get("ok") and action != "tester_voix":
        _synchroniser_controles()
    return resultat


# ---------------------------------------------------------------- serveur


class _Poignee(BaseHTTPRequestHandler):
    """Sert la page et le flux SSE. Le reste renvoie 404."""

    def log_message(self, *args):
        pass  # pas de bruit dans la console

    def do_GET(self):
        chemin = self.path.split("?", 1)[0]
        if chemin == "/flux":
            self._flux()
        elif chemin == "/api/controle":
            self._controle_etat()
        elif chemin in ("/", "/hud.html", "/index.html"):
            self._page()
        else:
            self.send_error(404)

    def do_POST(self):
        chemin = self.path.split("?", 1)[0]
        if chemin not in ("/api/controle", "/api/message"):
            self.send_error(404)
            return
        if self.client_address[0] not in {"127.0.0.1", "::1"}:
            self._json({"ok": False, "message": "Acces local uniquement."}, 403)
            return
        # L'en-tete custom provoque un preflight pour toute page tierce : sans
        # reponse CORS, un site visite dans le navigateur ne peut pas modifier Jarvis.
        if self.headers.get("X-Jarvis-HUD") != "1":
            self._json({"ok": False, "message": "Requete HUD invalide."}, 403)
            return
        if "application/json" not in self.headers.get("Content-Type", "").lower():
            self._json({"ok": False, "message": "Corps JSON requis."}, 415)
            return
        try:
            taille = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            taille = 0
        if taille <= 0 or taille > 65536:
            self._json({"ok": False, "message": "Taille de requete invalide."}, 400)
            return
        try:
            donnees = json.loads(self.rfile.read(taille).decode("utf-8"))
            resultat = (_recevoir_message(donnees) if chemin == "/api/message"
                        else _appliquer_controle(donnees))
            self._json(resultat, 200 if resultat.get("ok") else 400)
        except Exception as e:
            self._json({"ok": False, "message": str(e)[:160]}, 500)

    def _controle_etat(self):
        if self.client_address[0] not in {"127.0.0.1", "::1"}:
            self._json({"ok": False, "message": "Acces local uniquement."}, 403)
            return
        try:
            self._json(_etat_controles())
        except Exception as e:
            self._json({"ok": False, "message": str(e)[:160]}, 500)

    def _json(self, donnees, statut=200):
        corps = json.dumps(donnees, ensure_ascii=False).encode("utf-8")
        self.send_response(statut)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def _page(self):
        try:
            corps = _FICHIER_HTML.read_bytes()
        except OSError:
            self.send_error(500, "hud.html introuvable")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def _flux(self):
        """Une connexion SSE = une file dediee, videe jusqu'a la deconnexion."""
        fil = queue.Queue(maxsize=200)
        with _VERROU:
            _CLIENTS.add(fil)

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        try:
            # Instantane : etat courant puis historique recent, pour qu'un
            # onglet qui arrive (ou revient) soit tout de suite a jour.
            self._pousser({"t": "etat", "v": _ETAT["etat"]})
            self._pousser({"t": "niveau", "v": _ETAT["niveau"]})
            self._pousser({"t": "config", "modele": _ETAT["modele"],
                           "stt": _ETAT["stt"]})
            if _ETAT.get("routage"):
                self._pousser({"t": "routage", "v": _ETAT["routage"]})
            if _ETAT.get("budget"):
                b = _ETAT["budget"]
                self._pousser({"t": "budget", "cout": b["cout"],
                               "plafond": b["plafond"], "pct": b["pct"]})
            if _ETAT.get("hermes"):
                h = _ETAT["hermes"]
                self._pousser({"t": "hermes", "taches": h["taches"],
                               "tokens": h["tokens"]})
            self._pousser({"t": "micro", "v": _ETAT.get("micro", False)})
            if _ETAT.get("reveil"):
                self._pousser({"t": "reveil", "v": _ETAT["reveil"]})
            if _ETAT.get("carte"):
                self._pousser({"t": "carte", "carte": _ETAT["carte"]})
            for evenement in list(_HISTORIQUE):
                self._pousser(evenement)

            # Flux continu. Le timeout sert a envoyer un battement de coeur
            # qui garde la connexion (et detecte les clients partis).
            while True:
                try:
                    donnees = fil.get(timeout=15)
                    self._ecrire(donnees)
                except queue.Empty:
                    self.wfile.write(b": battement\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass  # l'onglet a ete ferme
        finally:
            with _VERROU:
                _CLIENTS.discard(fil)

    def _pousser(self, evenement):
        self._ecrire(json.dumps(evenement, ensure_ascii=False))

    def _ecrire(self, donnees):
        self.wfile.write(b"data: " + donnees.encode("utf-8") + b"\n\n")
        self.wfile.flush()


class _Serveur(ThreadingHTTPServer):
    """Serveur HUD silencieux sur les deconnexions clientes (onglet ferme/rechargé)."""
    daemon_threads = True

    def handle_error(self, request, client_address):
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionError, OSError)):
            return  # deconnexion normale : pas de traceback dans la console
        super().handle_error(request, client_address)


def demarrer(ouvrir=True):
    """Lance le serveur dans un thread daemon et ouvre le navigateur.

    Sans effet si le serveur tourne deja. Renvoie l'instance du serveur.
    """
    global _SERVEUR
    if _SERVEUR is not None:
        return _SERVEUR

    _SERVEUR = _Serveur(("127.0.0.1", PORT), _Poignee)
    _SERVEUR.daemon_threads = True

    thread = threading.Thread(target=_SERVEUR.serve_forever, daemon=True)
    thread.start()

    print(f"HUD sur http://127.0.0.1:{PORT}/")
    if ouvrir:
        try:
            from core import plateforme
            plateforme.ouvrir_fenetre_app(f"http://127.0.0.1:{PORT}/")
        except Exception:
            pass
    return _SERVEUR


# ---------------------------------------------------------------- demonstration


def _scenario():
    """Joue une conversation type en boucle pour tester le rendu."""
    import math

    demo(True)                                   # badge DEMO : rien n'est reel
    config("Claude · claude-haiku-4-5 (demo)", "whisper medium")
    routage("hybride")
    budget(0.27, 3.0, 0.09)
    hermes(0, 48213)

    tours = [
        ("allume la lumiere de la chambre",
         "allumer_lumiere", "chambre -> on",
         "C'est fait, la chambre est allumee."),
        ("mets le salon en bleu",
         "changer_couleur", "salon -> bleu",
         "Voila, le salon passe en bleu."),
        ("quelle heure est-il",
         "heure_et_date", "",
         "Il est vingt-deux heures dix, le mardi cinq aout."),
        ("baisse la chambre a trente pour cent",
         "regler_luminosite", "chambre -> 30%",
         "La chambre est reglee a trente pour cent."),
    ]

    pas = 0
    while True:
        for question, nom_outil, detail, reponse in tours:
            # Veille : le fond respire doucement.
            etat(VEILLE)
            for _ in range(24):
                pas += 1
                niveau(0.04 + 0.03 * (0.5 + 0.5 * math.sin(pas * 0.15)))
                time.sleep(0.05)

            # Ecoute : le niveau du micro grimpe pendant que l'on parle.
            etat(ECOUTE)
            dire_vous(question)
            for i in range(36):
                pas += 1
                base = 0.35 + 0.35 * abs(math.sin(i * 0.35))
                niveau(base + 0.1 * math.sin(pas * 0.9))
                time.sleep(0.045)
            niveau(0.05)

            # Reflexion : appel d'outil.
            etat(REFLEXION)
            if nom_outil:
                time.sleep(0.4)
                outil(nom_outil, detail)
            time.sleep(0.9)

            # Parole : reponse en ambre.
            etat(PAROLE)
            dire_jarvis(reponse)
            for i in range(30):
                pas += 1
                niveau(0.3 + 0.25 * abs(math.sin(pas * 0.6)))
                time.sleep(0.05)
            niveau(0.05)
            time.sleep(0.5)


if __name__ == "__main__":
    demarrer()
    print("Scenario de demonstration en boucle. Ctrl+C pour quitter.")
    try:
        _scenario()
    except KeyboardInterrupt:
        print("\nArret.")
