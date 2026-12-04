"""Calcul, conversions, Wikipedia, lieux proches, soleil, temps de jeu, itineraire.
Reseau simule : aucun appel reel."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import autour, calcul, carte, lanceur, meteo, savoir


class CalculTests(unittest.TestCase):
    def test_expressions(self):
        cas = {"17 fois 23": "391", "20 % de 150": "30", "(45+12)/3": "19",
               "2 puissance 10": "1024", "3,5 x 4": "14", "racine de 9": "3"}
        for expression, attendu in cas.items():
            self.assertIn("= " + attendu + " ", calcul.calculer(expression), expression)

    def test_refus_et_division_par_zero(self):
        self.assertIn("n'arrive pas", calcul.calculer("__import__('os').system('ls')"))
        self.assertIn("n'arrive pas", calcul.calculer("2 ** 100000"))
        self.assertIn("Division par zero", calcul.calculer("10 / 0"))

    def test_unites(self):
        self.assertIn("66,04", calcul.convertir(26, "pouces", "cm"))
        self.assertIn("86", calcul.convertir(30, "degres", "fahrenheit"))
        self.assertIn("62,137", calcul.convertir(100, "km/h", "mph"))
        self.assertIn("ne peut pas", calcul.convertir(5, "kg", "km"))

    def test_devises(self):
        with patch.object(calcul, "_taux", return_value=(0.9, "2026-10-01")):
            r = calcul.convertir(50, "dollars", "euros")
        self.assertIn("50 USD = 45 EUR", r)


def _reponse_wiki(*pages):
    return {"query": {"pages": [{"title": t, "extract": e, "fullurl": "https://x", "index": i}
                                for i, (t, e) in enumerate(pages)]}}


class WikipediaTests(unittest.TestCase):
    def test_article_dedie(self):
        with patch.object(savoir, "_get", return_value=_reponse_wiki(
                ("Canberra", "Canberra est la capitale de l'Australie."))):
            r = savoir.wikipedia("Canberra")
        self.assertIn("article « Canberra »", r)
        self.assertNotIn("pas d'article dedie", r)

    def test_pas_d_article_plutot_qu_un_faux(self):
        # Vu en vrai : « Descenders jeu video » renvoyait l'article Omori.
        with patch.object(savoir, "_get", return_value=_reponse_wiki(
                ("Omori (jeu vidéo)", "Omori est un jeu de rôle."))):
            r = savoir.wikipedia("Descenders jeu vidéo")
        self.assertIn("pas d'article", r)

    def test_sigle_prioritaire(self):
        self.assertEqual(savoir._mot_cle("qui a inventé le VTT"), "vtt")


class AutourTests(unittest.TestCase):
    def test_tri_par_distance(self):
        def faux_get(url, donnees=None, timeout=12):
            if "limit=1" in url:
                return [{"lat": "43.8367", "lon": "4.3601"}]
            return [{"name": "Loin", "lat": "43.90", "lon": "4.40", "address": {}},
                    {"name": "Proche", "lat": "43.837", "lon": "4.361",
                     "address": {"road": "Rue X"}, "extratags": {"opening_hours": "Mo-Sa"}}]
        with patch.object(autour, "_get", side_effect=faux_get), \
                patch("core.ecran.montrer"):
            r = autour.autour_de_moi("magasin de vélo", ville="Lyon")
        self.assertLess(r.index("Proche"), r.index("Loin"))
        self.assertIn("Mo-Sa", r)

    def test_categorie_inconnue(self):
        self.assertIn("ne sais pas", autour.autour_de_moi("licorne"))


class SoleilTests(unittest.TestCase):
    def test_lever_coucher(self):
        d = {"daily": {"time": ["2026-10-01"], "sunrise": ["2026-10-01T07:39"],
                       "sunset": ["2026-10-01T19:23"], "daylight_duration": [42180]}}
        with patch.object(meteo, "_open_meteo", return_value=(d, {"ville": "Nîmes"})):
            r = meteo.soleil()
        self.assertIn("07 h 39", r)
        self.assertIn("19 h 23", r)


class TempsDeJeuTests(unittest.TestCase):
    def test_bloc_avec_sous_bloc(self):
        # Le bloc de Descenders contient un sous-bloc : il etait ignore (0 h au lieu de 176 h).
        vdf = ('"UserLocalConfigStore"\n{\n\t"Software"\n\t{\n\t\t"apps"\n\t\t{\n'
               '\t\t\t"681280"\n\t\t\t{\n\t\t\t\t"cloud"\n\t\t\t\t{\n\t\t\t\t\t"x"\t\t"1"\n'
               '\t\t\t\t}\n\t\t\t\t"LastPlayed"\t\t"1790000000"\n\t\t\t\t"Playtime"\t\t"10583"\n'
               '\t\t\t}\n\t\t\t"730"\n\t\t\t{\n\t\t\t\t"Playtime"\t\t"60"\n\t\t\t}\n\t\t}\n\t}\n}\n')
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "userdata" / "1" / "config"
            cfg.mkdir(parents=True)
            (cfg / "localconfig.vdf").write_text(vdf)
            with patch.object(lanceur, "STEAM", Path(d)), \
                    patch.object(lanceur, "jeux_steam", return_value={"Descenders": "681280"}):
                self.assertIn("176 h 23", lanceur.temps_de_jeu("descenders"))


class ItineraireTests(unittest.TestCase):
    def test_velo_sur_le_serveur_velo(self):
        urls = []

        class Rep:
            def __init__(self, corps):
                self.corps = corps

            def read(self):
                return self.corps

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def faux_urlopen(req, timeout=0):
            url = req.full_url if hasattr(req, "full_url") else req
            urls.append(url)
            return Rep(json.dumps({"code": "Ok", "routes": [{"distance": 23000, "duration": 5500}]}).encode())
        with patch.object(carte, "_geocoder", return_value={"lat": 1, "lon": 2, "nom": "x"}), \
                patch.object(carte.urllib.request, "urlopen", side_effect=faux_urlopen):
            r = carte.itineraire("Lyon", "Gare de Lyon", "velo")
        self.assertIn("routed-bike", urls[0])
        self.assertIn("1 h 32", r)


if __name__ == "__main__":
    unittest.main()


class NombresTests(unittest.TestCase):
    def test_separateurs_de_milliers(self):
        self.assertIn("= 7 006 652 ", calcul.calculer("1234 fois 5678"))
        self.assertEqual(calcul._joli(-1234567.5), "-1 234 567,5")


class BriefTests(unittest.TestCase):
    def test_brief_complet_et_tolerant(self):
        from tools import brief
        with patch.object(brief, "heure_et_date", return_value="Il est 8 h."), \
                patch.object(brief, "meteo", return_value="Il fait beau."), \
                patch("tools.meteo.soleil", return_value="Coucher a 19 h."), \
                patch("tools.agenda.get_events", side_effect=RuntimeError("panne")), \
                patch("tools.rappels.lister_rappels", return_value="Un rappel a 10 h."), \
                patch.object(brief, "_mail_configure", return_value=False):
            r = brief.faire_brief()
        for morceau in ("Il est 8 h.", "Il fait beau.", "Coucher a 19 h.", "Un rappel a 10 h."):
            self.assertIn(morceau, r)

    def test_brief_disponible_en_local(self):
        from core import registre
        registre.charger_outils()
        self.assertIn("faire_brief", {s["name"] for s in registre.schemas_api(local_seulement=True)})


class MarchesFeriesAirTests(unittest.TestCase):
    def test_crypto(self):
        from tools import marches
        with patch.object(marches, "_get", return_value={"bitcoin": {"eur": 75409.2, "eur_24h_change": 2.07}}):
            self.assertEqual(marches.cours_bourse("Bitcoin"), "Bitcoin : 75 409,20 euros, +2,1 % sur 24 h.")

    def test_indice_en_points(self):
        from tools import marches
        meta = {"chart": {"result": [{"meta": {"regularMarketPrice": 7835.31, "chartPreviousClose": 7964.51,
                                               "currency": "EUR", "longName": "CAC 40"}}]}}
        with patch.object(marches, "_get", return_value=meta):
            r = marches.cours_bourse("CAC 40")
        self.assertIn("points", r)
        self.assertIn("-1,6 %", r)

    def test_jours_feries(self):
        import datetime as dt
        from tools import temps
        demain = dt.date.today() + dt.timedelta(days=1)
        with patch.object(temps, "_jours_feries", return_value={demain: "Fete test"}):
            self.assertIn("Fete test", temps.jours_feries(1))
            self.assertIn("demain", temps.jours_feries(1))

    def test_qualite_air(self):
        import io
        corps = json.dumps({"current": {"european_aqi": 24, "pm2_5": 5, "grass_pollen": 30}}).encode()
        with patch.object(meteo, "_localiser", return_value={"lat": 1, "lon": 2, "ville": "Nîmes"}), \
                patch.object(meteo.urllib.request, "urlopen", return_value=io.BytesIO(corps)):
            r = meteo.qualite_air()
        self.assertIn("correcte", r)
        self.assertIn("graminees", r)


class RechercheWebTests(unittest.TestCase):
    """Vu en vrai : russe, lycee d'une autre ville, site d'anime pour « blocus lycees a Lyon »."""

    BRUTS = [
        {"titre": "BLOCUS LYCEES - YouTube", "extrait": "Секунды до катастрофы. Рейс Дубай-Тель-Авив",
         "lien": "x", "source": "web"},
        {"titre": "Blocus Lycée Germaine Tillion", "extrait": "videos TikTok", "lien": "x", "source": "web"},
        {"titre": "Аниме осень 2026", "extrait": "Как известно аниме", "lien": "x", "source": "web"},
        {"titre": "Des lycées bloqués à Nîmes", "extrait": "Blocus ce mardi devant plusieurs lycées",
         "lien": "x", "source": "actu"},
    ]

    def _chercher(self, requete, bruts):
        from tools import web
        with patch.object(web, "_ddg", return_value=[r for r in bruts if r["source"] == "web"]), \
                patch.object(web, "_news", return_value=[r for r in bruts if r["source"] == "actu"]), \
                patch("core.ecran.montrer"):
            return web.chercher_web(requete)

    def test_tri_et_lieu_obligatoire(self):
        r = self._chercher("blocus lycées Nîmes", self.BRUTS)
        self.assertIn("bloqués à Nîmes", r)
        for intrus in ("Germaine", "Секунды", "Аниме"):
            self.assertNotIn(intrus, r)

    def test_rien_de_fiable(self):
        r = self._chercher("blocus lycées Nîmes", self.BRUTS[:3])
        self.assertIn("rien trouve de fiable", r)
        self.assertIn("nime", r.lower())
