"""Tests des rappels (minuteurs systemd utilisateur) et du presse-papiers."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from tools import presse_papiers, rappels


class RappelsTests(unittest.TestCase):
    def setUp(self):
        patch.object(rappels, "INDEX", Path(tempfile.mkdtemp()) / "rappels.json").start()
        self.run = patch.object(rappels.subprocess, "run",
                                return_value=SimpleNamespace(returncode=0, stderr="")).start()
        self.addCleanup(patch.stopall)

    def test_dans_minutes(self):
        r = rappels.creer_rappel("sortir le velo", dans_minutes=20)
        self.assertIn("je te le rappelle", r)
        argv = self.run.call_args.args[0]
        self.assertIn("--user", argv)
        self.assertTrue(any(a.startswith("--on-active=") for a in argv))
        self.assertIn("sortir le velo", rappels.lister_rappels())

    def test_heure_passee_devient_demain(self):
        # Juste apres minuit, « il y a une heure » tombe la veille : on prend 00:00.
        maintenant = dt.datetime.now()
        passe = (maintenant - dt.timedelta(hours=1)).strftime("%H:%M") if maintenant.hour >= 1 else "00:00"
        self.assertEqual(rappels._quand(heure=passe).date(), dt.date.today() + dt.timedelta(days=1))
        self.assertIsNone(rappels._quand(heure="n'importe quand"))

    def test_annuler(self):
        rappels.creer_rappel("appeler Sam", dans_minutes=30)
        self.assertIn("1 rappel", rappels.annuler_rappel("sam"))
        self.assertIn("aucun rappel", rappels.lister_rappels())


class PressePapiersTests(unittest.TestCase):
    def test_lecture(self):
        with patch.object(presse_papiers.subprocess, "run",
                          return_value=SimpleNamespace(returncode=0, stdout="Bonjour le monde".encode())):
            self.assertIn("Bonjour le monde", presse_papiers.lire_presse_papiers())

    def test_ecriture_par_stdin(self):
        with patch.object(presse_papiers.subprocess, "run",
                          return_value=SimpleNamespace(returncode=0)) as run:
            presse_papiers.copier_dans_presse_papiers("salut")
        self.assertEqual(run.call_args.kwargs["input"], b"salut")


if __name__ == "__main__":
    unittest.main()


class RappelsJoursTests(unittest.TestCase):
    """« Rappelle-moi demain a 9h » : le modele passe souvent « demain » au lieu d'une date."""

    def test_jours_relatifs(self):
        import datetime as dt
        from tools import rappels
        jeudi = dt.date(2026, 10, 1)
        self.assertEqual(rappels._jour("demain", jeudi), dt.date(2026, 10, 2))
        self.assertEqual(rappels._jour("après-demain", jeudi), dt.date(2026, 10, 3))
        self.assertEqual(rappels._jour("samedi", jeudi), dt.date(2026, 10, 3))
        self.assertEqual(rappels._jour("jeudi", jeudi), dt.date(2026, 10, 8))
        self.assertEqual(rappels._jour("2026-12-24", jeudi), dt.date(2026, 12, 24))
        self.assertIsNone(rappels._jour("n'importe quand", jeudi))

    def test_minuteur_programme_aussi_une_notification(self):
        from unittest.mock import patch
        from tools import temps
        with patch("tools.rappels.programmer") as programmer, \
                patch.object(temps.threading, "Timer"):
            temps.lancer_minuteur(300, "pates")
        secondes, titre, texte = programmer.call_args[0]
        self.assertEqual(secondes, 300)
        self.assertIn("pates", texte)
