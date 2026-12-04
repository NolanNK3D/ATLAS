"""Tests du mot d'activation Vosk (« Atlas ») sur des phrases synthetisees (Piper FR)."""
import glob
import io
import unittest
import wave
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parent.parent
MODELE = RACINE / "reveil" / "vosk-model-small-fr-0.22"
VOIX = sorted(glob.glob(str(RACINE / "voix" / "*.onnx")))


@unittest.skipUnless(MODELE.exists() and VOIX, "modele Vosk ou voix Piper absents")
class ReveilVoskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from piper import PiperVoice
        from core.reveil import ReveilVosk
        cls.voix = PiperVoice.load(VOIX[0])
        cls.detecteur = ReveilVosk(MODELE)

    def _audio(self, texte):
        tampon = io.BytesIO()
        with wave.open(tampon, "wb") as w:
            self.voix.synthesize_wav(texte, w)
        tampon.seek(0)
        with wave.open(tampon) as w:
            taux = w.getframerate()
            a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
        a = np.interp(np.linspace(0, len(a) - 1, int(len(a) * 16000 / taux)), np.arange(len(a)), a)
        return np.concatenate([np.zeros(8000), a, np.zeros(16000)]).astype(np.int16)

    def _reveille(self, texte):
        self.detecteur.reset()
        audio = self._audio(texte)
        return any(self.detecteur.predict(audio[i:i + 1280])["atlas"] >= 0.7
                   for i in range(0, len(audio) - 1280, 1280))

    def test_atlas_reveille(self):
        for phrase in ("Atlas", "Atlas, quelle heure est-il ?", "Dis Atlas"):
            self.assertTrue(self._reveille(phrase), phrase)

    def test_mots_proches_ne_reveillent_pas(self):
        for phrase in ("L'océan Atlantique", "Hélas, c'est raté", "C'est la classe",
                       "Hey Jarvis", "La lampe est allumée"):
            self.assertFalse(self._reveille(phrase), phrase)


class ChargementTests(unittest.TestCase):
    def test_repli_sur_hey_jarvis_si_modele_absent(self):
        from unittest.mock import patch
        from core import reveil
        valeurs = {"reveil.moteur": "vosk", "reveil.modele_vosk": "/nulle/part"}
        with patch.object(reveil, "reglage", side_effect=lambda c, d=None: valeurs.get(c, d)):
            _, phrase = reveil.charger()
        self.assertEqual(phrase, "Hey Jarvis")


if __name__ == "__main__":
    unittest.main()
