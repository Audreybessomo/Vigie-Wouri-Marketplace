"""Volet cybersécurité : télécharger les journaux du serveur (espace partenaire) et le robots.txt.

Les journaux sont derrière la connexion de l'espace partenaire (« Journaux du serveur ») :
  /espace/journaux/acces-2026-11-14.log   journée du 14 novembre
  /espace/journaux/mes-acces.log          accès du groupe
Ils sont enregistrés dans donnees/journaux/, avec le robots.txt du site (utile à l'analyse).

Le téléchargement suit les règles de la mission 1 : User-Agent du groupe, robots.txt lu d'abord, délai
du Crawl-delay entre deux requêtes, Retry-After respecté (5 s au moins s'il manque, puis de plus en plus),
chaque requête enregistrée dans la table requetes. Il faut une connexion avec cookie de session,
ce que le module de la mission 1 ne propose pas encore : d'où ce petit client dédié.

Usage (le site doit tourner) : python cyber/telecharger_journaux.py
"""
import os
import re
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import httpx2
from dotenv import load_dotenv

RACINE = Path(__file__).resolve().parent.parent
DOSSIER = RACINE / "donnees" / "journaux"
JOURNAUX = "/espace/journaux/"
ESSAIS = 4


class ClientPoli:
    """Client HTTP qui applique les règles de collecte, avec une session (cookie) pour l'espace partenaire."""

    def __init__(self, base, user_agent, con, client=None, dormir=time.sleep):
        self.base, self.user_agent, self.con, self.dormir = base, user_agent, con, dormir
        self.client = client or httpx2.Client(timeout=30, follow_redirects=False)
        self.dernier = 0.0
        self.delai = 1.0
        self.robots = RobotFileParser()
        self.texte_robots = self._envoyer("GET", urljoin(base, "/robots.txt")).text
        self.robots.parse(self.texte_robots.splitlines())
        self.delai = float(self.robots.crawl_delay(user_agent) or 1.0)

    def requete(self, methode, chemin, **options):
        url = urljoin(self.base, chemin)
        if not self.robots.can_fetch(self.user_agent, url):
            raise PermissionError(f"adresse interdite par le robots.txt : {url}")
        for essai in range(1, ESSAIS + 1):
            reponse = self._envoyer(methode, url, **options)
            if reponse.status_code not in (429, 503) or essai == ESSAIS:
                return reponse
            valeur = reponse.headers.get("Retry-After", "")
            attente = float(valeur) if valeur.isdigit() else 5 * 2 ** (essai - 1)
            self.dernier = time.monotonic() + attente  # la requête suivante attendra d'autant
        return reponse

    def _envoyer(self, methode, url, **options):
        attente = self.dernier + self.delai - time.monotonic()
        if attente > 0:
            self.dormir(attente)
        debut = time.monotonic()
        reponse = self.client.request(methode, url, headers={"User-Agent": self.user_agent}, **options)
        self.dernier = time.monotonic()
        self.con.execute("CREATE TABLE IF NOT EXISTS requetes (source TEXT, url TEXT, statut INTEGER, "
                         "octets INTEGER, duree_ms INTEGER, date TEXT)")
        self.con.execute("INSERT INTO requetes VALUES ('wouri', ?, ?, ?, ?, ?)",
                         (url, reponse.status_code, len(reponse.content), round((self.dernier - debut) * 1000),
                          datetime.now().isoformat(timespec="seconds")))
        self.con.commit()
        return reponse


def telecharger(poli, groupe, mot_de_passe, dossier=DOSSIER):
    """Connexion à l'espace partenaire, puis téléchargement de chaque journal proposé. Renvoie les fichiers."""
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "robots.txt").write_text(poli.texte_robots, encoding="utf-8")
    formulaire = poli.requete("GET", "/espace/connexion").text
    csrf = re.search(r'name="csrf" value="([^"]+)"', formulaire)
    connexion = poli.requete("POST", "/espace/connexion", data={
        "csrf": csrf.group(1) if csrf else "", "identifiant": groupe, "mot_de_passe": mot_de_passe})
    if connexion.status_code not in (302, 303) or "connexion" in connexion.headers.get("Location", ""):
        raise RuntimeError("Connexion refusée : vérifier WOURI_GROUPE et WOURI_MOT_DE_PASSE dans .env")
    page = poli.requete("GET", JOURNAUX).text
    fichiers = []
    for lien in re.findall(r'href="([^"]+\.log)"', page):
        reponse = poli.requete("GET", lien)
        reponse.raise_for_status()
        fichier = dossier / Path(lien).name
        fichier.write_bytes(reponse.content)
        fichiers.append(fichier)
    return fichiers


if __name__ == "__main__":
    load_dotenv(RACINE / ".env")
    groupe, courriel = os.environ.get("WOURI_GROUPE", ""), os.environ.get("VIGIE_COURRIEL", "")
    if not (groupe and courriel and os.environ.get("WOURI_MOT_DE_PASSE")):
        sys.exit("À remplir dans .env : WOURI_GROUPE, WOURI_MOT_DE_PASSE et VIGIE_COURRIEL")
    con = sqlite3.connect(os.environ.get("VIGIE_BASE", RACINE / "donnees" / "vigie.db"))
    poli = ClientPoli(os.environ.get("WOURI_URL", "http://127.0.0.1:8000"),
                      f"VigieWouri/1.0 (+{groupe}; {courriel})", con)
    for fichier in telecharger(poli, groupe, os.environ["WOURI_MOT_DE_PASSE"]):
        print(f"{fichier.relative_to(RACINE)} : {fichier.stat().st_size} octets")
