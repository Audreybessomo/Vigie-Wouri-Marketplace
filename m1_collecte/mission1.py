"""Mission 1 : module de collecte responsable.

Contient les règles communes à tous les composants de la Vigie : aucun composant ne contacte Wouri ou
Wikimedia Commons sans passer par lui.

Ce que le module fournit
  - configuration : charger_config() lit le .env (WOURI_URL, WOURI_GROUPE, WOURI_MOT_DE_PASSE, VIGIE_COURRIEL) ;
  - User-Agent : user_agent_wouri() « VigieWouri/1.0 (+CODE_GROUPE; courriel) », user_agent_commons() ;
  - robots.txt : Robots, lire_robots_wouri() (adresses interdites, Crawl-delay ; DELAI_PAR_DEFAUT sinon) ;
  - 429 et 503 : delai_retry_after(), ATTENTE_PAR_DEFAUT (5 s sans Retry-After), STATUTS_A_RETARDER ;
  - requêtes simultanées : MAX_SIMULTANEES (Wouri 2, Commons 3), creer_limiteur() ;
  - journal : ouvrir_bd(), enregistrer_requete() -> table requetes(source, url, statut, octets, duree_ms, date) ;
  - Portier : envoie une requête en appliquant toutes ces règles (creer_portier_wouri, creer_portier_commons).

Qui l'utilise
  - vigie.py (mission 6) : charger_config(), pour vérifier le .env une fois avant de lancer les étapes ;
  - m2_collecte/ (Scrapy) : reglages.py (User-Agent, Crawl-delay), intermediaires.py (Retry-After, 429/503,
    journal des requêtes), pipelines.py (base), araignee.py (adresse du site) ;
  - m3_rendu/ (Playwright) : regles.py (User-Agent, adresses interdites bloquées, journal des requêtes du
    navigateur), m3_captures.py (robots.txt et Crawl-delay), m3_espace_partenaire.py (Portier pour rejouer l'API
    du tableau de bord), stockage_m3.py (base) ;
  - m4_telechargement/ : telechargeur.py (robots.txt, User-Agent, limiteur, Retry-After, journal) et commons.py
    (User-Agent de Commons, au plus 3 requêtes simultanées, Retry-After, journal) ;
  - volet_cyber/telecharger_journaux.py : robots.txt, User-Agent, Retry-After, journal ;
  - tests : test_mission1.py (les règles), test_integration_modules.py (chaque composant passe bien par le
    module), test_m2_scrapy.py, test_m4_telechargement.py, test_volet_cyber.py.
Ne l'utilisent pas, car ils ne contactent ni Wouri ni Commons : m5_lecture (OCR des captures déjà prises),
volet_ia, volet_asi, optionnel_vision (modèle Ollama sur la machine).
"""
import os
import sqlite3
import time
import urllib.error 
import urllib.request
import asyncio
from datetime import datetime, timezone
from dataclasses import dataclass
from pathlib import Path
from urllib.robotparser import RobotFileParser
from typing import Mapping

from dotenv import load_dotenv

# ---------------------------------------------------------------
# 1. Configuration (lecture du .env)
# ---------------------------------------------------------------
VARIABLES = ["WOURI_URL", "WOURI_GROUPE", "WOURI_MOT_DE_PASSE", "VIGIE_COURRIEL"]


class ErreurConfig(Exception):
    """Une variable obligatoire manque ou est invalide."""


@dataclass(frozen=True)
class Config:
    url: str
    groupe: str
    mot_de_passe: str
    courriel: str


def lire_config(env: Mapping[str, str]) -> Config:
    manquantes = [v for v in VARIABLES if not env.get(v, "").strip()]
    if manquantes:
        raise ErreurConfig(
            "Variables manquantes dans le .env : " + ", ".join(manquantes)
        )
    courriel = env["VIGIE_COURRIEL"].strip()
    if "@" not in courriel:
        raise ErreurConfig("VIGIE_COURRIEL doit être une adresse courriel valide")
    return Config(
        url=env["WOURI_URL"].strip().rstrip("/"),
        groupe=env["WOURI_GROUPE"].strip(),
        mot_de_passe=env["WOURI_MOT_DE_PASSE"].strip(),
        courriel=courriel,
    )


