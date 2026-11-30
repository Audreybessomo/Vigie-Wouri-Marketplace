"""Volet ASI : durée de chaque étape et volume échangé, par exécution (tableaux Markdown pour resultats.md).

    python -m volet_asi.mesures

Source : tables executions (durées, écrites par vigie.py) et requetes (volumes, écrites par le module commun).
Avec deux exécutions ou plus, le tableau compare la dernière à la précédente.
"""
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


def en_utc(local):
    """Les exécutions sont datées à l'heure locale, les requêtes en UTC : on convertit pour les comparer."""
    return datetime.fromisoformat(local).astimezone(timezone.utc).isoformat(timespec="seconds")


def durees(con, n=2):
    runs = [r[0] for r in con.execute("SELECT DISTINCT execution FROM executions ORDER BY execution DESC LIMIT ?", (n,))][::-1]
    etapes = [r[0] for r in con.execute("SELECT etape FROM executions WHERE execution = ? ORDER BY rowid", (runs[-1],))]
    tete = "| Étape | " + " | ".join(f"Exécution {r}" for r in runs) + " |"
    lignes = [tete, "|---|" + "---:|" * len(runs)]
    totaux = [0.0] * len(runs)
    for e in etapes:
        cases = []
        for i, r in enumerate(runs):
            ligne = con.execute("SELECT duree_s, statut FROM executions WHERE execution=? AND etape=?", (r, e)).fetchone()
            cases.append("n/a" if not ligne else f"{ligne[0]:.1f} s" + ("" if ligne[1] == "reussie" else f" ({ligne[1]})"))
            totaux[i] += ligne[0] if ligne else 0
        lignes.append(f"| {e} | " + " | ".join(cases) + " |")
    lignes.append("| **Total** | " + " | ".join(f"**{t:.1f} s**" for t in totaux) + " |")
    return "\n".join(lignes), runs


def volumes(con, runs):
    bornes = [en_utc(r) for r in runs] + ["9999"]
    lignes = ["| Exécution | Source | Requêtes | dont 304 | Octets reçus |", "|---|---|---:|---:|---:|"]
    for i, r in enumerate(runs):
        for source, n, n304, octets in con.execute(
                "SELECT source, COUNT(*), SUM(statut = 304), SUM(octets) FROM requetes "
                "WHERE date >= ? AND date < ? GROUP BY source", (bornes[i], bornes[i + 1])):
            lignes.append(f"| {r} | {source} | {n} | {n304 or 0} | {octets or 0:,} |".replace(",", " "))
    return "\n".join(lignes)


if __name__ == "__main__":
    con = sqlite3.connect(sys.argv[1] if len(sys.argv) > 1 else RACINE / "donnees" / "vigie.db")
    tableau, runs = durees(con)
    print(tableau + "\n\n" + volumes(con, runs))
