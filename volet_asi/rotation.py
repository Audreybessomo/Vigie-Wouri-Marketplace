"""Volet ASI : rotation des journaux, une archive compressée par semaine, 8 gardées.

    python -m volet_asi.rotation                      donnees/vigie.log et logs/*.log
    python -m volet_asi.rotation chemin/a.log ...     journaux au choix

Remplace logrotate, absent de macOS, et fonctionne aussi sous Linux. run_vigie.sh l'appelle avant vigie.py,
sous le verrou : aucun programme n'écrit alors dans les journaux, on peut les vider sans « copytruncate ».
Au premier passage de chaque semaine, un journal non vide est compressé en journal.AAAA-Wss.gz (semaine ISO),
puis vidé ; seules les 8 archives les plus récentes sont gardées, soit environ deux mois.
"""
import gzip
import shutil
import sys
from datetime import date
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
GARDER = 8


def semaine(jour):
    annee, numero, _ = jour.isocalendar()
    return f"{annee}-W{numero:02d}"  # 2026-W49 : le tri alphabétique des archives suit l'ordre du temps


def tourner(journal, jour=None, garder=GARDER):
    """Archive le journal s'il n'est pas vide et pas encore archivé cette semaine. Renvoie l'archive ou None."""
    journal = Path(journal)
    if not journal.exists() or journal.stat().st_size == 0:
        return None
    archive = journal.with_name(f"{journal.name}.{semaine(jour or date.today())}.gz")
    if archive.exists():
        return None
    with open(journal, "rb") as f, gzip.open(archive, "wb") as g:
        shutil.copyfileobj(f, g)
    with open(journal, "wb"):  # vidé mais gardé : les programmes le rouvrent en ajout
        pass
    for ancienne in sorted(journal.parent.glob(f"{journal.name}.*.gz"))[:-garder]:
        ancienne.unlink()
    return archive


def journaux_par_defaut(racine=RACINE):
    return [racine / "donnees" / "vigie.log", *sorted((racine / "logs").glob("*.log"))]


if __name__ == "__main__":
    for chemin in sys.argv[1:] or journaux_par_defaut():
        archive = tourner(chemin)
        print(f"{chemin} -> {archive.name}" if archive else f"{chemin} : rien à archiver cette semaine")
