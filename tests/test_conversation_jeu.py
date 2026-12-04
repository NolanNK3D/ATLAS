"""Changement de sujet, mode jeu (processeur) : sans reseau ni Ollama."""
import unittest
from unittest.mock import patch

from core import conversation, jeu


class SujetTests(unittest.TestCase):
    def test_changements_de_sujet(self):
        cas = [
            ("Quel temps fait-il a Lyon ?", "Lis mes mails", True),
            ("Mets de la musique", "Quel temps fait-il", True),
            ("Donne-moi une idee de video VTT", "Lis mes mails", True),
            ("Qu'est-ce qui se passe dans l'IA ?", "Mets pause", True),
        ]
        for question, avant, attendu in cas:
            self.assertEqual(conversation.nouveau_sujet(question, avant, 10), attendu, question)

    def test_suites_de_conversation(self):
        cas = [
            ("Et le deuxieme ?", "Lis mes mails"),
            ("Resume-le", "Lis mes mails"),
            ("Supprime le troisieme", "Lis mes mails"),
            ("Pourquoi ?", "Donne-moi une idee de video"),
            ("Fais un brouillon de mail avec cette idee", "Donne-moi une idee de video VTT"),
            ("Pourquoi les gens aiment autant le chocolat ?", "Raconte-moi une blague"),
        ]
        for question, avant in cas:
            self.assertFalse(conversation.nouveau_sujet(question, avant, 10), question)

    def test_longue_pause_et_premier_tour(self):
        self.assertTrue(conversation.nouveau_sujet("Et le deuxieme ?", "Lis mes mails", 600))
        self.assertFalse(conversation.nouveau_sujet("Lis mes mails", "", None))

    def test_compacter_retire_les_outils(self):
        h = [{"role": "user", "content": "Lis mes mails"},
             {"role": "assistant", "content": [object()]},
             {"role": "user", "content": [{"type": "tool_result", "content": "..."}]},
             {"role": "assistant", "content": "Tu as 3 mails."}]
        conversation.compacter(h)
        self.assertEqual([m["content"] for m in h], ["Lis mes mails", "Tu as 3 mails."])


class ModeJeuTests(unittest.TestCase):
    def setUp(self):
        jeu._CACHE[:] = [0.0, None]

    def test_etat_selon_drapeau(self):
        with patch.object(jeu, "DRAPEAU_LEGER") as leger, patch.object(jeu, "DRAPEAU_PAUSE") as pause:
            leger.exists.return_value, pause.exists.return_value = True, False
            self.assertEqual(jeu.etat(), "leger")
            jeu._CACHE[:] = [0.0, None]
            leger.exists.return_value, pause.exists.return_value = False, True
            self.assertTrue(jeu.en_pause())
            jeu._CACHE[:] = [0.0, None]
            pause.exists.return_value = False
            self.assertIsNone(jeu.etat())

    def test_consigne_stable_sans_heure(self):
        # L'heure changerait a chaque minute et casserait le cache du processeur.
        self.assertNotIn(" h ", jeu.consigne())

    def test_requete_ollama_sur_petit_modele(self):
        from core.llm import OllamaProvider
        envoye = {}

        class Rep:
            def raise_for_status(self):
                pass

            def json(self):
                return {"message": {"content": "ok"}}

        def faux_post(url, timeout, json):
            envoye.update(json)
            return Rep()

        with patch.object(jeu, "leger", return_value=True), \
                patch("requests.post", side_effect=faux_post, create=True):
            OllamaProvider().repondre("systeme", [{"role": "user", "content": "salut"}], [])
        self.assertEqual(envoye["model"], jeu.modele())
        self.assertIn("num_thread", envoye["options"])
        self.assertFalse(envoye["think"])


if __name__ == "__main__":
    unittest.main()


class AppelEnTexteTests(unittest.TestCase):
    def test_conversion(self):
        from core.llm import OllamaProvider
        f = OllamaProvider._appel_en_texte
        self.assertEqual(f('Noter{"contenu": "idee", "categorie": "idees"}', ["noter"]),
                         ("noter", {"contenu": "idee", "categorie": "idees"}))
        self.assertEqual(f('mettre_a_la_corbeille({"numero": 3})', ["mettre_a_la_corbeille"]),
                         ("mettre_a_la_corbeille", {"numero": 3}))
        self.assertIsNone(f('Voici {"a": 1}', ["noter"]))
        self.assertIsNone(f('inconnu{"a": 1}', ["noter"]))