def charger_config() -> Config:
    load_dotenv()
    return lire_config(os.environ)

# ---------------------------------------------------------------
# 2. User-Agents
# ---------------------------------------------------------------
def user_agent_wouri(cfg: Config) -> str:
    """Format imposé par le sujet : VigieWouri/1.0 (+CODE_GROUPE; courriel)."""
    return f"VigieWouri/1.0 (+{cfg.groupe}; {cfg.courriel})"


def user_agent_commons(cfg: Config) -> str:
    """Format de la politique Wikimedia : nom/version (contact)."""
    return f"VigieWouri/1.0 ({cfg.courriel})"

# ---------------------------------------------------------------
# 3. robots.txt
# ---------------------------------------------------------------
DELAI_PAR_DEFAUT = 1.0  # secondes, si le robots.txt n'impose rien


class AdresseInterdite(Exception):
    """L'adresse est interdite par le robots.txt : elle ne doit pas être demandée."""


class Robots:
    def __init__(self, texte: str, user_agent: str):
        self._ua = user_agent
        self._rp = RobotFileParser()
        self._rp.parse(texte.splitlines())

    def autorise(self, url: str) -> bool:
        return self._rp.can_fetch(self._ua, url)

    def verifier(self, url: str) -> None:
        if not self.autorise(url):
            raise AdresseInterdite(url)

    def delai(self) -> float:
        d = self._rp.crawl_delay(self._ua)
        return float(d) if d is not None else DELAI_PAR_DEFAUT

    # ---------------------------------------------------------------
# 4. Journal des requêtes (base vigie.db)
# ---------------------------------------------------------------
CHEMIN_BD = "donnees/vigie.db"


def ouvrir_bd(chemin: str = CHEMIN_BD) -> sqlite3.Connection:
    """Ouvre la base et crée la table requetes si elle n'existe pas."""
    if chemin != ":memory:":
        Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(chemin)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS requetes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source TEXT NOT NULL,
            url TEXT NOT NULL,
            statut INTEGER,
            octets INTEGER,
            duree_ms INTEGER,
            date TEXT NOT NULL
        )"""
    )
    conn.commit()
    return conn


def enregistrer_requete(conn, source, url, statut, octets, duree_ms) -> None:
    conn.execute(
        "INSERT INTO requetes (source, url, statut, octets, duree_ms, date) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (source, url, statut, octets, duree_ms,
         datetime.now(timezone.utc).isoformat(timespec="seconds")),
    )
    conn.commit()

# ---------------------------------------------------------------
# 5. Le portier : envoi poli des requêtes
# ---------------------------------------------------------------
ATTENTE_PAR_DEFAUT = 5.0  # secondes, après un 429/503 sans Retry-After
STATUTS_A_RETARDER = (429, 503)


@dataclass
class Reponse:
    statut: int
    entetes: dict  # clés en minuscules
    corps: bytes


def delai_retry_after(valeur) -> float:
    """Durée d'attente indiquée par Retry-After, ou 5 s si absent/illisible."""
    if valeur is None:
        return ATTENTE_PAR_DEFAUT
    try:
        return max(float(valeur), 0.0)
    except (TypeError, ValueError):
        return ATTENTE_PAR_DEFAUT  # par exemple une date : on reste prudent


def envoyer_urllib(url: str, headers: dict, timeout: float = 30) -> Reponse:
    """Vraie fonction réseau (bibliothèque standard)."""
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as rep:
            return Reponse(
                rep.status,
                {k.lower(): v for k, v in rep.headers.items()},
                rep.read(),
            )
    except urllib.error.HTTPError as e:  # 4xx et 5xx
        return Reponse(
            e.code,
            {k.lower(): v for k, v in e.headers.items()},
            e.read(),
        )


