"""Tests de « regarde mon ecran » en mode local (capture et modele simules)."""
import unittest
from unittest.mock import patch

from PIL import Image

from tools import ecran


class VisionLocaleTests(unittest.TestCase):
    def test_analyse_locale_avec_image(self):
        image = Image.new("RGB", (3000, 1500), "white")
        with patch("core.routage.mode_actuel", return_value="local"), \
                patch.object(ecran, "_capture_linux", return_value=image), \
                patch("core.plateforme.WINDOWS", False), \
                patch.object(ecran, "_vision_locale", return_value="Une page blanche.") as vision:
            r = ecran.analyser_ecran("c'est quoi ?")
        self.assertEqual(r, "Une page blanche.")
        question, b64 = vision.call_args.args
        self.assertEqual(question, "c'est quoi ?")
        self.assertGreater(len(b64), 100)
        self.assertEqual(ecran.derniere_capture()["largeur"], ecran.LARGEUR_VISION_LOCALE)

    def test_capture_impossible(self):
        with patch("core.routage.mode_actuel", return_value="local"), \
                patch("core.plateforme.WINDOWS", False), \
                patch.object(ecran, "_capture_linux", return_value=None):
            self.assertIn("Impossible", ecran.analyser_ecran("?"))


if __name__ == "__main__":
    unittest.main()
