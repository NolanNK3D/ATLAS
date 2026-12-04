"""Voix d'ATLAS sur l'enceinte de l'ecran, sinon le PC (demande du 2026-10-03)."""
import unittest
from unittest.mock import patch

from core import sortie_audio

SORTIES = [
    {"name": "alsa_output.pci-0000_01_00.1.pro-output-3", "ports": []},
    {"name": "alsa_output.pci-0000_01_00.1.pro-output-7", "ports": []},
    {"name": "alsa_output.x.HiFi__HDMI1__sink", "ports": [{"availability": "not available"}]},
    {"name": "alsa_output.x.HiFi__Speaker__sink", "ports": [{"availability": "availability unknown"}]},
    {"name": "bluez_output.50_C2", "ports": [{"availability": "available"}]},
]


class SortieAudioTests(unittest.TestCase):
    def setUp(self):
        sortie_audio._CACHE.update(quand=0.0, choix=None, cle=None)

    def _choisir(self, reglages, nvidia=()):
        with patch.object(sortie_audio, "reglage", lambda k, d=None: reglages.get(k, d)), \
                patch.object(sortie_audio, "_sorties", return_value=SORTIES), \
                patch.object(sortie_audio, "_ecrans_nvidia", return_value=set(nvidia)):
            return sortie_audio.choisir()

    def test_ecran_branche_sur_la_carte_nvidia(self):
        self.assertTrue(self._choisir({"audio.sortie": "ecran"}, nvidia={7}).endswith("pro-output-7"))

    def test_ecran_debranche_haut_parleurs_du_pc(self):
        self.assertIn("Speaker", self._choisir({"audio.sortie": "ecran"}))

    def test_hdmi_intel_disponible(self):
        sorties = [dict(s) for s in SORTIES]
        sorties[2] = {"name": "alsa_output.x.HiFi__HDMI1__sink", "ports": [{"availability": "available"}]}
        with patch.object(sortie_audio, "_ecrans_nvidia", return_value=set()):
            self.assertIn("HDMI1", sortie_audio._sortie_ecran(sorties))

    def test_non_regle_comportement_d_avant(self):
        self.assertIsNone(self._choisir({}))

    def test_eld_nvidia(self):
        fichiers = {"/proc/asound/card0/id": "NVidia",
                    "/proc/asound/card0/eld#0.0": "monitor_present\t\t0",
                    "/proc/asound/card0/eld#0.1": "monitor_present\t\t1\nmonitor_name\t\tDELL"}
        with patch.object(sortie_audio.glob, "glob", side_effect=lambda m: {
                "/proc/asound/card*": ["/proc/asound/card0"],
                "/proc/asound/card0/pcm*p": ["/proc/asound/card0/pcm3p", "/proc/asound/card0/pcm7p"],
                "/proc/asound/card0/eld#*": ["/proc/asound/card0/eld#0.1", "/proc/asound/card0/eld#0.0"],
        }.get(m, [])), patch.object(sortie_audio, "_lire", side_effect=lambda c: fichiers.get(c, "")):
            self.assertEqual(sortie_audio._ecrans_nvidia(), {7})


if __name__ == "__main__":
    unittest.main()
