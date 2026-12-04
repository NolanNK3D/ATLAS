"""Tests de la lecture d'agenda par adresse iCal secrete (sans OAuth)."""
import datetime as dt
import unittest
from unittest.mock import MagicMock, patch

from tools import agenda

DEMAIN = dt.date.today() + dt.timedelta(days=1)
ICS = f"""BEGIN:VCALENDAR
VERSION:2.0
X-WR-CALNAME:Perso
BEGIN:VEVENT
UID:1
DTSTART:{DEMAIN:%Y%m%d}T090000Z
DTEND:{DEMAIN:%Y%m%d}T100000Z
SUMMARY:Sortie velo avec Sam
END:VEVENT
BEGIN:VEVENT
UID:2
DTSTART;VALUE=DATE:{dt.date.today():%Y%m%d}
RRULE:FREQ=DAILY;COUNT=5
SUMMARY:Montage video
END:VEVENT
END:VCALENDAR
""".encode()


class AgendaIcalTests(unittest.TestCase):
    def test_demain_avec_evenement_recurrent(self):
        rep = MagicMock()
        rep.__enter__.return_value.read.return_value = ICS
        valeurs = {"agenda.ical": ["https://calendar.google.com/secret/basic.ics"]}
        with patch.object(agenda, "reglage", side_effect=lambda c, d=None: valeurs.get(c, d)), \
                patch("urllib.request.urlopen", return_value=rep):
            r = agenda.get_events("demain")
        self.assertIn("Sortie velo avec Sam", r)
        self.assertIn("Montage video", r)       # repetition quotidienne

    def test_message_d_aide_sans_configuration(self):
        with patch.object(agenda, "reglage", side_effect=lambda c, d=None: d), \
                patch.object(agenda, "_service", side_effect=FileNotFoundError("absent")):
            self.assertIn("Adresse secrete au format iCal", agenda.get_events())


if __name__ == "__main__":
    unittest.main()
