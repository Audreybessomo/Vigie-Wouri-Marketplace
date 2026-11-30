"""Mission 6 : la Vigie se lance par une seule commande.

    python vigie.py              exécution complète (le site doit tourner)
    python vigie.py --vider      repartir d'une base vide (soutenance : nouveau code de groupe)
    python vigie.py --sans commons --sans journaux    sauter certaines étapes

Les étapes s'enchaînent dans l'ordre : collecte (mission 2), captures et espace partenaire (mission 3),
téléchargements, Commons et analyse des images (mission 4), lecture des captures (mission 5), journaux
du serveur (volet cyber), puis le rapport. Chaque étape est le programme de la mission concernée, lancé
dans un processus à part : une étape en échec (ou pas encore écrite) est journalisée et n'interrompt pas
les suivantes. Durée, statut et message de chaque étape vont dans la table executions et dans le rapport.

Code de sortie : 0 si tout a réussi, 1 sinon (cron ou systemd peuvent ainsi alerter en cas d'échec).
"""
import argparse
import logging
import os
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent
sys.path.insert(0, str(RACINE))
from m6_production import rapport  # noqa: E402

JOURNAL = RACINE / "donnees" / "vigie.log"
DUREE_MAX = 2 * 60 * 60  # secondes : une étape bloquée plus longtemps est arrêtée


@dataclass
class Etape:
    nom: str
    description: str
    commande: list           # programme et arguments, lancés depuis la racine du dépôt
    fichier: str = None      # fichier qui doit exister pour que l'étape soit lancée


ETAPES = [
    Etape("collecte", "Mission 2 : annonces, partenaires et photos (Scrapy)",
          [sys.executable, "-m", "scrapy", "crawl", "annonces"], "scrapy.cfg"),
    Etape("captures", "Mission 3 : captures des fiches", [sys.executable, "m3_rendu/m3_captures.py", "--toutes"],
          "m3_rendu/m3_captures.py"),
    Etape("espace_partenaire", "Mission 3 : API du tableau de bord",
          [sys.executable, "m3_rendu/m3_espace_partenaire.py"], "m3_rendu/m3_espace_partenaire.py"),
    Etape("telechargement", "Mission 4 : photos des annonces",
          [sys.executable, "m4_telechargement/telechargeur.py", "--toutes"], "m4_telechargement/telechargeur.py"),
    Etape("commons", "Mission 4 : images de Wikimedia Commons",
          [sys.executable, "m4_telechargement/commons.py"], "m4_telechargement/commons.py"),
    # Après les deux téléchargements : les empreintes et les EXIF couvrent aussi les miniatures de Commons
    Etape("analyse_images", "Mission 4 : empreintes perceptuelles et EXIF",
          [sys.executable, "m4_telechargement/analyse_images.py"], "m4_telechargement/analyse_images.py"),
    Etape("lecture", "Mission 5 : lecture des prix sur les captures",
          [sys.executable, "m5_lecture/verifier.py"], "m5_lecture/verifier.py"),
    Etape("journaux", "Volet cyber : journaux du serveur",
          [sys.executable, "volet_cyber/telecharger_journaux.py"], "volet_cyber/telecharger_journaux.py"),
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS executions (
    execution TEXT    NOT NULL,       -- date et heure du lancement de la Vigie
    etape     TEXT    NOT NULL,
    debut     TEXT    NOT NULL,
    duree_s   REAL    NOT NULL,
    statut    TEXT    NOT NULL,       -- reussie, echec ou absente
    code      INTEGER,
    message   TEXT,
    UNIQUE (execution, etape)
);
"""
log = logging.getLogger("vigie")


def chemin_base():
    return Path(os.environ.get("VIGIE_BASE", RACINE / "donnees" / "vigie.db"))


def lancer(etape, racine=RACINE):
    """Lance une étape ; renvoie (statut, code, message). Ne lève jamais d'exception."""
    if etape.fichier and not (racine / etape.fichier).exists():
        return "absente", None, f"{etape.fichier} n'existe pas encore"
    try:
        fini = subprocess.run(etape.commande, cwd=racine, capture_output=True, text=True, timeout=DUREE_MAX)
    except subprocess.TimeoutExpired:
        return "echec", None, f"arrêtée au bout de {DUREE_MAX} s"
    except OSError as erreur:
        return "echec", None, str(erreur)
    for ligne in (fini.stdout + fini.stderr).splitlines():
        log.info("  [%s] %s", etape.nom, ligne)
    if fini.returncode == 0:
        return "reussie", 0, None
    derniere = next((l for l in reversed(fini.stderr.splitlines()) if l.strip()), "")
    return "echec", fini.returncode, derniere[:300]


def executer(etapes=ETAPES, sans=(), racine=RACINE, dossier_rapports=rapport.DOSSIER_RAPPORTS):
    """Enchaîne les étapes puis produit le rapport. Renvoie (chemin du rapport, liste des résultats)."""
    execution = datetime.now().isoformat(timespec="seconds")
    jour = date.today().isoformat()
    resultats = []
    for etape in etapes:
        if etape.nom in sans:
            log.info("étape %s : sautée (--sans)", etape.nom)
            continue
        log.info("étape %s : %s", etape.nom, etape.description)
        debut = time.monotonic()
        statut, code, message = lancer(etape, racine)
        duree = time.monotonic() - debut
        (log.info if statut == "reussie" else log.error)("étape %s : %s en %.0f s %s", etape.nom, statut, duree,
                                                          f"({message})" if message else "")
        resultats.append((etape.nom, statut, duree, message, code))

    con = sqlite3.connect(chemin_base())
    con.executescript(SCHEMA)
    con.executemany("INSERT OR REPLACE INTO executions VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [(execution, nom, execution, duree, statut, code, message)
                     for nom, statut, duree, message, code in resultats])
    con.commit()
    try:
        fichier = rapport.produire(con, jour, execution, [r[:4] for r in resultats], dossier_rapports)
        log.info("rapport : %s", fichier)
    except Exception:  # le rapport non plus ne doit pas faire tomber la Vigie sans trace
        log.exception("rapport impossible à produire")
        fichier = None
    con.close()
    return fichier, resultats


def vider():
    """Supprime la base : la Vigie repart de zéro (les tables sont recréées par chaque mission)."""
    for chemin in (chemin_base(), Path(f"{chemin_base()}-journal")):
        if chemin.exists():
            chemin.unlink()
            log.info("supprimé : %s", chemin)


def configurer_journal():
    JOURNAL.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(JOURNAL, encoding="utf-8"), logging.StreamHandler()])


if __name__ == "__main__":
    options = argparse.ArgumentParser(description="Vigie Wouri Marketplace : exécution complète")
    options.add_argument("--vider", action="store_true", help="repartir d'une base vide")
    options.add_argument("--sans", action="append", default=[], choices=[e.nom for e in ETAPES],
                         help="sauter une étape (option répétable)")
    args = options.parse_args()
    configurer_journal()
    from m1_collecte import mission1  # module commun : on vérifie le .env une fois, avant de lancer quoi que ce soit
    try:
        mission1.charger_config()
    except mission1.ErreurConfig as erreur:
        log.error("configuration : %s", erreur)
        sys.exit(1)
    if args.vider:
        vider()
    fichier, resultats = executer(sans=args.sans)
    print(f"\nRapport : {fichier}")
    sys.exit(0 if fichier and all(r[1] == "reussie" for r in resultats) else 1)
