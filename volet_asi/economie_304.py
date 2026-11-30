"""Volet ASI : lors d'une seconde exécution, nombre de réponses 304 et volume de données économisé.

    python -m volet_asi.economie_304            compare la dernière exécution à celles d'avant
    python -m volet_asi.economie_304 --debut 2026-12-01T03:00:00+00:00     (début du run 2, en UTC)

Volume économisé = pour chaque URL qui a reçu un 304 pendant le run 2, la taille de sa dernière réponse 200
avant ce run (c'est ce qu'on aurait retéléchargé sans If-None-Match).
"""
import argparse
import sqlite3
from pathlib import Path

from volet_asi.mesures import en_utc

RACINE = Path(__file__).resolve().parent.parent


def mesurer(base, debut_run2=None):
    con = sqlite3.connect(base)
    if debut_run2 is None:
        runs = [r[0] for r in con.execute("SELECT DISTINCT execution FROM executions ORDER BY execution")]
        if len(runs) < 2:
            raise SystemExit("Une seule exécution en base : lancez python vigie.py une seconde fois (sans --vider).")
        debut_run2 = en_utc(runs[-1])
    q = lambda sql, *p: con.execute(sql, p).fetchone()[0] or 0
    total = q("SELECT COUNT(*) FROM requetes WHERE date >= ?", debut_run2)
    n304 = q("SELECT COUNT(*) FROM requetes WHERE date >= ? AND statut = 304", debut_run2)
    img304 = q("SELECT COUNT(*) FROM requetes WHERE date >= ? AND statut = 304 AND url LIKE '%/images/%'", debut_run2)
    octets1 = q("SELECT SUM(octets) FROM requetes WHERE date < ?", debut_run2)
    octets2 = q("SELECT SUM(octets) FROM requetes WHERE date >= ?", debut_run2)
    economise = q("""SELECT SUM(m) FROM (
        SELECT (SELECT octets FROM requetes a WHERE a.url = b.url AND a.statut = 200 AND a.date < ?
                ORDER BY a.date DESC LIMIT 1) AS m
        FROM (SELECT DISTINCT url FROM requetes WHERE statut = 304 AND date >= ?) b)""", debut_run2, debut_run2)
    con.close()
    return {"requêtes du run 2": total, "réponses 304": n304, "dont images": img304,
            "part de 304 (%)": round(100 * n304 / total, 1) if total else 0.0,
            "octets reçus au run 1": octets1, "octets reçus au run 2": octets2,
            "octets économisés": economise,
            "réduction par rapport au run 1 (%)": round(100 * economise / octets1, 1) if octets1 else 0.0}


if __name__ == "__main__":
    options = argparse.ArgumentParser()
    options.add_argument("--base", default=str(RACINE / "donnees" / "vigie.db"))
    options.add_argument("--debut", default=None)
    a = options.parse_args()
    print("| Mesure | Valeur |\n|---|---:|")
    for cle, valeur in mesurer(a.base, a.debut).items():
        print(f"| {cle} | {valeur:,} |".replace(",", " "))
