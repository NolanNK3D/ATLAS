"""Tests du connecteur YouTube (flux RSS simule, aucun appel reseau)."""
import unittest
from unittest.mock import patch

from tools import youtube

PAGE = '<link rel="canonical" href="https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv">'
FLUX = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:media="http://search.yahoo.com/mrss/"
      xmlns:yt="http://www.youtube.com/xml/schemas/2015">
 <title>Ma chaine</title>
 <entry><yt:videoId>v2</yt:videoId><title>Run de Bike Park</title><published>2026-09-30T10:00:00+00:00</published>
  <media:group><media:community><media:starRating count="120"/><media:statistics views="3000"/></media:community></media:group></entry>
 <entry><yt:videoId>v1</yt:videoId><title>Enduro</title><published>2026-09-20T10:00:00+00:00</published>
  <media:group><media:community><media:starRating count="40"/><media:statistics views="1000"/></media:community></media:group></entry>
</feed>"""


class YoutubeTests(unittest.TestCase):
    def test_stats_de_la_chaine(self):
        with patch.object(youtube, "_get", side_effect=lambda url: FLUX if "feeds" in url else PAGE), \
                patch.object(youtube.ecran, "montrer") as montrer:
            r = youtube.youtube_stats("@machaine")
        self.assertIn("Run de Bike Park", r)
        self.assertIn("3 000 vues", r)
        self.assertIn("50 % au-dessus", r)          # moyenne 2000
        self.assertEqual(montrer.call_args.args[0], "texte")

    def test_identifiant_direct(self):
        self.assertEqual(youtube._identifiant("https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv"),
                         "UCabcdefghijklmnopqrstuv")


if __name__ == "__main__":
    unittest.main()
