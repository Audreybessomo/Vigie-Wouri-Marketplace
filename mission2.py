"""Mission 2 : collecte des annonces, partenaires et photos.

Cette première partie ne fait que LIRE des pages HTML déjà téléchargées.
"""
import json
import re
import logging
import sqlite3
import asyncio

import scrapy
from scrapy.crawler import CrawlerProcess
from datetime import date
from typing import Literal
from pathlib import Path
from mission1 import (
    charger_config,
    creer_portier_wouri,
    delai_retry_after,
    enregistrer_requete,
    ouvrir_bd,
    user_agent_wouri,
)

from parsel import Selector
from pydantic import BaseModel, Field, ValidationError


# ---------------------------------------------------------------
# 1. Modèles de validation (Pydantic)
# ---------------------------------------------------------------
class Annonce(BaseModel):
    id: str = Field(pattern=r"^A\d{4}$")
    titre: str = Field(min_length=1)
    auteur: str = Field(min_length=1)
    isbn: str = Field(pattern=r"^\d{13}$")
    prix: int = Field(gt=0)
    etat: Literal["neuf", "bon état", "usé"]
    partenaire: str = Field(min_length=1)  # identifiant dans l'adresse
    publiee_le: date
    url: str
    jeton: str = Field(min_length=1)
    date_collecte: str


class Partenaire(BaseModel):
    id: str = Field(pattern=r"^P\d+$")
    nom: str = Field(min_length=1)
    adresse: str = Field(min_length=1)
    depuis: date
    nb_annonces: int = Field(ge=0)
    url: str
    jeton: str = Field(min_length=1)
    date_collecte: str


# ---------------------------------------------------------------
# 2. Lecture des pages
# ---------------------------------------------------------------
def _jeton(sel: Selector):
    return sel.css('meta[name="wouri-controle"]::attr(content)').get()


def lire_srcset(srcset: str) -> list:
    """'a.jpg 400w, b.jpg 800w' -> [('a.jpg', 400), ('b.jpg', 800)]"""
    return [(u, int(w)) for u, w in re.findall(r"(\S+)\s+(\d+)w", srcset or "")]


def _photos(sel: Selector, css_img: str) -> list:
    """Toutes les photos (toutes tailles) trouvées avec ce sélecteur, sans doublon."""
    vues = {}
    for img in sel.css(css_img):
        for url, largeur in lire_srcset(img.attrib.get("srcset", "")):
            vues[url] = largeur
        src = img.attrib.get("src")
        if src and src not in vues:
            vues[src] = None  # taille inconnue
    return list(vues.items())


def lire_liste(html: str) -> dict:
    sel = Selector(text=html)
    return {
        "jeton": _jeton(sel),
        "annonces": [
            {"id": c.attrib.get("data-id"),
             "url": c.css("h2 a::attr(href)").get()}
            for c in sel.css("li.carte")
        ],
        "suivante": sel.css('nav.pagination a[rel="next"]::attr(href)').get(),
    }


def lire_fiche(html: str, url: str, jour: str) -> dict:
    """Retourne {'annonce': dict à valider, 'photos': [(url, largeur), ...]}."""
    sel = Selector(text=html)
    ld = json.loads(sel.css('script[type="application/ld+json"]::text').get() or "{}")
    offre = ld.get("offers", {})
    lien = sel.css("p.vendeur a::attr(href)").get() or ""
    return {
        "annonce": {
            "id": sel.css("article.annonce::attr(data-id)").get(),
            "titre": ld.get("name"),
            "auteur": sel.css("p.auteur::text").get(),
            "isbn": ld.get("isbn"),
            "prix": offre.get("price"),
            "etat": offre.get("itemCondition"),
            "partenaire": lien.rstrip("/").rsplit("/", 1)[-1],
            "publiee_le": sel.xpath(
                '//th[normalize-space()="Publiée le"]/following-sibling::td/text()'
            ).get(),
            "url": url,
            "jeton": _jeton(sel),
            "date_collecte": jour,
        },
        "photos": _photos(sel, "article.annonce img"),
    }


def lire_partenaire(html: str, url: str, jour: str) -> dict:
    sel = Selector(text=html)
    texte_nb = sel.css("p.nb-annonces::text").get() or ""
    m = re.search(r"\d+", texte_nb)
    depuis = (sel.css("p.depuis::text").get() or "").strip()
    m_date = re.search(r"\d{4}-\d{2}-\d{2}", depuis)
    return {
        "partenaire": {
            "id": sel.css("section.partenaire::attr(data-id)").get(),
            "nom": sel.css("section.partenaire h1::text").get(),
            "adresse": sel.css("p.adresse::text").get(),
            "depuis": m_date.group(0) if m_date else None,
            "nb_annonces": int(m.group(0)) if m else None,
            "url": url,
            "jeton": _jeton(sel),
            "date_collecte": jour,
        },
        "photos": _photos(sel, ".photos-ville img"),
    }

