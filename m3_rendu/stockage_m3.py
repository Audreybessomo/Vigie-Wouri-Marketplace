"""Enregistrement en base SQLite des résultats de la mission 3.
 
Trois tables (noms et colonnes imposés par le sujet) :
  captures(annonce, chemin, sha256, date, url, navigateur)
  photos(annonce, url, largeur)            partagée avec la mission 2
  controles(chemin, jeton, jour, source)   partagée avec la mission 2
Et une table pour le pas 3 (nom libre, le sujet dit seulement « enregistrées en base ») :
  statistiques(annonce, vues, clics, ajouts_panier, ventes, genere_le, jour)
 
« CREATE TABLE IF NOT EXISTS » : si la mission 2 a déjà créé la table, on ne la recrée pas.
Les contraintes UNIQUE + « INSERT OR IGNORE / OR REPLACE » évitent les doublons quand on
relance la Vigie le même jour (exigence de la mission 6).
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from m1_collecte import mission1  # noqa: E402  module commun de la mission 1
 
 
SCHEMA = """
CREATE TABLE IF NOT EXISTS captures (
    annonce    TEXT NOT NULL,
    chemin     TEXT NOT NULL UNIQUE,      -- une capture par annonce et par jour (le jour est dans le nom)
    sha256     TEXT NOT NULL,
    date       TEXT NOT NULL,
    url        TEXT NOT NULL,
    navigateur TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS photos (
    annonce TEXT NOT NULL,
    url     TEXT NOT NULL,
    largeur INTEGER,
    UNIQUE (annonce, url)
);
CREATE TABLE IF NOT EXISTS controles (
    chemin TEXT NOT NULL,
    jeton  TEXT NOT NULL,
    jour   TEXT NOT NULL,
    source TEXT NOT NULL,
    UNIQUE (chemin, jour, source)
);
CREATE TABLE IF NOT EXISTS statistiques (
    annonce       TEXT NOT NULL,
    vues          INTEGER,
    clics         INTEGER,
    ajouts_panier INTEGER,
    ventes        INTEGER,
    genere_le     TEXT,
    jour          TEXT NOT NULL,
    UNIQUE (annonce, jour)                -- une ligne par annonce et par jour
);
"""
 
 
def ouvrir():
    # Base commune (VIGIE_BASE, sinon donnees/vigie.db), ouverte par le module commun de la mission 1 :
    # la table requetes existe donc aussi, pour le journal des requêtes du navigateur.
    chemin = Path(os.environ.get("VIGIE_BASE", "donnees/vigie.db"))
    con = mission1.ouvrir_bd(str(chemin))
    con.executescript(SCHEMA)
    return con
 
 
def enregistrer_capture(con, c):
    # OR REPLACE : si on refait la capture le même jour, on garde la dernière
    con.execute("INSERT OR REPLACE INTO captures(annonce, chemin, sha256, date, url, navigateur) "
                "VALUES (:annonce, :chemin, :sha256, :date, :url, :navigateur)", c)
 
 
def enregistrer_photos(con, annonce, photos):
    con.executemany("INSERT OR IGNORE INTO photos(annonce, url, largeur) VALUES (?, ?, ?)",
                    [(annonce, url, largeur) for url, largeur in photos])
 
 
def enregistrer_controle(con, chemin, jeton, jour, source):
    con.execute("INSERT OR IGNORE INTO controles(chemin, jeton, jour, source) VALUES (?, ?, ?, ?)",
                (chemin, jeton, jour, source))
 
 
def enregistrer_statistiques(con, lignes, genere_le, jour):
    con.executemany(
        "INSERT OR REPLACE INTO statistiques(annonce, vues, clics, ajouts_panier, ventes, genere_le, jour) "
        "VALUES (:annonce, :vues, :clics, :ajouts_panier, :ventes, :genere_le, :jour)",
        [{**l, "genere_le": genere_le, "jour": jour} for l in lignes])
 