"""Memoire long terme d'ATLAS : base SQLite locale (memoire.db).

Une table `souvenirs` : preferences, personnes, projets, faits. Chaque ligne a un
identifiant unique (uuid) et des dates : la base est prete pour une future
synchronisation (ex. projets vers Supabase pour les partager entre PC), sans
dependre d'un service en ligne aujourd'hui.

L'API historique (charger / sauver / texte_pour_systeme, structure
{preferences, people, projects, facts}) est conservee : jarvis14 et les outils
continuent de fonctionner. L'ancien memory.json est importe au premier lancement
puis renomme memory.json.importe.
"""
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BASE = RACINE / "memoire.db"
FICHIER = RACINE / "memory.json"          # ancien format (import unique)
ANCIEN = RACINE / "memoire.json"          # tres ancien format (liste de faits)

_CLES = ("preferences", "people", "projects", "facts")
_VERROU = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS souvenirs (
    id        TEXT PRIMARY KEY,           -- uuid : identifiant stable (synchro future)
    categorie TEXT NOT NULL CHECK (categorie IN ('preferences','people','projects','facts')),
    cle       TEXT NOT NULL DEFAULT '',   -- etiquette (nom du proche, du projet...) ; '' pour un fait
    contenu   TEXT NOT NULL,
    cree      REAL NOT NULL,              -- horodatage unix
    maj       REAL NOT NULL,
    source    TEXT NOT NULL DEFAULT 'atlas'
);
CREATE INDEX IF NOT EXISTS idx_souvenirs_cat ON souvenirs (categorie, cle);
"""


def _vide():
    return {"preferences": {}, "people": {}, "projects": {}, "facts": []}


def _normaliser(donnees):
    """Garantit les 4 cles avec le bon type."""
    m = _vide()
    if isinstance(donnees, dict):
        for cle in ("preferences", "people", "projects"):
            v = donnees.get(cle)
            if isinstance(v, dict):
                m[cle] = v
        faits = donnees.get("facts")
        if isinstance(faits, list):
            m["facts"] = faits
    return m


def _connexion():
    con = sqlite3.connect(BASE, timeout=5)
    con.executescript(SCHEMA)
    return con


def _importer_json(con):
    """Importe memory.json (ou memoire.json) une seule fois, puis le renomme."""
    donnees = None
    for chemin in (FICHIER, ANCIEN):
        if chemin.exists():
            try:
                brut = json.loads(chemin.read_text(encoding="utf-8"))
                donnees = brut if chemin == FICHIER else {"facts": brut.get("faits", [])}
                chemin.rename(chemin.with_name(chemin.name + ".importe"))
            except (OSError, ValueError, AttributeError):
                pass
            break
    if donnees:
        _ecrire(con, _normaliser(donnees))


def _ecrire(con, memoire):
    """Remplace le contenu par `memoire` en gardant id et date de creation des lignes inchangees."""
    maintenant = time.time()
    existants = {(c, k, v): (i, cr) for i, c, k, v, cr in
                 con.execute("SELECT id, categorie, cle, contenu, cree FROM souvenirs")}
    voulus = []
    for cat in ("preferences", "people", "projects"):
        for cle, val in memoire[cat].items():
            voulus.append((cat, str(cle), str(val)))
    for fait in memoire["facts"]:
        voulus.append(("facts", "", str(fait)))
    garder = set()
    for cat, cle, val in voulus:
        if (cat, cle, val) in existants:
            garder.add(existants[(cat, cle, val)][0])
            continue
        # meme etiquette, contenu modifie : on met a jour la ligne (meme id)
        ancien = None if cat == "facts" else con.execute(
            "SELECT id FROM souvenirs WHERE categorie=? AND cle=?", (cat, cle)).fetchone()
        if ancien:
            con.execute("UPDATE souvenirs SET contenu=?, maj=? WHERE id=?",
                        (val, maintenant, ancien[0]))
            garder.add(ancien[0])
        else:
            nouvel_id = str(uuid.uuid4())
            con.execute("INSERT INTO souvenirs VALUES (?,?,?,?,?,?,?)",
                        (nouvel_id, cat, cle, val, maintenant, maintenant, "atlas"))
            garder.add(nouvel_id)
    for i, *_ in con.execute("SELECT id FROM souvenirs").fetchall():
        if i not in garder:
            con.execute("DELETE FROM souvenirs WHERE id=?", (i,))
    con.commit()


def charger():
    """Memoire au format historique {preferences, people, projects, facts}."""
    with _VERROU:
        con = _connexion()
        try:
            if not con.execute("SELECT 1 FROM souvenirs LIMIT 1").fetchone():
                _importer_json(con)
            m = _vide()
            for cat, cle, contenu in con.execute(
                    "SELECT categorie, cle, contenu FROM souvenirs ORDER BY cree"):
                if cat == "facts":
                    m["facts"].append(contenu)
                else:
                    m[cat][cle] = contenu
            return m
        finally:
            con.close()


def sauver(memoire):
    with _VERROU:
        con = _connexion()
        try:
            _ecrire(con, _normaliser(memoire))
        finally:
            con.close()


def nombre():
    """Nombre de souvenirs enregistres."""
    with _VERROU:
        con = _connexion()
        try:
            return con.execute("SELECT COUNT(*) FROM souvenirs").fetchone()[0]
        finally:
            con.close()


def texte_pour_systeme(memoire):
    """Resume la memoire pour l'injecter dans la consigne systeme."""
    parties = []
    if memoire.get("preferences"):
        parties.append("Preferences : " + " ; ".join(
            f"{k} = {v}" for k, v in memoire["preferences"].items()))
    if memoire.get("people"):
        parties.append("Personnes : " + " ; ".join(
            f"{k} = {v}" for k, v in memoire["people"].items()))
    if memoire.get("projects"):
        parties.append("Projets : " + " ; ".join(
            f"{k} = {v}" for k, v in memoire["projects"].items()))
    if memoire.get("facts"):
        parties.append("Faits : " + " ; ".join(memoire["facts"]))
    if not parties:
        return ""
    return ("\n\nCe que tu sais deja sur l'utilisateur "
            "(ne le recite pas spontanement, sers-t'en) :\n" + "\n".join(parties))