# ---------------------------------------------------------------
# 3. Tables, journal des rejets et pipeline
# ---------------------------------------------------------------
rejets = logging.getLogger("vigie.rejets")


def configurer_journal_rejets(chemin: str = "donnees/rejets.log") -> None:
    """Écrit les rejets de validation dans un fichier (appelé une fois au démarrage)."""
    if any(isinstance(h, logging.FileHandler) for h in rejets.handlers):
        return
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    h = logging.FileHandler(chemin, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    rejets.addHandler(h)


def creer_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS annonces (
            id TEXT PRIMARY KEY,
            titre TEXT NOT NULL,
            auteur TEXT NOT NULL,
            isbn TEXT NOT NULL,
            prix INTEGER NOT NULL,
            etat TEXT NOT NULL,
            partenaire TEXT NOT NULL,
            publiee_le TEXT NOT NULL,
            url TEXT NOT NULL,
            date_collecte TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS partenaires (
            id TEXT PRIMARY KEY,
            nom TEXT NOT NULL,
            adresse TEXT NOT NULL,
            depuis TEXT NOT NULL,
            nb_annonces INTEGER NOT NULL,
            url TEXT NOT NULL,
            date_collecte TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS photos (
    annonce TEXT NOT NULL,
    url     TEXT NOT NULL,
    largeur INTEGER,
    UNIQUE (annonce, url)
);
        CREATE TABLE IF NOT EXISTS photos_partenaires (
    partenaire TEXT NOT NULL,
    url        TEXT NOT NULL,
    largeur    INTEGER,
    UNIQUE (partenaire, url)
);
        CREATE TABLE IF NOT EXISTS controles (
    chemin TEXT NOT NULL,
    jeton  TEXT NOT NULL,
    jour   TEXT NOT NULL,
    source TEXT NOT NULL,
    UNIQUE (chemin, jour, source)
);
        """
    )


class Stockage:
    """Valide les éléments lus et les enregistre dans vigie.db."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        creer_tables(conn)

    def enregistrer_jeton(self, chemin, jeton, jour, source="html") -> None:
        if not jeton:
            return
        self.conn.execute(
            "INSERT OR REPLACE INTO controles (chemin, jeton, jour, source) "
            "VALUES (?, ?, ?, ?)",
            (chemin, jeton, jour, source),
        )
        self.conn.commit()

    def enregistrer_liste(self, liste: dict, chemin: str, jour: str) -> None:
        self.enregistrer_jeton(chemin, liste["jeton"], jour)

    def enregistrer_fiche(self, brut: dict) -> bool:
        """True si l'annonce est valide et enregistrée, False si elle est rejetée."""
        donnees = brut["annonce"]
        # Le jeton est enregistré même si l'annonce est rejetée : il a été rencontré.
        self.enregistrer_jeton(donnees.get("url"), donnees.get("jeton"),
                               donnees.get("date_collecte"))
        try:
            a = Annonce(**donnees)
        except ValidationError as e:
            rejets.warning("Annonce rejetée %s : %s", donnees.get("url"), e)
            return False
        self.conn.execute(
            "INSERT OR REPLACE INTO annonces (id, titre, auteur, isbn, prix, etat, "
            "partenaire, publiee_le, url, date_collecte) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (a.id, a.titre, a.auteur, a.isbn, a.prix, a.etat, a.partenaire,
             a.publiee_le.isoformat(), a.url, a.date_collecte),
        )
        for url, largeur in brut["photos"]:
            self.conn.execute(
                "INSERT OR IGNORE INTO photos (annonce, url, largeur) VALUES (?, ?, ?)",
                (a.id, url, largeur),
            )
        self.conn.commit()
        return True

    def enregistrer_partenaire(self, brut: dict) -> bool:
        donnees = brut["partenaire"]
        self.enregistrer_jeton(donnees.get("url"), donnees.get("jeton"),
                               donnees.get("date_collecte"))
        try:
            p = Partenaire(**donnees)
        except ValidationError as e:
            rejets.warning("Partenaire rejeté %s : %s", donnees.get("url"), e)
            return False
        self.conn.execute(
            "INSERT OR REPLACE INTO partenaires (id, nom, adresse, depuis, nb_annonces, "
            "url, date_collecte) VALUES (?,?,?,?,?,?,?)",
            (p.id, p.nom, p.adresse, p.depuis.isoformat(), p.nb_annonces, p.url,
             p.date_collecte),
        )
        for url, largeur in brut["photos"]:
            self.conn.execute(
                "INSERT OR IGNORE INTO photos_partenaires (partenaire, url, largeur) "
                "VALUES (?, ?, ?)",
                (p.id, url, largeur),
            )
        self.conn.commit()
        return True

# ---------------------------------------------------------------
# 4. Collecte avec Scrapy
# ---------------------------------------------------------------
MAX_ESSAIS = 3


def reglages(cfg, delai: float) -> dict:
    return {
        "USER_AGENT": user_agent_wouri(cfg),
        "ROBOTSTXT_OBEY": True,
        "CONCURRENT_REQUESTS": 1,
        "DOWNLOAD_DELAY": delai,
        "RANDOMIZE_DOWNLOAD_DELAY": False,
        "DOWNLOAD_TIMEOUT": 30,
        "RETRY_ENABLED": False,
        "COOKIES_ENABLED": False,
        "TELNETCONSOLE_ENABLED": False,
        "TWISTED_REACTOR": "twisted.internet.asyncioreactor.AsyncioSelectorReactor",
        "DOWNLOADER_MIDDLEWARES": {"mission2.MiddlewareJournal": 543},
        "ITEM_PIPELINES": {"mission2.PipelineStockage": 300},
        "LOG_LEVEL": "INFO",
    }


class MiddlewareJournal:
    """Journalise chaque requête dans `requetes` et respecte Retry-After (429/503)."""

    def __init__(self, conn=None):
        self.conn = conn if conn is not None else ouvrir_bd()

    async def process_response(self, request, response, spider=None):
        duree = int(request.meta.get("download_latency", 0) * 1000)
        enregistrer_requete(self.conn, "wouri", response.url, response.status,
                            len(response.body), duree)
        if response.status in (429, 503):
            essais = request.meta.get("essais_vigie", 0)
            if essais < MAX_ESSAIS:
                valeur = response.headers.get("Retry-After")
                await asyncio.sleep(delai_retry_after(valeur.decode() if valeur else None))
                nouvelle = request.copy()
                nouvelle.dont_filter = True
                nouvelle.meta["essais_vigie"] = essais + 1
                return nouvelle
        return response

    def process_exception(self, request, exception, spider=None):
        enregistrer_requete(self.conn, "wouri", request.url, None, None, 0)
        return None


class PipelineStockage:
    """Valide les éléments produits par le spider et les enregistre dans vigie.db."""

    def __init__(self, conn=None):
        self.stockage = Stockage(conn) if conn is not None else None

    def open_spider(self, spider=None):
        if self.stockage is None:
            self.stockage = Stockage(ouvrir_bd())

    def process_item(self, item, spider=None):
        genre = item["type"]
        if genre == "liste":
            self.stockage.enregistrer_liste(item["liste"], item["chemin"], item["jour"])
        elif genre == "fiche":
            self.stockage.enregistrer_fiche(item["brut"])
        elif genre == "partenaire":
            self.stockage.enregistrer_partenaire(item["brut"])
        return item


class SpiderWouri(scrapy.Spider):
    name = "wouri"

    def __init__(self, cfg, jour, **kwargs):
        super().__init__(**kwargs)
        self.cfg = cfg
        self.jour = jour

    def chemin(self, response) -> str:
        return response.url.replace(self.cfg.url, "")

    async def start(self):
        yield scrapy.Request(self.cfg.url + "/annonces/", callback=self.parse_liste)
        yield scrapy.Request(self.cfg.url + "/partenaires/", callback=self.parse_partenaires)

    def parse_liste(self, response):
        liste = lire_liste(response.text)
        yield {"type": "liste", "liste": liste,
               "chemin": self.chemin(response), "jour": self.jour}
        for a in liste["annonces"]:
            yield response.follow(a["url"], callback=self.parse_fiche)
        if liste["suivante"]:
            yield response.follow(liste["suivante"], callback=self.parse_liste)

    def parse_fiche(self, response):
        yield {"type": "fiche",
               "brut": lire_fiche(response.text, self.chemin(response), self.jour)}

    def parse_partenaires(self, response):
        yield {"type": "liste", "liste": {"jeton": _jeton(response)},
               "chemin": self.chemin(response), "jour": self.jour}
        for href in response.css("ul.partenaires a::attr(href)").getall():
            yield response.follow(href, callback=self.parse_partenaire)

    def parse_partenaire(self, response):
        yield {"type": "partenaire",
               "brut": lire_partenaire(response.text, self.chemin(response), self.jour)}


def lancer() -> None:
    cfg = charger_config()
    configurer_journal_rejets()
    portier = creer_portier_wouri(cfg, ouvrir_bd())  # lit le robots.txt (requête journalisée)
    process = CrawlerProcess(reglages(cfg, portier.delai))
    process.crawl(SpiderWouri, cfg=cfg, jour=date.today().isoformat())
    process.start()


if __name__ == "__main__":
    lancer()