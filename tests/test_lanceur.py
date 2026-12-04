"""Tests du lanceur Linux : jeux Steam et applications par leur nom."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import lanceur


class LanceurTests(unittest.TestCase):
    def setUp(self):
        racine = Path(tempfile.mkdtemp())
        steamapps = racine / "Steam" / "steamapps"
        steamapps.mkdir(parents=True)
        for appid, nom in (("681280", "Descenders"), ("1493710", "Proton Experimental"),
                           ("2290180", "Riders Republic")):
            (steamapps / f"appmanifest_{appid}.acf").write_text(
                f'"AppState"\n{{\n\t"appid"\t\t"{appid}"\n\t"name"\t\t"{nom}"\n}}\n')
        apps = racine / "applications"
        apps.mkdir()
        (apps / "com.visualstudio.code.desktop").write_text(
            "[Desktop Entry]\nType=Application\nName=Visual Studio Code\nKeywords=vscode;\n")
        (apps / "cache.desktop").write_text("[Desktop Entry]\nType=Application\nName=Cache\nNoDisplay=true\n")
        patch.object(lanceur, "STEAM", racine / "Steam").start()
        patch.object(lanceur, "_DOSSIERS_APPS", [apps]).start()
        self.addCleanup(patch.stopall)

    def test_jeux_sans_outils_proton(self):
        self.assertEqual(lanceur.jeux_steam(), {"Descenders": "681280", "Riders Republic": "2290180"})

    def test_noms_approximatifs(self):
        self.assertEqual(lanceur.trouver("descender")[1], "Descenders")
        self.assertEqual(lanceur.trouver("vs code")[2], "com.visualstudio.code")
        self.assertIsNone(lanceur.trouver("cache"))
        self.assertIsNone(lanceur.trouver("zelda"))

    def test_lancement_jeu_par_steam(self):
        with patch.object(lanceur.plateforme, "ouvrir") as ouvrir:
            self.assertIn("Descenders", lanceur.lancer_jeu("descenders"))
        ouvrir.assert_called_once_with("steam://rungameid/681280")


if __name__ == "__main__":
    unittest.main()
