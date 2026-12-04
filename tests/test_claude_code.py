"""Tests du connecteur Claude Code (processus simule, aucun appel reel)."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core import registre
from tools import claude_code


class ClaudeCodeTests(unittest.TestCase):
    def setUp(self):
        racine = Path(tempfile.mkdtemp())
        patch.object(claude_code, "CREATIONS", racine).start()
        faux = racine / "claude"
        faux.write_text("")
        patch.object(claude_code, "CLAUDE", faux).start()
        patch.object(claude_code.ecran, "montrer").start()
        patch.object(claude_code.ecran, "courante", return_value=None).start()
        patch.object(claude_code, "_notifier").start()
        self.ouvrir = patch.object(claude_code.plateforme, "ouvrir").start()
        self.addCleanup(patch.stopall)
        claude_code._TACHE.clear()
        claude_code._TACHE["en_cours"] = False

    def test_confirmation_et_outils_restreints(self):
        self.assertTrue(registre.get("coder_avec_claude").confirmation)
        argv = []

        def popen(a, cwd, **_):
            argv.extend(a)
            (Path(cwd) / "index.html").write_text("<h1>jeu</h1>")
            proc = MagicMock()
            proc.stdout = iter([
                json.dumps({"type": "assistant", "message": {"content": [
                    {"type": "tool_use", "name": "Write", "input": {"file_path": f"{cwd}/index.html"}}]}}) + "\n",
                json.dumps({"type": "result", "result": "Un petit jeu de VTT.", "is_error": False}) + "\n"])
            proc.returncode = 0
            return proc

        with patch.object(claude_code.subprocess, "Popen", side_effect=popen):
            r = claude_code.coder_avec_claude("un petit jeu de VTT", nom="jeu vtt")
            self.assertIn("lance", r)
            for _ in range(50):
                if not claude_code._TACHE["en_cours"]:
                    break
                time.sleep(0.05)
        self.assertIn("Bash", argv[argv.index("--disallowedTools") + 1:])
        self.assertIn("acceptEdits", argv)
        self.ouvrir.assert_called_once()
        self.assertTrue(self.ouvrir.call_args.args[0].endswith("jeu-vtt/index.html"))

    def test_une_tache_a_la_fois(self):
        claude_code._TACHE["en_cours"] = True
        self.assertIn("deja", claude_code.coder_avec_claude("autre chose"))


if __name__ == "__main__":
    unittest.main()
