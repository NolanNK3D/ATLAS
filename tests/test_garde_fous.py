"""Garde-fous contre les erreurs du petit modele (cas vus en vrai le 2026-10-01)."""
import unittest
from types import SimpleNamespace

from core import garde_fous as g
from core.conversation import nouveau_sujet, question_posee


class GardeFousTests(unittest.TestCase):
    def test_annonce_d_action_sans_outil(self):
        for texte in ("J'ai annulé ton rendez-vous chez le dentiste.", "C'est noté !",
                      "Rendez-vous ajouté pour jeudi.", "J’ai bien pris en compte tes horaires",
                      "Le travail est bien ajouté à ton agenda."):
            self.assertTrue(g.ANNONCE_ACTION.search(texte), texte)
        for texte in ("La capitale de l'Australie est Canberra.", "A quelle heure ?",
                      "Il fait 21 degres a Lyon."):
            self.assertFalse(g.ANNONCE_ACTION.search(texte), texte)

    def test_heure_dite(self):
        for texte in ("de 18h à 21h", "à 15 heures", "vers 9:30", "18h30", "a midi"):
            self.assertTrue(g.HEURE_DITE.search(texte), texte)
        for texte in ("Le 3 et le 4 octobre, une réunion projet", "demain", "ajoute le kiné"):
            self.assertFalse(g.HEURE_DITE.search(texte), texte)

    def test_jour_dit(self):
        self.assertEqual(g.jour_dit("Mets-moi du sport demain de 7h à 8h"), "demain")
        self.assertEqual(g.jour_dit("Et après-demain ?"), "apres-demain")
        self.assertEqual(g.jour_dit("le dentiste jeudi à 15h"), "jeudi")
        self.assertIsNone(g.jour_dit("le 3 et le 4 octobre"))
        self.assertIsNone(g.jour_dit("cette semaine"))
        self.assertIsNone(g.jour_dit("lundi ou mardi"))

    def test_corrections(self):
        a = g.corriger_date_evenement({"date": "2026-10-01", "heure": "7:00"}, "du sport demain a 7h")
        self.assertEqual(a["date"], "demain")
        a = g.corriger_jour({"periode": "vendredi"}, "periode", "Et après-demain ?")
        self.assertEqual(a["periode"], "apres-demain")
        a = g.corriger_jour({"jour": ""}, "jour", "Et demain ?")
        self.assertEqual(a["jour"], "demain")
        multi = {"date": "2026-10-03", "autres_dates": ["2026-10-04"]}
        self.assertEqual(g.corriger_date_evenement(multi, "le 3 et le 4 demain"), multi)

    def test_regrouper_deux_ajouts(self):
        b = lambda d: SimpleNamespace(type="tool_use", name="create_event", id=d,
                                      input={"titre": "Projet", "date": d, "heure": "18:00",
                                             "heure_fin": "21:00"})
        blocs = [b("2026-10-03"), b("2026-10-04")]
        sortie = g.regrouper_creations(blocs)
        self.assertEqual(len(sortie), 1)
        self.assertEqual(sortie[0].input["autres_dates"], ["2026-10-04"])

    def test_reponse_a_une_question_reste_dans_le_sujet(self):
        h = [{"role": "user", "content": "Ajoute du travail le 3 et le 4"},
             {"role": "assistant", "content": "A quelle heure ?"}]
        self.assertTrue(question_posee(h))
        self.assertFalse(nouveau_sujet("de 18h à 21h", "Ajoute dans mon agenda du travail", 10))
        self.assertFalse(nouveau_sujet("Hugo", "Rappelle-moi", 10, question_posee=True))
        self.assertTrue(nouveau_sujet("Mets de la musique", "Ajoute dans mon agenda", 10,
                                      question_posee=True))


class MeteoAgendaDatesTests(unittest.TestCase):
    def test_meteo_jours(self):
        from tools import meteo
        self.assertEqual(meteo._decalages(""), [])
        self.assertEqual(meteo._decalages("demain"), [1])
        self.assertEqual(meteo._decalages("après-demain"), [2])
        self.assertEqual(len(meteo._decalages("cette semaine")), 7)

    def test_periodes_agenda(self):
        import datetime as dt
        from tools import agenda
        auj = dt.date.today()
        d, f, _ = agenda._periode("après-demain")
        self.assertEqual(d.date(), auj + dt.timedelta(days=2))
        d, _, _ = agenda._periode("le 3 octobre")
        self.assertEqual((d.month, d.day), (10, 3))
        d, _, _ = agenda._periode("vendredi")
        self.assertEqual(d.weekday(), 4)

    def test_hermes_absent_masque(self):
        from unittest.mock import patch
        from core import registre
        registre.charger_outils()
        with patch.object(registre, "_hermes_ok", return_value=False):
            noms = {s["name"] for s in registre.schemas_api(local_seulement=True)}
        self.assertNotIn("deleguer_a_hermes", noms)
        self.assertNotIn("generer_script", noms)