class Portier:
    def __init__(self, source, user_agent, conn, envoyer=envoyer_urllib,
                 robots=None, delai=None, dormir=time.sleep,
                 horloge=time.monotonic):
        self._source = source
        self._ua = user_agent
        self._conn = conn
        self._envoyer = envoyer
        self._robots = robots
        if delai is not None:
            self._delai = delai
        elif robots is not None:
            self._delai = robots.delai()
        else:
            self._delai = DELAI_PAR_DEFAUT
        self._dormir = dormir
        self._horloge = horloge
        self._pas_avant = 0.0  # on ne peut pas envoyer avant cet instant

    def requete(self, url: str) -> Reponse:
        if self._robots is not None:
            self._robots.verifier(url)  # interdit : rien n'est envoyé

        attente = self._pas_avant - self._horloge()
        if attente > 0:
            self._dormir(attente)

        debut = self._horloge()
        try:
            rep = self._envoyer(url, {"User-Agent": self._ua})
        except Exception:
            duree = int((self._horloge() - debut) * 1000)
            enregistrer_requete(self._conn, self._source, url, None, None, duree)
            self._pas_avant = self._horloge() + self._delai
            raise
        duree = int((self._horloge() - debut) * 1000)
        enregistrer_requete(
            self._conn, self._source, url, rep.statut, len(rep.corps), duree
        )

        if rep.statut in STATUTS_A_RETARDER:
            pause = delai_retry_after(rep.entetes.get("retry-after"))
        else:
            pause = self._delai
        self._pas_avant = self._horloge() + pause
        return rep

    def definir_robots(self, robots) -> None:
        """Applique un robots.txt (interdictions et délai) à ce portier."""
        self._robots = robots
        self._delai = robots.delai()

# ---------------------------------------------------------------
# 6. Assemblage : portiers prêts à l'emploi
# ---------------------------------------------------------------
class ErreurRobots(Exception):
    """Le robots.txt n'a pas pu être lu : on ne collecte pas dans le doute."""


def creer_portier_wouri(cfg, conn, envoyer=envoyer_urllib,
                        dormir=time.sleep, horloge=time.monotonic) -> Portier:
    portier = Portier("wouri", user_agent_wouri(cfg), conn, envoyer,
                      dormir=dormir, horloge=horloge)
    rep = portier.requete(cfg.url + "/robots.txt")
    if rep.statut == 200:
        texte = rep.corps.decode("utf-8", errors="replace")
    elif rep.statut == 404:
        texte = ""  # pas de robots.txt : aucune restriction
    else:
        raise ErreurRobots(f"robots.txt illisible (statut {rep.statut})")
    portier.definir_robots(Robots(texte, user_agent_wouri(cfg)))
    return portier


def lire_robots_wouri(cfg, conn, envoyer=envoyer_urllib) -> Robots:
    """Le robots.txt de Wouri, lu par une requête polie et journalisée. Sert aux composants qui n'envoient pas
    leurs requêtes par le portier : le navigateur piloté (mission 3) et le téléchargeur asynchrone (mission 4)
    l'utilisent pour refuser les adresses interdites et respecter le Crawl-delay."""
    return creer_portier_wouri(cfg, conn, envoyer)._robots


def creer_portier_commons(cfg, conn, envoyer=envoyer_urllib, delai=1.0,
                          dormir=time.sleep, horloge=time.monotonic) -> Portier:
    return Portier("commons", user_agent_commons(cfg), conn, envoyer,
                   delai=delai, dormir=dormir, horloge=horloge)

# ---------------------------------------------------------------
# 7. Limite de requêtes simultanées (pour le code asynchrone)
# ---------------------------------------------------------------
MAX_SIMULTANEES = {"wouri": 2, "commons": 3}  # le sujet impose au plus 3 pour Commons


def creer_limiteur(source: str) -> asyncio.Semaphore:
    """Un limiteur à utiliser avec « async with » autour de chaque requête."""
    return asyncio.Semaphore(MAX_SIMULTANEES[source])