"""Tests du connecteur telephone (KDE Connect simule)."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tools import telephone


def faux_cli(liste):
    def run(argv, **_):
        if "--list-available" in argv:
            return SimpleNamespace(returncode=0, stdout=liste, stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    return run


class TelephoneTests(unittest.TestCase):
    def test_sans_telephone_donne_la_marche_a_suivre(self):
        with patch.object(telephone.subprocess, "run", side_effect=faux_cli("")):
            self.assertIn("Installe l'appli KDE Connect", telephone.sonner_telephone())

    def test_sonner_et_lien(self):
        with patch.object(telephone.subprocess, "run",
                          side_effect=faux_cli("a1b2c3d4e5f6 iPhone de Alex\n")) as run:
            self.assertIn("iPhone de Alex", telephone.sonner_telephone())
            self.assertIn("Lien envoye", telephone.envoyer_au_telephone("https://exemple.fr"))
        argv = run.call_args.args[0]
        self.assertIn("--share", argv)
        self.assertIn("a1b2c3d4e5f6", argv)


if __name__ == "__main__":
    unittest.main()
