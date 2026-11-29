"""Mission 1 : module de collecte responsable.

Contient les règles communes à tous les composants de la Vigie.
"""
import os
from dataclasses import dataclass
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