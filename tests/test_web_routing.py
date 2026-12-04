"""Tests du routage déterministe site web / application en mode local."""
import unittest
from unittest.mock import patch

from core import registre
from tools import apps, navigateur, systeme


class WebRoutingTests(unittest.TestCase):
    def test_browser_open_reste_expose_au_modele_local(self):
        noms = {schema["name"] for schema in registre.schemas_api(local_seulement=True)}
        self.assertIn("browser_open", noms)
        self.assertNotIn("browser_interact", noms)

    def test_noms_et_domaines_connus_sont_normalises(self):
        self.assertEqual(navigateur._resoudre_cible("Netflix"),
                         "https://www.netflix.com")
        self.assertEqual(navigateur._resoudre_cible("netflix.com"),
                         "https://netflix.com")
        self.assertEqual(navigateur._resoudre_cible("ouvre YouTube"),
                         "https://www.youtube.com")

    def test_ouvrir_application_reroute_netflix(self):
        with patch("tools.navigateur.browser_open", return_value="Netflix ouvert.") as ouvrir, \
                patch.object(systeme.plateforme, "lancer") as startfile:
            resultat = systeme.ouvrir_application("netflix")

        self.assertEqual(resultat, "Netflix ouvert.")
        ouvrir.assert_called_once_with(url="netflix")
        startfile.assert_not_called()

    def test_utilitaire_windows_reste_une_application(self):
        with patch.object(systeme.plateforme, "WINDOWS", True), \
                patch.object(systeme.os, "startfile", create=True) as startfile:
            resultat = systeme.ouvrir_application("calculatrice")

        self.assertEqual(resultat, "calculatrice lance.")
        startfile.assert_called_once_with("calc")

    def test_utilitaire_linux_lance_la_commande_disponible(self):
        with patch.object(systeme.plateforme, "WINDOWS", False), \
                patch.object(systeme.plateforme, "utilitaire_linux", return_value=["gnome-calculator"]), \
                patch.object(systeme.plateforme, "lancer") as lancer:
            resultat = systeme.ouvrir_application("calculatrice")

        self.assertEqual(resultat, "calculatrice lance.")
        lancer.assert_called_once_with(["gnome-calculator"])

    def test_spotify_linux_passe_par_xdg_open(self):
        with patch.object(systeme.plateforme, "WINDOWS", False), \
                patch.object(systeme.plateforme, "lancer") as lancer:
            resultat = systeme.ouvrir_application("spotify")

        self.assertEqual(resultat, "spotify lance.")
        lancer.assert_called_once_with(["xdg-open", "spotify:"])

    def test_ouvertures_simples_contournent_astra(self):
        with patch("tools.apps._apps", return_value={"spotify": "spotify:"}):
            self.assertEqual(
                apps.router_ouverture_simple("Hey Jarvis, ouvre Spotify"),
                ("lancer_spotify", {}),
            )
        self.assertEqual(
            apps.router_ouverture_simple("Ouvre Netflix s'il te plaît"),
            ("browser_open", {"url": "netflix"}),
        )
        self.assertEqual(
            apps.router_ouverture_simple("Lance la calculatrice sur mon PC"),
            ("ouvrir_application", {"nom": "calculatrice"}),
        )
        self.assertEqual(
            apps.router_ouverture_simple("Tu peux m'ouvrir Spotify ?"),
            ("lancer_spotify", {}),
        )
        self.assertEqual(
            apps.router_ouverture_simple("Lance Spotify", piece="cuisine"),
            ("lancer_spotify", {"piece": "cuisine"}),
        )

    def test_ouverture_inconnue_utilise_le_lanceur_pas_astra(self):
        with patch("tools.apps._apps", return_value={}):
            self.assertEqual(
                apps.router_ouverture_simple("ouvre mon logiciel de montage"),
                ("launch_app", {"nom": "mon logiciel de montage"}),
            )

    def test_demandes_complexes_ou_non_imperatives_restent_au_modele(self):
        for phrase in (
                "Ouvre Spotify et cherche ma playlist",
                "Ouvre Netflix puis lance ma série",
                "Est-ce que Spotify est ouvert ?",
                "Ouvre ce fichier"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(apps.router_ouverture_simple(phrase))


if __name__ == "__main__":
    unittest.main()
