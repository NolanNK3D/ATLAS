"""Parole en flux : decoupage en phrases, ordre, blocage, et flux Ollama simule."""
import json
import threading
import time
import unittest
from unittest.mock import patch

from core.flux_parole import Decoupeur, ParoleEnFlux


class DecoupeurTests(unittest.TestCase):
    def test_phrases_et_nombres(self):
        d = Decoupeur()
        texte = ("Demain à Nîmes, il fera couvert avec 18 à 26 degrés. Le pneu fait 7.5 cm, "
                 "il est 18 h 30. Oui. Profite bien de ta sortie !")
        phrases = []
        for i in range(0, len(texte), 5):
            phrases += d.ajouter(texte[i:i + 5])
        phrases.append(d.vider())
        self.assertEqual(phrases[0], "Demain à Nîmes, il fera couvert avec 18 à 26 degrés.")
        self.assertIn("7.5 cm, il est 18 h 30.", phrases[1])
        self.assertEqual(" ".join(phrases), " ".join(texte.split()))


class ParoleEnFluxTests(unittest.TestCase):
    def test_ordre_et_attente(self):
        dites = []
        p = ParoleEnFlux(lambda t: (time.sleep(0.01), dites.append(t)))
        for t in ("Un.", "Deux.", "Trois."):
            p.phrase(t)
        p.finir()
        self.assertEqual(dites, ["Un.", "Deux.", "Trois."])

    def test_blocage(self):
        dites = []
        p = ParoleEnFlux(dites.append, filtre=lambda t: "annule" in t)
        p.phrase("Je regarde ton agenda.")
        p.phrase("J'ai annule ton rendez-vous.")
        p.phrase("Autre chose ?")
        p.finir()
        self.assertTrue(p.bloque)
        self.assertEqual(dites, ["Je regarde ton agenda."])

    def test_attend_l_accuse(self):
        ordre = []
        accuse = threading.Thread(target=lambda: (time.sleep(0.05), ordre.append("accuse")))
        accuse.start()
        p = ParoleEnFlux(ordre.append, avant=accuse.join)
        p.phrase("Reponse.")
        p.finir()
        self.assertEqual(ordre, ["accuse", "Reponse."])


class OllamaFluxTests(unittest.TestCase):
    def _lignes(self, morceaux, appels=None):
        lignes = [json.dumps({"message": {"content": m}, "done": False}).encode() for m in morceaux]
        if appels:
            lignes.append(json.dumps({"message": {"content": "", "tool_calls": appels}, "done": False}).encode())
        lignes.append(json.dumps({"message": {"content": ""}, "done": True}).encode())
        return lignes

    def _repondre(self, lignes, phrases):
        from core.llm import OllamaProvider

        class Rep:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def raise_for_status(self):
                pass

            def iter_lines(self):
                return iter(lignes)
        with patch("requests.post", return_value=Rep(), create=True), \
                patch("core.jeu.leger", return_value=False):
            return OllamaProvider().repondre("s", [{"role": "user", "content": "q"}], [],
                                             sur_texte=phrases.append)

    def test_texte_en_flux(self):
        phrases = []
        r = self._repondre(self._lignes(["Il fait beau à Nîmes aujourd'hui. ", "Profite de ta sortie !"]), phrases)
        self.assertEqual(phrases, ["Il fait beau à Nîmes aujourd'hui.", "Profite de ta sortie !"])
        self.assertEqual(r.stop_reason, "end")

    def test_appel_d_outil_pas_de_texte(self):
        phrases = []
        r = self._repondre(self._lignes([], [{"function": {"name": "meteo", "arguments": {}}}]), phrases)
        self.assertEqual(phrases, [])
        self.assertEqual(r.stop_reason, "tool_use")


if __name__ == "__main__":
    unittest.main()


