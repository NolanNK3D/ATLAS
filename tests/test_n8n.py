"""Tests du pont n8n : confirmation obligatoire (N3), webhook appele en POST JSON."""
import json
import unittest
from unittest.mock import MagicMock, patch

from core import registre
from tools import n8n

CONF = {"n8n.webhooks": {"publier": "http://mac.local:5678/webhook/publier", "piege": "file:///etc"}}


class N8nTests(unittest.TestCase):
    def setUp(self):
        patch.object(n8n, "reglage", side_effect=lambda c, d=None: CONF.get(c, d)).start()
        self.addCleanup(patch.stopall)

    def test_toujours_confirme(self):
        self.assertTrue(registre.get("declencher_n8n").confirmation)
        self.assertTrue(registre.est_n3("declencher_n8n"))

    def test_post_json(self):
        rep = MagicMock()
        rep.__enter__.return_value.read.return_value = b"ok"
        with patch.object(n8n.urllib.request, "urlopen", return_value=rep) as urlopen:
            r = n8n.declencher_n8n("publier", "Nouvelle video !", plateforme="instagram")
        req = urlopen.call_args.args[0]
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(json.loads(req.data)["plateforme"], "instagram")
        self.assertIn("lancee", r)

    def test_url_non_http_ignoree(self):
        self.assertEqual(list(n8n._webhooks()), ["publier"])


if __name__ == "__main__":
    unittest.main()
