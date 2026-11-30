"""Volet cybersécurité : télécharger les journaux du serveur (espace partenaire) et le robots.txt.

Les journaux sont derrière la connexion de l'espace partenaire (« Journaux du serveur ») :
  /espace/journaux/acces-2026-11-14.log   journée du 14 novembre
  /espace/journaux/mes-acces.log          accès du groupe
Ils sont enregistrés dans donnees/journaux/, avec le robots.txt du site (utile à l'analyse).

Les règles viennent du module commun de la mission 1 (m1_collecte/mission1.py) : configuration du .env, User-Agent
du groupe, robots.txt (adresses interdites et Crawl-delay), attente après un 429 ou un 503 (Retry-After,
5 s au moins s'il manque), et enregistrement de chaque requête dans la table requetes. Le portier de la
mission 1 n'envoie que des GET sans cookie : la connexion (POST du formulaire, puis cookie de session)
est donc faite par ce petit client, qui applique ces mêmes règles.

Usage (le site doit tourner) : python volet_cyber/telecharger_journaux.py
"""
import os
import re
import sys
import time
from pathlib import Path

import httpx2

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from m1_collecte import mission1  # noqa: E402  module commun de la mission 1

DOSSIER = RACINE / "donnees" / "journaux"
JOURNAUX = "/espace/journaux/"
ESSAIS = 4


class ClientPoli:
    """Client HTTP avec une session (cookie) pour l'espace partenaire, soumis aux règles de la mission 1."""

    def __init__(self, cfg, con, client=None, dormir=time.sleep):
        self.cfg, self.con, self.dormir = cfg, con, dormir
        self.user_agent = mission1.user_agent_wouri(cfg)
        self.client = client or httpx2.Client(timeout=30, follow_redirects=False)
        self.pas_avant = 0.0
        self.delai = mission1.DELAI_PAR_DEFAUT
        reponse = self._envoyer("GET", cfg.url + "/robots.txt")  # lu avant toute autre requête
        self.texte_robots = reponse.text if reponse.status_code == 200 else ""
        self.robots = mission1.Robots(self.texte_robots, self.user_agent)
        self.delai = self.robots.delai()

    def requete(self, methode, chemin, **options):
        url = self.cfg.url + chemin if chemin.startswith("/") else chemin
        self.robots.verifier(url)  # adresse interdite : mission1.AdresseInterdite, rien n'est envoyé
        for essai in range(1, ESSAIS + 1):
            reponse = self._envoyer(methode, url, **options)
            if reponse.status_code not in mission1.STATUTS_A_RETARDER or essai == ESSAIS:
                return reponse
            valeur = reponse.headers.get("retry-after")
            attente = (mission1.delai_retry_after(valeur) if valeur
                       else mission1.ATTENTE_PAR_DEFAUT * 2 ** (essai - 1))  # de plus en plus sans Retry-After
            self.pas_avant = time.monotonic() + attente
        return reponse

    def _envoyer(self, methode, url, **options):
        attente = self.pas_avant - time.monotonic()
        if attente > 0:
            self.dormir(attente)
        debut = time.monotonic()
        reponse = self.client.request(methode, url, headers={"User-Agent": self.user_agent}, **options)
        duree_ms = int((time.monotonic() - debut) * 1000)
        mission1.enregistrer_requete(self.con, "wouri", url, reponse.status_code, len(reponse.content), duree_ms)
        self.pas_avant = time.monotonic() + self.delai
        return reponse


def telecharger(poli, dossier=DOSSIER):
    """Connexion à l'espace partenaire, puis téléchargement de chaque journal proposé. Renvoie les fichiers."""
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / "robots.txt").write_text(poli.texte_robots, encoding="utf-8")
    formulaire = poli.requete("GET", "/espace/connexion").text
    csrf = re.search(r'name="csrf" value="([^"]+)"', formulaire)
    connexion = poli.requete("POST", "/espace/connexion", data={
        "csrf": csrf.group(1) if csrf else "", "identifiant": poli.cfg.groupe,
        "mot_de_passe": poli.cfg.mot_de_passe})
    if connexion.status_code not in (302, 303) or "connexion" in connexion.headers.get("location", ""):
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
    try:
        cfg = mission1.charger_config()
    except mission1.ErreurConfig as erreur:
        sys.exit(str(erreur))
    con = mission1.ouvrir_bd(os.environ.get("VIGIE_BASE", str(RACINE / mission1.CHEMIN_BD)))
    for fichier in telecharger(ClientPoli(cfg, con)):
        print(f"{fichier.relative_to(RACINE)} : {fichier.stat().st_size} octets")
