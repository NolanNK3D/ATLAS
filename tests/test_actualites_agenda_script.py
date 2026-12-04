"""Actualites / reseaux (reseau simule) et agenda via le script Google (simule)."""
import datetime as dt
import json
import unittest
from email.utils import format_datetime
from unittest.mock import patch

from tools import actualites, agenda


def _rss(*articles):
    items = "".join(
        f"<item><title>{t} - {s}</title><source>{s}</source><link>https://x/{i}</link>"
        f"<pubDate>{format_datetime(q)}</pubDate></item>"
        for i, (t, s, q) in enumerate(articles))
    return f"<rss><channel>{items}</channel></rss>".encode()


class ActualitesTests(unittest.TestCase):
    def test_filtre_par_anciennete(self):
        maintenant = dt.datetime.now(dt.timezone.utc)
        flux = _rss(("Nouveau modele d'IA", "Le Monde", maintenant - dt.timedelta(minutes=30)),
                    ("Vieille info IA", "Libe", maintenant - dt.timedelta(hours=5)))
        with patch.object(actualites, "_lire", return_value=flux), \
                patch.object(actualites.ecran, "montrer") as montrer:
            r = actualites.actualites("IA", 2)
        self.assertIn("Nouveau modele d'IA (Le Monde, il y a 30 min)", r)
        self.assertNotIn("Vieille info", r)
        montrer.assert_called_once()

    def test_aucune_actualite(self):
        with patch.object(actualites, "_lire", return_value=_rss()):
            self.assertIn("aucune actualite", actualites.actualites("VTT", 1))

    def test_reseaux_source_muette_et_pertinence(self):
        maintenant = dt.datetime.now(dt.timezone.utc)
        hn = json.dumps({"hits": [
            {"title": "New AI model released", "points": 50, "objectID": "1",
             "created_at_i": int(maintenant.timestamp()) - 600},
            {"title": "Rust compiler news", "points": 9, "objectID": "2",
             "created_at_i": int(maintenant.timestamp()) - 600}]}).encode()

        def lire(url, timeout=10):
            if "algolia" in url:
                return hn
            raise OSError("429")

        with patch.object(actualites, "_lire", side_effect=lire), \
                patch.object(actualites.ecran, "montrer"):
            r = actualites.reseaux_sociaux("AI", 24)
        self.assertIn("New AI model released", r)
        self.assertNotIn("Rust", r)
        self.assertIn("reddit, mastodon ne repond pas", r)


class AgendaScriptTests(unittest.TestCase):
    REGLAGES = {"agenda.script_url": "https://script.google.com/macros/s/abc/exec",
                "agenda.script_cle": "secret", "agenda.ical": []}

    def _reglage(self, cle, defaut=None):
        return self.REGLAGES.get(cle, defaut)

    def test_creer_envoie_titre_et_heures(self):
        appels = []
        with patch.object(agenda, "reglage", side_effect=self._reglage), \
                patch.object(agenda, "_script", side_effect=lambda a, **p: (
                    {"ok": True, "evenements": []} if a == "lister" else appels.append((a, p)) or {"ok": True})):
            r = agenda.create_event("Dentiste", "2026-10-08", "15h", 30)
        self.assertIn("C'est ajoute dans ton agenda : Dentiste", r)
        action, params = appels[0]
        self.assertEqual(action, "creer")
        self.assertTrue(params["debut"].startswith("2026-10-08T15:00"))
        self.assertTrue(params["fin"].startswith("2026-10-08T15:30"))

    def _evenements(self, recurrent=False, modifiable=True):
        demain = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).replace(hour=13, minute=0)
        return {"ok": True, "evenements": [{
            "id": "ev1", "titre": "Dentiste", "agenda": "Perso", "debut": demain.isoformat(),
            "fin": demain.isoformat(), "tout_jour": False, "modifiable": modifiable,
            "recurrent": recurrent}]}

    def test_supprimer_un_evenement(self):
        appels = []

        def script(action, **p):
            appels.append(action)
            return self._evenements() if action == "lister" else {"ok": True}

        with patch.object(agenda, "reglage", side_effect=self._reglage), \
                patch.object(agenda, "_script", side_effect=script):
            r = agenda.delete_event("dentiste", "cette semaine prochaine")
        self.assertIn("C'est supprime : Dentiste", r)
        self.assertEqual(appels, ["lister", "supprimer"])

    def test_ne_supprime_jamais_une_serie(self):
        appels = []

        def script(action, **p):
            appels.append(action)
            return self._evenements(recurrent=True)

        with patch.object(agenda, "reglage", side_effect=self._reglage), \
                patch.object(agenda, "_script", side_effect=script):
            r = agenda.delete_event("dentiste", "semaine")
        self.assertIn("se repete", r)
        self.assertNotIn("supprimer", appels)

    def test_sans_script_explique_l_installation(self):
        with patch.object(agenda, "reglage", side_effect=lambda c, d=None: d), \
                patch.object(agenda, "_service", side_effect=FileNotFoundError("absent")):
            self.assertIn("agenda_google_atlas.gs", agenda.create_event("X", "demain", "10h"))