class PreparationEnAvanceTests(unittest.TestCase):
    """Vu en vrai (2026-10-02) : voix hachee, un blanc entre chaque phrase le temps
    de sa synthese. La phrase suivante se prepare maintenant pendant la precedente."""

    def test_phrase_suivante_preparee_pendant_la_lecture(self):
        import threading
        import time
        from core.flux_parole import ParoleEnFlux
        journal, verrou = [], threading.Lock()

        def preparer(texte):
            with verrou:
                journal.append(("prep", texte))
            return texte.upper()

        def dire(audio):
            with verrou:
                journal.append(("debut", audio))
            time.sleep(0.15)
            with verrou:
                journal.append(("fin", audio))

        p = ParoleEnFlux(dire, preparer=preparer)
        p.phrase("premiere phrase assez longue.")
        p.phrase("deuxieme phrase assez longue.")
        p.finir(5)
        self.assertLess(journal.index(("prep", "deuxieme phrase assez longue.")),
                        journal.index(("fin", "PREMIERE PHRASE ASSEZ LONGUE.")))
        self.assertEqual([x for e, x in journal if e == "debut"],
                         ["PREMIERE PHRASE ASSEZ LONGUE.", "DEUXIEME PHRASE ASSEZ LONGUE."])

    def test_echec_de_preparation_ne_bloque_pas(self):
        from core.flux_parole import ParoleEnFlux
        dits = []

        def preparer(texte):
            if "casse" in texte:
                raise RuntimeError("piper")
            return texte

        p = ParoleEnFlux(dits.append, preparer=preparer)
        for t in ("une phrase qui casse ici.", "une phrase qui passe bien."):
            p.phrase(t)
        p.finir(5)
        self.assertEqual(dits, ["une phrase qui passe bien."])


class OralTests(unittest.TestCase):
    """Vu en vrai : Piper lisait « 18 h » « 18 ache » (on entendait « tache »)."""

    def test_heures_en_toutes_lettres(self):
        from core.oral import pour_l_oral
        cas = {"Rendez-vous à 18h30.": "Rendez-vous à 18 heures 30.",
               "Départ 18 h, retour 1 h.": "Départ 18 heures, retour 1 heure.",
               "Il est 9 h 05.": "Il est 9 heures 5.",
               "à 18:30": "à 18 heures 30", "0h00": "minuit",
               "Vent 25 km/h, 18 °C.": "Vent 25 kilomètres heure, 18 degrés.",
               "1 min et 3 min": "1 minute et 3 minutes", "Le 4x4": "Le 4x4"}
        for ecrit, oral in cas.items():
            self.assertEqual(pour_l_oral(ecrit), oral)


class NavigateurDemandeTests(unittest.TestCase):
    def test_recherche_dans_le_navigateur_nomme(self):
        from unittest.mock import patch
        from tools import navigateur
        with patch("core.plateforme.WINDOWS", False), \
                patch("tools.lanceur.trouver", return_value=("app", "Google Chrome", "com.google.Chrome")), \
                patch("core.plateforme.lancer") as lancer, patch("core.plateforme.ouvrir") as ouvrir:
            r = navigateur.browser_open(recherche="VTT enduro", navigateur="chrome")
        lancer.assert_called_once()
        self.assertEqual(lancer.call_args[0][0][:2], ["gtk-launch", "com.google.Chrome"])
        self.assertIn("VTT+enduro", lancer.call_args[0][0][2])
        ouvrir.assert_not_called()
        self.assertIn("Google Chrome", r)

    def test_navigateur_absent_dit_honnetement(self):
        from unittest.mock import patch
        from tools import navigateur
        with patch("core.plateforme.WINDOWS", False), \
                patch("tools.lanceur.trouver", return_value=None), \
                patch("core.plateforme.lancer"), patch("core.plateforme.ouvrir") as ouvrir:
            r = navigateur.browser_open(recherche="VTT", navigateur="brave")
        ouvrir.assert_called_once()
        self.assertIn("Brave n'est pas installe", r)

    def test_lancer_inconnu_dit_pas_installe(self):
        from unittest.mock import patch
        from tools import lanceur
        with patch.object(lanceur, "lancer", return_value=None):
            self.assertIn("n'est pas installe", lanceur.lancer_jeu("Brave"))
