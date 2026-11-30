"""Volet ASI : purge des captures de plus de 30 jours et des images des annonces retirées du site.

    python -m volet_asi.purge                 simulation : affiche ce qui serait supprimé
    python -m volet_asi.purge --appliquer     suppression réelle

Une annonce est « retirée » quand son identifiant n'a pas été revu à la dernière date de collecte
(la table annonces garde une ligne par annonce et par jour de collecte). Pour ces annonces on supprime :
  - les fichiers de images/annonces et leur ligne dans la table images ;
  - leurs lignes dans la table photos, sinon le téléchargeur (qui lit photos) les retélécharge demain.
Les images de Commons (annonce NULL) ne sont jamais touchées.

Garde-fous : on ne supprime que sous donnees/captures et donnees/images ; si moins de 80 % des annonces
ont été revues à la dernière collecte (collecte partielle), la purge des annonces retirées est ignorée.
"""
import argparse
import logging
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
log = logging.getLogger("vigie.purge")


def _supprimer(chemin, racine, autorises, simulation):
    p = Path(chemin)
    p = (p if p.is_absolute() else racine / p).resolve()
    if not any(a in p.parents for a in autorises):
        log.warning("hors des dossiers autorisés, ignoré : %s", chemin)
        return 0
    if not p.exists():
        return 0
    taille = p.stat().st_size
    if not simulation:
        p.unlink()
    return taille


def annonces_retirees(con):
    """(identifiants retirés, nombre d'annonces connues, nombre revues à la dernière collecte)."""
    derniere = con.execute("SELECT MAX(date_collecte) FROM annonces").fetchone()[0]
    total = con.execute("SELECT COUNT(DISTINCT id) FROM annonces").fetchone()[0]
    vues = con.execute("SELECT COUNT(DISTINCT id) FROM annonces WHERE date_collecte = ?", (derniere,)).fetchone()[0]
    retirees = {r[0] for r in con.execute(
        "SELECT id FROM annonces GROUP BY id HAVING MAX(date_collecte) < ?", (derniere,))}
    return retirees, total, vues


def purger(base, racine=RACINE, jours=30, simulation=True, maintenant=None, ratio_min=0.8):
    racine = Path(racine).resolve()
    autorises = [racine / "donnees" / "captures", racine / "donnees" / "images"]
    limite = ((maintenant or datetime.now()) - timedelta(days=jours)).isoformat(timespec="seconds")
    con = sqlite3.connect(base)
    bilan = {"captures": 0, "images": 0, "photos_lignes": 0, "octets": 0, "avertissement": None,
             "simulation": simulation}

    for rowid, chemin in con.execute("SELECT rowid, chemin FROM captures WHERE date < ?", (limite,)).fetchall():
        bilan["octets"] += _supprimer(chemin, racine, autorises, simulation)
        bilan["captures"] += 1
        if not simulation:
            con.execute("DELETE FROM captures WHERE rowid = ?", (rowid,))

    retirees, total, vues = annonces_retirees(con)
    if total and vues / total < ratio_min:
        bilan["avertissement"] = f"collecte incomplète ({vues}/{total} annonces revues) : annonces retirées ignorées"
        log.error(bilan["avertissement"])
    else:
        for ident in retirees:
            for rowid, chemin in con.execute(
                    "SELECT rowid, chemin FROM images WHERE annonce = ? AND source = 'wouri'", (ident,)).fetchall():
                if chemin:
                    bilan["octets"] += _supprimer(chemin, racine, autorises, simulation)
                bilan["images"] += 1
                if not simulation:
                    con.execute("DELETE FROM images WHERE rowid = ?", (rowid,))
            bilan["photos_lignes"] += con.execute("SELECT COUNT(*) FROM photos WHERE annonce = ?", (ident,)).fetchone()[0]
            if not simulation:
                con.execute("DELETE FROM photos WHERE annonce = ?", (ident,))
    if not simulation:
        con.commit()
    con.close()
    log.info("purge %s : %s", "simulée" if simulation else "appliquée", bilan)
    return bilan


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    options = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    options.add_argument("--base", default=str(RACINE / "donnees" / "vigie.db"))
    options.add_argument("--jours", type=int, default=30)
    options.add_argument("--appliquer", action="store_true")
    a = options.parse_args()
    print(purger(a.base, jours=a.jours, simulation=not a.appliquer))
