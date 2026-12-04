"""Tests des outils fichiers : recherche, recents, rangement reversible, sans suppression."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import fichiers


class FichiersTests(unittest.TestCase):
    def setUp(self):
        self.maison = Path(tempfile.mkdtemp())
        self.dl = self.maison / "Téléchargements"
        (self.maison / "Documents").mkdir()
        self.dl.mkdir()
        for i, nom in enumerate(("devis-velo.pdf", "photo.JPG", "jeu.zip", "notes.txt")):
            f = self.dl / nom
            f.write_text("x")
            os.utime(f, (time.time() - i * 100, time.time() - i * 100))
        (self.maison / "Documents" / "Devis Garage.pdf").write_text("x")
        (self.maison / ".cache").mkdir()
        (self.maison / ".cache" / "devis-cache.pdf").write_text("x")
        patch.object(fichiers, "MAISON", self.maison).start()
        patch.object(fichiers, "JOURNAL_RANGEMENT", self.maison / ".cache" / "r.json").start()
        patch.object(fichiers, "_dossiers_utilisateur", return_value={
            "download": self.dl, "documents": self.maison / "Documents"}).start()
        patch.object(fichiers.ecran, "montrer").start()
        self.addCleanup(patch.stopall)

    def test_recherche_sans_dossiers_caches(self):
        r = fichiers.chercher_fichiers("devis")
        self.assertIn("devis-velo.pdf", r)
        self.assertIn("Devis Garage.pdf", r)
        self.assertNotIn("devis-cache", r)

    def test_recents_par_extension(self):
        r = fichiers.fichiers_recents("telechargements", extension="pdf")
        self.assertIn("devis-velo.pdf", r)
        self.assertNotIn("photo", r)

    def test_rangement_puis_annulation(self):
        fichiers.ranger_telechargements()
        self.assertTrue((self.dl / "Documents" / "devis-velo.pdf").exists())
        self.assertTrue((self.dl / "Images" / "photo.JPG").exists())
        self.assertTrue((self.dl / "Archives" / "jeu.zip").exists())
        fichiers.annuler_rangement()
        for nom in ("devis-velo.pdf", "photo.JPG", "jeu.zip", "notes.txt"):
            self.assertTrue((self.dl / nom).exists(), nom)

    def test_rangement_demande_confirmation(self):
        from core import registre
        self.assertTrue(registre.get("ranger_telechargements").confirmation)
        self.assertNotIn("supprimer", [o.nom for o in registre.tous() if o.module == "fichiers"])


if __name__ == "__main__":
    unittest.main()
