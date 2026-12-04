"""Tests de la messagerie : brouillons Gmail, compte rendu, aucun envoi possible."""
import email
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from core import registre
from tools import mail

ORIGINAL = (b"From: Paul Martin <paul@exemple.fr>\r\nSubject: Devis borne\r\n"
            b"Date: Tue, 29 Sep 2026 10:00:00 +0200\r\nMessage-ID: <abc@exemple.fr>\r\n"
            b"Content-Type: text/html; charset=utf-8\r\n\r\n"
            b"<p>Bonjour, pouvez-vous m'envoyer le devis ?</p><style>x{}</style>")


def faux_imap():
    imap = MagicMock()
    imap.list.return_value = ("OK", [
        b'(\\HasNoChildren) "/" "INBOX"',
        b'(\\Drafts \\HasNoChildren) "/" "[Gmail]/Brouillons"',
    ])
    imap.uid.side_effect = lambda cmd, *a: (
        ("OK", [b"7 8"]) if cmd == "search" else ("OK", [(b"1", ORIGINAL)]))
    imap.append.return_value = ("OK", [b""])
    return imap


class MailTests(unittest.TestCase):
    def setUp(self):
        self.imap = faux_imap()
        patch.object(mail, "_mail_configure", return_value=True).start()
        patch.object(mail.imaplib, "IMAP4_SSL", return_value=self.imap).start()
        self.addCleanup(patch.stopall)

    def test_aucun_envoi_possible(self):
        source = Path(mail.__file__).read_text(encoding="utf-8")
        self.assertNotIn("smtplib", source)
        self.assertNotIn("envoyer_mail", {o.nom for o in registre.tous()})

    def test_brouillon_va_dans_le_dossier_brouillons(self):
        r = mail.creer_brouillon("Salut", destinataire="a@b.fr", sujet="Test")
        self.assertIn("rien n'a ete envoye", r)
        dossier, drapeaux, _, brut = self.imap.append.call_args.args
        self.assertEqual(dossier, '"[Gmail]/Brouillons"')
        self.assertEqual(drapeaux, "(\\Draft)")
        self.assertEqual(email.message_from_bytes(brut)["To"], "a@b.fr")

    def test_reponse_garde_le_fil(self):
        mail.compte_rendu_mails(2)
        mail.creer_brouillon("Voici le devis.", repondre_a=1)
        msg = email.message_from_bytes(self.imap.append.call_args.args[3])
        self.assertEqual(msg["To"], "paul@exemple.fr")
        self.assertEqual(msg["Subject"], "Re: Devis borne")
        self.assertEqual(msg["In-Reply-To"], "<abc@exemple.fr>")

    def test_compte_rendu_lit_le_html_sans_marquer_lu(self):
        r = mail.compte_rendu_mails(2)
        self.assertIn("Paul Martin", r)
        self.assertIn("pouvez-vous m'envoyer le devis", r)
        self.assertNotIn("<p>", r)
        fetchs = [c.args for c in self.imap.uid.call_args_list if c.args[0] == "fetch"]
        self.assertTrue(all("PEEK" in a[2] for a in fetchs))

    def test_modifier_brouillon_remplace_l_ancien_sans_envoyer(self):
        mail.creer_brouillon("Salut", destinataire="a@b.fr", sujet="Test")
        ancien_id = mail._DERNIER_BROUILLON["message_id"]
        self.imap.reset_mock()
        r = mail.modifier_brouillon(sujet="Nouvel objet")
        self.assertIn("rien n'a ete envoye", r)
        noms = [c[0] for c in self.imap.method_calls]
        # La nouvelle version est ecrite AVANT la suppression de l'ancienne.
        self.assertLess(noms.index("append"), noms.index("expunge"))
        nouveau = email.message_from_bytes(self.imap.append.call_args.args[3])
        self.assertEqual(nouveau["Subject"], "Nouvel objet")
        self.assertEqual(nouveau["To"], "a@b.fr")
        recherche = [c.args for c in self.imap.uid.call_args_list if c.args[0] == "search"]
        self.assertIn(ancien_id, recherche[-1])

    def test_outils_mail_disponibles_en_local(self):
        noms = {s["name"] for s in registre.schemas_api(local_seulement=True)}
        self.assertTrue({"compte_rendu_mails", "creer_brouillon", "mettre_a_la_corbeille",
                         "archiver_mail", "create_event", "delete_event"} <= noms)
        # La corbeille et l'agenda demandent toujours une confirmation.
        for nom in ("mettre_a_la_corbeille", "create_event", "delete_event"):
            self.assertTrue(registre.get(nom).confirmation, nom)


if __name__ == "__main__":
    unittest.main()
