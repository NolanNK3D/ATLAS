"""Mot d'activation : openWakeWord (« Hey Jarvis ») ou Vosk en francais (« Atlas »).

Les deux detecteurs exposent la meme interface que openwakeword.Model, utilisee
par jarvis14 : predict(bloc_int16_80ms) -> {nom: score 0..1} et reset().

Vosk (gratuit, hors ligne) : reconnaissance vocale francaise RESTREINTE a une petite
grammaire : le mot d'activation + des mots « leurres » qui lui ressemblent
(atlantique, helas, la classe...). Sans leurres, tout son proche devient « atlas » ;
avec le vocabulaire complet, le mot est rate et le CPU explose. Mesures du
2026-10-01 (voix Piper FR, phrases jamais vues) : 18/18 detections, 0 a 2 faux
reveils sur 60, reaction ~0,7 s apres le mot, ~30 % d'un coeur pendant la parole.

Reglages (config.yaml) :
  reveil:
    moteur: vosk               # vosk | openwakeword
    mot: atlas
    modele_vosk: reveil/vosk-model-small-fr-0.22
    persistance: 2             # resultats partiels consecutifs exiges
"""
import json
import logging
from pathlib import Path

from core.config import reglage

LOG = logging.getLogger("jarvis.reveil")
RACINE = Path(__file__).resolve().parent.parent

# Mots proches de « atlas » ou tres courants : ils « absorbent » ce qui n'est pas
# le mot d'activation. Un mot absent du vocabulaire du modele est ignore par Vosk.
LEURRES = (
    "atlantique atlantis atlantide atlanta athlete athletes attaque atelier helas hélas "
    "classe plage lache lâché lasso table base allez attends tasse malice astuce "
    "la le les à a de des un une il elle est c'est ça sa ta tas las lasse place glace "
    "balle bal salut dis hey ok oui non quelle heure temps mets musique fait beau "
    "marseille géographie maison océan pose sur je voulais dormir deux secondes petit "
    "tout on y va jarvis alice"
).split()


class ReveilVosk:
    """Detecteur « atlas » par Vosk, compatible avec l'API openwakeword.Model."""

    def __init__(self, dossier_modele, mot="atlas", persistance=2, conf_finale=0.9):
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        self._Kaldi = KaldiRecognizer
        self._modele = Model(str(dossier_modele))
        self.mot = mot.lower()
        self._grammaire = json.dumps([self.mot] + sorted(set(LEURRES) - {self.mot}) + ["[unk]"])
        self._persistance = max(1, int(persistance))
        self._conf = float(conf_finale)
        self.models = {self.mot: None}      # meme attribut que openwakeword.Model
        self.reset()

    def reset(self):
        self._rec = self._Kaldi(self._modele, 16000, self._grammaire)
        self._rec.SetWords(True)
        self._suite = 0

    def predict(self, bloc):
        """bloc : int16 a 16 kHz (80 ms). Renvoie {mot: 1.0} des que le mot est entendu."""
        rec = self._rec
        if rec.AcceptWaveform(bloc.tobytes()):
            self._suite = 0
            mots = json.loads(rec.Result()).get("result", [])
            ok = any(m.get("word") == self.mot and m.get("conf", 0) >= self._conf for m in mots)
            return {self.mot: 1.0 if ok else 0.0}
        partiel = json.loads(rec.PartialResult()).get("partial", "").split()
        # Le partiel peut encore changer : on exige qu'il tienne quelques blocs.
        self._suite = self._suite + 1 if self.mot in partiel else 0
        return {self.mot: 1.0 if self._suite >= self._persistance else 0.0}


def _hey_jarvis():
    import openwakeword
    from openwakeword.model import Model
    return Model(wakeword_model_paths=[str(
        Path(openwakeword.__file__).parent / "resources" / "models" / "hey_jarvis_v0.1.onnx")])


def charger():
    """Detecteur configure. Repli sur « Hey Jarvis » si Vosk ou son modele manque.

    Renvoie (detecteur, phrase_a_dire) : phrase_a_dire sert aux messages et au HUD.
    """
    moteur = str(reglage("reveil.moteur", "openwakeword")).strip().lower()
    if moteur == "vosk":
        mot = str(reglage("reveil.mot", "atlas")).strip().lower() or "atlas"
        dossier = Path(str(reglage("reveil.modele_vosk", "reveil/vosk-model-small-fr-0.22")))
        if not dossier.is_absolute():
            dossier = RACINE / dossier
        try:
            detecteur = ReveilVosk(dossier, mot=mot,
                                   persistance=reglage("reveil.persistance", 2))
            return detecteur, mot.capitalize()
        except Exception as e:
            print(f"Mot d'activation Vosk indisponible ({str(e)[:120]}) : repli sur « Hey Jarvis ».")
            LOG.exception("reveil: vosk")
    return _hey_jarvis(), "Hey Jarvis"
