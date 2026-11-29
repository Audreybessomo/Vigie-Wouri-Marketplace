"""Mission 1 : module de collecte responsable.

Contient les règles communes à tous les composants de la Vigie.
"""
import os
import sqlite3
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