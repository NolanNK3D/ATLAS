"""Tests de la memoire SQLite (core/memoire.py) et des outils remember/recall/forget."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core import memoire
from tools import memoire as outils


class MemoireDbTests(unittest.TestCase):
    def setUp(self):
        self.dossier = Path(tempfile.mkdtemp())
        for nom, valeur in (("BASE", self.dossier / "memoire.db"),
                            ("FICHIER", self.dossier / "memory.json"),
                            ("ANCIEN", self.dossier / "memoire.json")):
            patch.object(memoire, nom, valeur).start()
        self.addCleanup(patch.stopall)

    def _ids(self):
        con = sqlite3.connect(memoire.BASE)
        try:
            return dict(con.execute("SELECT cle, id FROM souvenirs WHERE cle != ''"))
        finally:
            con.close()

    def test_remember_recall_forget(self):
        outils.remember("projet", "chaine YouTube cuisine", cle="youtube")
        outils.remember("fait", "roule en vélo électrique")
        self.assertIn("électrique", outils.recall("vélo"))
        self.assertEqual(memoire.nombre(), 2)
        outils.forget("vélo")
        self.assertEqual(memoire.nombre(), 1)

    def test_modifier_garde_le_meme_identifiant(self):
        outils.remember("projet", "version 1", cle="atlas")
        avant = self._ids()["atlas"]
        outils.remember("projet", "version 2", cle="atlas")
        self.assertEqual(self._ids()["atlas"], avant)
        self.assertEqual(memoire.charger()["projects"]["atlas"], "version 2")

    def test_import_de_l_ancien_memory_json(self):
        memoire.FICHIER.write_text(json.dumps(
            {"preferences": {"lumiere": "chaude le soir"}, "facts": ["habite a Lyon"]}))
        m = memoire.charger()
        self.assertEqual(m["preferences"]["lumiere"], "chaude le soir")
        self.assertIn("habite a Lyon", m["facts"])
        self.assertFalse(memoire.FICHIER.exists())   # renomme en .importe
        self.assertTrue(memoire.FICHIER.with_name("memory.json.importe").exists())

    def test_texte_pour_systeme(self):
        outils.remember("personne", "un ami, fait aussi du velo", cle="Sam")
        self.assertIn("Sam", memoire.texte_pour_systeme(memoire.charger()))


if __name__ == "__main__":
    unittest.main()
