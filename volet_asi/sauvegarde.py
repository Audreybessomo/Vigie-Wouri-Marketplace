"""Volet ASI : sauvegarde quotidienne de la base SQLite, avec rotation.

    python -m volet_asi.sauvegarde                 -> sauvegardes/vigie-AAAA-MM-JJ.db.gz (14 gardées)

Utilise l'API de sauvegarde de SQLite : la copie est cohérente même si la base est en cours d'écriture.
La copie est vérifiée (PRAGMA integrity_check) avant d'être compressée.
Restaurer : gunzip -c sauvegardes/vigie-AAAA-MM-JJ.db.gz > donnees/vigie.db
"""
import argparse
import gzip
import shutil
import sqlite3
from datetime import date
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


def sauvegarder(base, dossier, garder=14, jour=None):
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    jour = jour or date.today().isoformat()
    brut, final = dossier / f"vigie-{jour}.db", dossier / f"vigie-{jour}.db.gz"
    source, copie = sqlite3.connect(base), sqlite3.connect(brut)
    with copie:
        source.backup(copie)
    verdict = copie.execute("PRAGMA integrity_check").fetchone()[0]
    source.close()
    copie.close()
    if verdict != "ok":
        brut.unlink()
        raise RuntimeError(f"sauvegarde corrompue : {verdict}")
    with open(brut, "rb") as f, gzip.open(final, "wb") as g:
        shutil.copyfileobj(f, g)
    brut.unlink()
    for ancienne in sorted(dossier.glob("vigie-*.db.gz"))[:-garder]:
        ancienne.unlink()
    return final


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("--base", default=str(RACINE / "donnees" / "vigie.db"))
    options.add_argument("--dossier", default=str(RACINE / "sauvegardes"))
    options.add_argument("--garder", type=int, default=14)
    a = options.parse_args()
    print(sauvegarder(a.base, a.dossier, a.garder))
