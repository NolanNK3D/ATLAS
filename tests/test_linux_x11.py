import os
import unittest
from unittest.mock import patch

from core import plateforme
from tools import presse_papiers


class SessionTests(unittest.TestCase):
    def test_detection_session(self):
        with patch.dict(os.environ, {"WAYLAND_DISPLAY": "", "XDG_SESSION_TYPE": "x11"}), \
                patch.object(plateforme, "WINDOWS", False):
            self.assertFalse(plateforme.session_wayland())
        with patch.dict(os.environ, {"WAYLAND_DISPLAY": "wayland-0"}), \
                patch.object(plateforme, "WINDOWS", False):
            self.assertTrue(plateforme.session_wayland())


class PressePapiersTests(unittest.TestCase):
    def test_x11_utilise_xclip(self):
        with patch.object(plateforme, "WINDOWS", False), \
                patch.object(plateforme, "session_wayland", return_value=False), \
                patch.object(plateforme, "commande_existe", return_value=True):
            self.assertEqual(presse_papiers._commande(True)[0], "xclip")

    def test_wayland_utilise_wl_copy(self):
        with patch.object(plateforme, "WINDOWS", False), \
                patch.object(plateforme, "session_wayland", return_value=True):
            self.assertEqual(presse_papiers._commande(True), ["wl-copy"])


class UtilitairesTests(unittest.TestCase):
    def test_mint_calculatrice(self):
        dispo = {"gnome-calculator", "xed", "nemo"}
        with patch.object(plateforme, "commande_existe", side_effect=lambda n: n in dispo):
            self.assertEqual(plateforme.utilitaire_linux("calculatrice"), ["gnome-calculator"])
            self.assertEqual(plateforme.utilitaire_linux("bloc-notes"), ["xed"])
            self.assertIsNone(plateforme.utilitaire_linux("parametres"))

    def test_volume_pactl_sans_wpctl(self):
        with patch.object(plateforme, "commande_existe", return_value=False), \
                patch.object(plateforme.subprocess, "run") as run:
            plateforme.media_linux("monter", 5)
        self.assertEqual(run.call_args.args[0][-3:], ["set-sink-volume", "@DEFAULT_SINK@", "+10%"])


if __name__ == "__main__":
    unittest.main()
