"""Pipelines de la mission 2 : validation Pydantic (modèles de mission2.py), puis enregistrement dans SQLite.

Tables (base commune donnees/vigie.db, ou VIGIE_BASE), compatibles avec les missions 3 à 6 :
  annonces(id, titre, auteur, isbn, prix, etat, partenaire, publiee_le, url, jeton, date_collecte)
  partenaires(id, nom, adresse, depuis, nb_annonces, url, jeton, date_collecte)
  photos(annonce, url, largeur)                 partagée avec la mission 3
  photos_partenaires(partenaire, url, largeur)  photos de ville des pages partenaires
  controles(chemin, jeton, jour, source)        partagée avec les missions 3 à 5
  rejets(type, url, erreur, date)               annonces ou partenaires refusés par la validation
Les contraintes UNIQUE et « INSERT OR REPLACE / OR IGNORE » évitent les doublons si l'on relance le même jour.
"""
import logging
import os
from datetime import datetime

from pydantic import ValidationError
from scrapy.exceptions import DropItem

from m1_collecte import mission1
from m2_collecte.mission2 import Annonce, Partenaire

log = logging.getLogger("vigie.m2")
MODELES = {"annonce": Annonce, "partenaire": Partenaire}

SCHEMA = """
CREATE TABLE IF NOT EXISTS annonces (
    id TEXT NOT NULL, titre TEXT NOT NULL, auteur TEXT NOT NULL, isbn TEXT NOT NULL,
    prix INTEGER NOT NULL,              -- prix saisi par le partenaire (JSON-LD), en FCFA
    etat TEXT NOT NULL, partenaire TEXT NOT NULL, publiee_le TEXT, url TEXT NOT NULL,
    jeton TEXT NOT NULL, date_collecte TEXT NOT NULL,
    UNIQUE (id, date_collecte)
);
CREATE TABLE IF NOT EXISTS partenaires (
    id TEXT NOT NULL, nom TEXT NOT NULL, adresse TEXT, depuis TEXT, nb_annonces INTEGER,
    url TEXT NOT NULL, jeton TEXT NOT NULL, date_collecte TEXT NOT NULL,
    UNIQUE (id, date_collecte)
);
CREATE TABLE IF NOT EXISTS photos (
    annonce TEXT NOT NULL, url TEXT NOT NULL, largeur INTEGER,
    UNIQUE (annonce, url)
);
CREATE TABLE IF NOT EXISTS photos_partenaires (
    partenaire TEXT NOT NULL, url TEXT NOT NULL, largeur INTEGER,
    UNIQUE (partenaire, url)
);
CREATE TABLE IF NOT EXISTS controles (
    chemin TEXT NOT NULL, jeton TEXT NOT NULL, jour TEXT NOT NULL, source TEXT NOT NULL,
    UNIQUE (chemin, jour, source)
);
CREATE TABLE IF NOT EXISTS rejets (
    type TEXT NOT NULL, url TEXT, erreur TEXT NOT NULL, date TEXT NOT NULL
);
"""


def ouvrir(chemin=None):
    con = mission1.ouvrir_bd(chemin or os.environ.get("VIGIE_BASE", mission1.CHEMIN_BD))
    con.executescript(SCHEMA)
    return con


class _AvecBase:
    def __init__(self, con=None):
        self.con = con
        if con is not None:
            con.executescript(SCHEMA)

    def open_spider(self):
        if self.con is None:
            self.con = ouvrir()


class ValidationPipeline(_AvecBase):
    """Valide annonces et partenaires avec les modèles Pydantic ; un rejet est journalisé et enregistré."""

    def process_item(self, item):
        modele = MODELES.get(item["_type"])
        if modele is None:
            return item  # photos et jetons : rien à valider
        try:
            valide = modele(**{cle: valeur for cle, valeur in item.items() if cle != "_type"})
        except ValidationError as erreur:
            resume = "; ".join(f"{'.'.join(map(str, e['loc']))} : {e['msg']}" for e in erreur.errors())
            log.warning("%s rejeté (%s) : %s", item["_type"], item.get("url"), resume)
            self.con.execute("INSERT INTO rejets VALUES (?, ?, ?, ?)",
                             (item["_type"], item.get("url"), resume, datetime.now().isoformat(timespec="seconds")))
            self.con.commit()
            raise DropItem(resume)
        return {"_type": item["_type"], **valide.model_dump(mode="json")}


class SQLitePipeline(_AvecBase):
    TABLES = {"annonce": "annonces", "partenaire": "partenaires", "photo": "photos",
              "photo_partenaire": "photos_partenaires", "controle": "controles"}

    def process_item(self, item):
        donnees = {cle: valeur for cle, valeur in item.items() if cle != "_type"}
        if item["_type"] == "controle":
            donnees["jour"] = datetime.now().date().isoformat()
        verbe = "INSERT OR REPLACE" if item["_type"] in ("annonce", "partenaire") else "INSERT OR IGNORE"
        colonnes = ", ".join(donnees)
        self.con.execute(f"{verbe} INTO {self.TABLES[item['_type']]} ({colonnes}) "
                         f"VALUES ({', '.join(':' + c for c in donnees)})", donnees)
        self.con.commit()
        return item

    def close_spider(self):
        jour = datetime.now().date().isoformat()
        nb = self.con.execute("SELECT COUNT(*) FROM annonces WHERE date_collecte = ?", (jour,)).fetchone()[0]
        log.info("mission 2 : %d annonces enregistrées aujourd'hui", nb)