if __name__ == "__main__":
    unittest.main()


class AgendaCreationTests(unittest.TestCase):
    def test_chaque_outil_appelle_sa_fonction(self):
        # get_events pointait sur _sources_ical (decorateur decale) : plantait a chaque appel.
        from core import registre
        registre.charger_outils()
        for o in registre._REGISTRE.values():
            self.assertEqual(o.fonction.__name__, o.nom, o.nom)

    def test_plusieurs_jours_avec_heure_de_fin(self):
        appels = []
        reglages = AgendaScriptTests.REGLAGES
        with patch.object(agenda, "reglage", side_effect=lambda c, d=None: reglages.get(c, d)), \
                patch.object(agenda, "_script", side_effect=lambda a, **p: (
                    {"ok": True, "evenements": []} if a == "lister" else appels.append(p) or {"ok": True})):
            r = agenda.create_event("Reunion projet", "2026-10-03", "18:00", heure_fin="21h",
                                    autres_dates=["2026-10-04"])
        self.assertEqual([p["debut"][:16] for p in appels], ["2026-10-03T18:00", "2026-10-04T18:00"])
        self.assertEqual([p["fin"][:16] for p in appels], ["2026-10-03T21:00", "2026-10-04T21:00"])
        self.assertIn("de 18h a 21h", r)
        annonce = agenda._annonce_creation({"titre": "Travail", "date": "2026-10-03", "heure": "18h",
                                            "heure_fin": "21h", "autres_dates": ["2026-10-04"]})
        self.assertIn(" et ", annonce)


class AgendaSansDoublonTests(unittest.TestCase):
    """Vu en vrai le 2026-10-01 : Google a perdu la reponse (lenteur) apres avoir cree
    l'evenement ; le second essai a cree un doublon."""

    def _avec(self, script):
        reglages = AgendaScriptTests.REGLAGES
        return patch.object(agenda, "reglage", side_effect=lambda c, d=None: reglages.get(c, d)), \
            patch.object(agenda, "_script", side_effect=script)

    def test_deja_present_pas_recree(self):
        debut = dt.datetime(2026, 10, 3, 18, 0).astimezone()
        actions = []

        def script(action, **p):
            actions.append(action)
            return {"ok": True, "evenements": [{"id": "1", "titre": "Réunion projet", "debut": debut.isoformat(),
                                                "fin": debut.isoformat(), "agenda": "x"}]}
        a, b = self._avec(script)
        with a, b:
            r = agenda.create_event("Réunion projet", "2026-10-03", "18:00", heure_fin="21:00")
        self.assertNotIn("creer", actions)
        self.assertIn("C'est ajoute", r)

    def test_reponse_perdue_mais_cree_pas_de_second_essai(self):
        debut = dt.datetime(2026, 10, 4, 18, 0).astimezone()
        etat = {"cree": False, "creations": 0}

        def script(action, **p):
            if action == "creer":
                etat["creations"] += 1
                etat["cree"] = True
                raise OSError("HTTP Error 404")          # action faite, reponse perdue
            evs = [{"id": "1", "titre": "Réunion projet", "debut": debut.isoformat(),
                    "fin": debut.isoformat(), "agenda": "x"}] if etat["cree"] else []
            return {"ok": True, "evenements": evs}
        a, b = self._avec(script)
        with a, b:
            r = agenda.create_event("Réunion projet", "2026-10-04", "18:00", heure_fin="21:00")
        self.assertEqual(etat["creations"], 1)
        self.assertIn("C'est ajoute", r)

    def test_echec_reel_signale(self):
        def script(action, **p):
            if action == "creer":
                raise OSError("timeout")
            return {"ok": True, "evenements": []}
        a, b = self._avec(script)
        with a, b:
            r = agenda.create_event("Test", "2026-10-04", "18:00")
        self.assertIn("ne repond pas", r)
