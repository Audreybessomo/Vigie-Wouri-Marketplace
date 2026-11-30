"""Volet cybersécurité : liste des photos d'annonces qui contiennent une position GPS.

Les métadonnées EXIF sont lues par la mission 4 (table images : annonce, appareil, latitude, longitude).
La liste donne pour chaque photo : annonce, partenaire, latitude, longitude, appareil. Une position GPS
dans une photo publiée révèle où elle a été prise (souvent la boutique, ou le domicile du libraire) :
ces photos doivent passer par volet_cyber/nettoyer_metadonnees.py avant d'être republiées.

Usage : python volet_cyber/photos_gps.py   (écrit aussi donnees/photos_gps.csv)
"""
import csv
import os
import sqlite3
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
COLONNES = ("annonce", "partenaire", "latitude", "longitude", "appareil", "url")


def photos_gps(con):
    """Photos des annonces (pas celles de Commons) qui ont une latitude et une longitude."""
    filtre = "i.latitude IS NOT NULL AND i.longitude IS NOT NULL AND i.annonce IS NOT NULL"
    try:
        lignes = con.execute(f"""
            SELECT i.annonce, a.partenaire, i.latitude, i.longitude, i.appareil, i.url
            FROM images i LEFT JOIN annonces a ON a.id = i.annonce AND a.date_collecte =
                 (SELECT MAX(date_collecte) FROM annonces b WHERE b.id = i.annonce)
            WHERE {filtre} ORDER BY i.annonce, i.url""").fetchall()
    except sqlite3.OperationalError:  # pas encore de table annonces (mission 2) : partenaire inconnu
        lignes = con.execute(f"SELECT i.annonce, NULL, i.latitude, i.longitude, i.appareil, i.url "
                             f"FROM images i WHERE {filtre} ORDER BY i.annonce, i.url").fetchall()
    return [dict(zip(COLONNES, ligne)) for ligne in lignes]


def ecrire_csv(photos, chemin):
    with open(chemin, "w", encoding="utf-8", newline="") as fichier:
        ecrivain = csv.DictWriter(fichier, fieldnames=COLONNES, delimiter=";")
        ecrivain.writeheader()
        ecrivain.writerows(photos)


if __name__ == "__main__":
    con = sqlite3.connect(os.environ.get("VIGIE_BASE", RACINE / "donnees" / "vigie.db"))
    photos = photos_gps(con)
    print(f"{len(photos)} photo(s) avec une position GPS :")
    for p in photos:
        print(f"  {p['annonce']} | {p['partenaire'] or '?'} | {p['latitude']:.5f}, {p['longitude']:.5f} | "
              f"{p['appareil'] or 'appareil inconnu'}")
    ecrire_csv(photos, RACINE / "donnees" / "photos_gps.csv")
    sys.exit(0)
