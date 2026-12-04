"""Texte ecrit -> texte a prononcer.

Vu en vrai (2026-10-02) : Piper lisait « 18 h » comme « 18 ache » (on entendait
« tache » au lieu d'« heure »). Les abreviations sont donc ecrites en toutes lettres
juste avant la synthese vocale ; le texte affiche ne change pas.
"""
import re

# « 18 h 30 », « 18h30 », « 9h05 », « 18 h », « 1 h » (pas « 4h » dans un mot).
_HEURE = re.compile(r"\b(\d{1,2})(?:\s?h\s?(\d{2})?\b(?![/\w])|:(\d{2})\b)")
_REMPLACEMENTS = (
    (re.compile(r"(\d)\s?km/h\b"), r"\1 kilomètres heure"),
    (re.compile(r"(\d)\s?°\s?C\b"), r"\1 degrés"),
    (re.compile(r"(\d)\s?°"), r"\1 degrés"),
    (re.compile(r"(\d)\s?%"), r"\1 pour cent"),
    (re.compile(r"\b1\s?min\b"), "1 minute"),
    (re.compile(r"(\d)\s?min\b"), r"\1 minutes"),
    (re.compile(r"(\d)\s?km\b"), r"\1 kilomètres"),
)


def _heure(m):
    heures, minutes = int(m.group(1)), m.group(2) or m.group(3)
    if heures == 0 and m.group(3) is None and not minutes:
        return "minuit"
    texte = "minuit" if heures == 0 else f"{heures} {'heure' if heures == 1 else 'heures'}"
    if minutes and minutes != "00":
        texte += f" {int(minutes)}"
    return texte


def pour_l_oral(texte):
    texte = str(texte or "")
    for motif, remplacement in _REMPLACEMENTS:
        texte = motif.sub(remplacement, texte)
    return _HEURE.sub(_heure, texte)
