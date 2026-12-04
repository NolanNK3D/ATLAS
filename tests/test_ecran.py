"""Tests de l'ecran graphique : cartes bornees, URL filtrees."""
import unittest
from unittest.mock import patch

from core import ecran


class EcranTests(unittest.TestCase):
    def test_url_non_http_rejetee(self):
        carte = ecran._nettoyer("images", {"titre": "x", "images": [
            {"image": "javascript:alert(1)", "miniature": ""},
            {"image": "https://exemple.fr/a.jpg", "lien": "data:text/html,x"}]})
        self.assertEqual(len(carte["images"]), 1)
        self.assertEqual(carte["images"][0]["lien"], "")

    def test_texte_borne(self):
        carte = ecran._nettoyer("texte", {"titre": "t" * 999, "contenu": "a" * 50000})
        self.assertEqual(len(carte["titre"]), 200)
        self.assertEqual(len(carte["contenu"]), ecran._MAX_TEXTE)

    def test_type_inconnu_ignore(self):
        self.assertFalse(ecran.montrer("script", contenu="x"))

    def test_brouillon_affiche_une_carte_mail(self):
        from tests.test_mail import faux_imap
        from tools import mail
        with patch.object(mail, "_mail_configure", return_value=True), \
                patch.object(mail.imaplib, "IMAP4_SSL", return_value=faux_imap()), \
                patch.object(mail.ecran, "montrer") as montrer:
            mail.creer_brouillon("Salut", destinataire="a@b.fr", sujet="Test")
        type_, = montrer.call_args.args
        self.assertEqual(type_, "mail")
        self.assertIn("non envoye", montrer.call_args.kwargs["statut"])


if __name__ == "__main__":
    unittest.main()