class SuiteQuestionTests(unittest.TestCase):
    def test_question_au_milieu(self):
        h = [{"role": "user", "content": "Tu peux m'ajouter quelque chose a mon agenda ?"},
             {"role": "assistant", "content": "Oui. Quel evenement et quand ? Je te demanderai l'heure."}]
        self.assertTrue(question_posee(h))
        self.assertFalse(nouveau_sujet("Le 3 et le 4 octobre, une reunion projet",
                                       h[0]["content"], 10, question_posee=question_posee(h)))

    def test_pluie_samedi_est_de_la_meteo(self):
        from core.routage_intentions import modules_pour_phrase
        self.assertIn("meteo", modules_pour_phrase("Il va pleuvoir samedi ?"))


class TranscriptionTests(unittest.TestCase):
    def test_corrections(self):
        self.assertEqual(g.corriger_transcription("Mais le troisième mail à la corbeille"),
                         "Mets le troisième mail à la corbeille")
        self.assertEqual(g.corriger_transcription("Mais pause"), "Mets pause")
        self.assertEqual(g.corriger_transcription("Mais pourquoi ?"), "Mais pourquoi ?")

    def test_retient_avec_un_t(self):
        from tools.memoire import router_memorisation
        self.assertIsNotNone(router_memorisation("Retient que je roule en vélo électrique"))


class OrdreRecopieTests(unittest.TestCase):
    def test_ordres_recopies(self):
        for t in ("Mets le mail 3 à la corbeille.", "Sors-moi une idée.",
                  "Note cette idee : descente en forêt"):
            self.assertTrue(g.action_pretendue(t), t)
        for t in ("Canberra est la capitale.", "Il fait beau.", "Voici une idée : la descente"):
            self.assertFalse(g.action_pretendue(t), t)


class NomsPropresTests(unittest.TestCase):
    def test_corrections_ciblees(self):
        c = g.corriger_transcription
        self.assertEqual(c("Combien d'heures j'ai joué à descendez ?"), "Combien d'heures j'ai joué à Descenders ?")
        self.assertEqual(c("Descendez la poubelle"), "Descendez la poubelle")      # vrai mot : intact
        self.assertEqual(c("Ouvres braves"), "Ouvre Brave")
        self.assertEqual(c("Lance Far Crysis"), "Lance Far Cry")
        self.assertEqual(c("Il faut user ses pneus"), "Il faut user ses pneus")  # vrai mot : intact
        self.assertEqual(c("Anule le dentiste de jeudi"), "annule le dentiste de jeudi")


class NomOutilTests(unittest.TestCase):
    def test_nom_proche(self):
        noms = ["chercher_web", "chercher_images", "chercher_fichiers", "meteo"]
        self.assertEqual(g.nom_outil_proche("cherche_web", noms), "chercher_web")
        self.assertIsNone(g.nom_outil_proche("supprimer_tout", noms))
        self.assertIsNone(g.nom_outil_proche("chercher", noms))


class ExecutionNomProcheTests(unittest.TestCase):
    def test_registre_noms(self):
        from core import registre
        registre.charger_outils()
        self.assertIn("chercher_web", registre.noms())
        self.assertEqual(g.nom_outil_proche("cherche_web", registre.noms()), "chercher_web")


class JeuDansPhraseTests(unittest.TestCase):
    def test_jeu_dans_phrase(self):
        jeux = ["Descenders", "Far Cry 6", "Riders Republic"]
        self.assertEqual(g.jeu_dans_phrase("Lancerie des républiques", jeux), "Riders Republic")
        self.assertEqual(g.jeu_dans_phrase("Lance Rider Republic", jeux), "Riders Republic")
        self.assertEqual(g.jeu_dans_phrase("joue à far cry", jeux), "Far Cry 6")
        self.assertIsNone(g.jeu_dans_phrase("mets-moi de la musique", jeux))
        self.assertIsNone(g.jeu_dans_phrase("Quel temps fait-il demain ?", jeux))


class LancementColleTests(unittest.TestCase):
    def test_lance_colle_au_nom(self):
        c = g.corriger_transcription
        self.assertEqual(c("Lancerie des républiques"), "Lance Riders Republic")
        self.assertEqual(c("J'ai terminé ma session. Lanserie des republiques"),
                         "J'ai terminé ma session. Lance Riders Republic")
        self.assertEqual(c("L'Anse-Ridé Republic"), "Lance Riders Republic")
        self.assertEqual(c("La république française"), "La république française")


class FaisLePointTests(unittest.TestCase):
    def test_poing_et_pont(self):
        from core.garde_fous import corriger_transcription
        self.assertEqual(corriger_transcription("Je fais le pont vendredi"), "Je fais le pont vendredi")
        for dit in ("Fais le poing !", "fais le pont", "Fais-moi le poing", "Fait le pont."):
            self.assertIn("le point", corriger_transcription(dit))
        self.assertNotIn("point", corriger_transcription("On fait le pont de l'Ascension à vélo"))

    def test_point_va_au_brief(self):
        from core.routage_intentions import modules_pour_phrase
        self.assertIn("brief", modules_pour_phrase("Fais le point"))
