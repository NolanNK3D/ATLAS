"""Outils herites de Windows, portes sous Linux (sans aucune action reelle)."""
import unittest
from unittest.mock import MagicMock, patch

from core import plateforme


@unittest.skipIf(plateforme.WINDOWS, "Linux seulement")
class PortageLinuxTests(unittest.TestCase):
    def test_extinction_programme_un_minuteur_annulable(self):
        from tools import systeme
        commandes = []

        def faux_run(argv, **k):
            commandes.append(argv)
            sortie = MagicMock(returncode=0, stdout="inactive", stderr="")
            return sortie
        with patch.object(systeme.subprocess, "run", side_effect=faux_run), \
                patch.object(systeme, "reglage", side_effect=lambda c, d=None: d):
            r = systeme.eteindre_pc()
        lancement = next(c for c in commandes if "systemd-run" in c)
        self.assertIn("systemctl", lancement)
        self.assertIn("poweroff", lancement)
        self.assertTrue(any(a.startswith("--on-active=") for a in lancement))
        self.assertNotIn("/s", lancement)              # plus la commande Windows
        self.assertIn("annule l'extinction", r)

    def test_annuler_extinction(self):
        from tools import systeme
        with patch.object(systeme.subprocess, "run",
                          return_value=MagicMock(returncode=0, stdout="inactive")):
            self.assertIn("reste allume", systeme.annuler_extinction())

    def test_navigateur_ouvre_le_navigateur_par_defaut(self):
        from tools import navigateur
        with patch.object(plateforme, "ouvrir") as ouvrir:
            r = navigateur.browser_open(recherche="casque audio sans fil")
        self.assertIn("google.com/search", ouvrir.call_args[0][0])
        self.assertIn("ouvert", r)

    def test_stats_sans_disque_c(self):
        from tools.stats import get_system_stats
        r = get_system_stats()
        self.assertNotIn("stats systeme indisponibles", r)
        self.assertIn("RAM", r)


@unittest.skipIf(plateforme.WINDOWS, "Linux seulement")
class MusiqueLinuxTests(unittest.TestCase):
    def test_chemin_python_linux(self):
        from tools import musique
        self.assertEqual(musique._PY_SHAZAM.parts[-2:], ("bin", "python"))

    def test_capture_systeme_par_le_moniteur_pipewire(self):
        import wave
        from tools import musique
        commandes = []

        def faux_run(argv, **k):
            commandes.append(argv)
            with wave.open(argv[-1], "wb") as w:            # parecord ecrit le fichier
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
                w.writeframes(b"\x00\x10" * 44100)
            return MagicMock(returncode=0)
        with patch.object(musique.subprocess, "run", side_effect=faux_run):
            audio, sr = musique._capturer_systeme(3)
        self.assertIn("@DEFAULT_MONITOR@", commandes[0])
        self.assertEqual((len(audio), sr), (44100, 44100))


@unittest.skipIf(plateforme.WINDOWS, "Linux seulement")
class OuvrirApplicationLinuxTests(unittest.TestCase):
    def test_repli_sur_le_lanceur(self):
        from tools import systeme
        with patch("tools.lanceur.lancer", return_value="Kdenlive est lance.") as lancer:
            self.assertEqual(systeme.ouvrir_application("kdenlive"), "Kdenlive est lance.")
        lancer.assert_called_once_with("kdenlive")
        with patch("tools.lanceur.lancer", return_value=None):
            self.assertIn("ne trouve pas", systeme.ouvrir_application("zzqq"))
