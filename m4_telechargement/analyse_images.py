"""Mission 4, pas 2 : empreinte perceptuelle et métadonnées EXIF des images téléchargées.
 
Pour chaque image de la table images dont le fichier est présent :
  - empreinte perceptuelle (dHash, 256 bits) : deux photos presque identiques (recadrées,
    éclaircies, recompressées) ont des empreintes proches, alors que leurs SHA-256 n'ont
    plus rien à voir. Elle sert à la M5 pour repérer les photos réutilisées ;
  - EXIF : marque et modèle de l'appareil, date de prise de vue, position GPS ;
  - jeton de contrôle caché dans l'EXIF (champ ImageDescription = "controle=...")
    -> table controles, source 'exif'.
 
Performance : seules les images jamais analysées (ou dont le contenu a changé, voir
telechargeur.py) sont traitées. Une 2e exécution le même jour ne recalcule rien.
Le calcul est rapide (quelques ms par image) : le vrai goulot est le réseau, pas le processeur.
 
Lancement depuis la racine du dépôt, après telechargeur.py :
    python m4_telechargement/analyse_images.py           -> seulement les nouvelles images
    python m4_telechargement/analyse_images.py --tout    -> tout recalculer
"""
import argparse
import os
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
 
from dotenv import load_dotenv
from PIL import ExifTags, Image
 
load_dotenv()
CHEMIN_BASE = Path(os.environ.get("VIGIE_BASE", "donnees/vigie.db"))
SEUIL = 40          # bits différents (sur 256) en dessous desquels deux photos sont « presque identiques »
 
 
# ------------------------------------------------------------------ empreinte perceptuelle
def dhash(chemin, taille=16):
    """dHash : on réduit l'image en 17x16 pixels gris, puis on note pour chaque pixel
    s'il est plus clair que son voisin de droite. 16 lignes x 16 comparaisons = 256 bits.
    On l'écrit nous-mêmes avec Pillow (la bibliothèque imagehash fait pareil mais tire scipy).
 
    Pourquoi 16 et pas 8 (la taille classique, 64 bits) ? Mesuré sur les photos du groupe G10 :
      64 bits  : vraies copies à 0-11 bits, photos différentes dès 7 bits -> elles se chevauchent ;
      256 bits : vraies copies à 0-31 bits, photos différentes à 70 bits et plus -> seuil net à 40."""
    with Image.open(chemin) as im:
        petit = im.convert("L").resize((taille + 1, taille), Image.Resampling.LANCZOS)
        px = list(petit.tobytes())                      # un octet (0-255) par pixel gris
    bits = 0
    for y in range(taille):
        for x in range(taille):
            gauche, droite = px[y * (taille + 1) + x], px[y * (taille + 1) + x + 1]
            bits = (bits << 1) | (gauche > droite)
    return f"{bits:0{taille * taille // 4}x}"
 
 
def distance(h1, h2):
    """Distance de Hamming : nombre de bits différents entre deux empreintes (0 = identiques)."""
    return bin(int(h1, 16) ^ int(h2, 16)).count("1")
 
 
# ------------------------------------------------------------------ EXIF
def en_degres(dms, ref):
    """GPS EXIF : (degrés, minutes, secondes) -> degrés décimaux ; Sud et Ouest sont négatifs."""
    d, m, s = (float(v) for v in dms)
    valeur = d + m / 60 + s / 3600
    return round(-valeur if ref in ("S", "W") else valeur, 6)
 
 
def lire_exif(chemin):
    with Image.open(chemin) as im:
        exif = im.getexif()
    marque = exif.get(ExifTags.Base.Make)
    modele = exif.get(ExifTags.Base.Model)
    resultat = {
        "appareil": " ".join(x for x in (marque, modele) if x) or None,
        "date_prise": exif.get(ExifTags.Base.DateTime),
        "latitude": None, "longitude": None,
        "description": exif.get(ExifTags.Base.ImageDescription),
    }
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    if ExifTags.GPS.GPSLatitude in gps and ExifTags.GPS.GPSLongitude in gps:
        resultat["latitude"] = en_degres(gps[ExifTags.GPS.GPSLatitude], gps.get(ExifTags.GPS.GPSLatitudeRef))
        resultat["longitude"] = en_degres(gps[ExifTags.GPS.GPSLongitude], gps.get(ExifTags.GPS.GPSLongitudeRef))
    return resultat
 
 
# ------------------------------------------------------------------ programme
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tout", action="store_true", help="recalculer aussi les images déjà analysées")
    args = parser.parse_args()
    debut = time.perf_counter()
 
    con = sqlite3.connect(CHEMIN_BASE)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS controles (chemin TEXT NOT NULL, jeton TEXT NOT NULL,
                   jour TEXT NOT NULL, source TEXT NOT NULL, UNIQUE (chemin, jour, source))""")
    jour = datetime.now().strftime("%Y-%m-%d")
    filtre = "" if args.tout else " AND phash IS NULL"      # PERF : on ne refait pas le travail déjà fait
    images = con.execute("SELECT url, chemin FROM images WHERE chemin IS NOT NULL" + filtre).fetchall()
 
    nb, avec_gps = 0, []
    for img in images:
        if not Path(img["chemin"]).exists():
            continue
        try:
            empreinte = dhash(img["chemin"])
            e = lire_exif(img["chemin"])
        except Exception as erreur:                     # une image illisible n'arrête pas les autres
            print("  illisible :", img["chemin"], erreur)
            continue
        con.execute("""UPDATE images SET phash=?, appareil=?, date_prise=?, latitude=?, longitude=?
                       WHERE url=?""",
                    (empreinte, e["appareil"], e["date_prise"], e["latitude"], e["longitude"], img["url"]))
        if e["description"] and e["description"].startswith("controle="):
            con.execute("INSERT OR IGNORE INTO controles(chemin, jeton, jour, source) VALUES (?, ?, ?, 'exif')",
                        (urlparse(img["url"]).path, e["description"].split("=", 1)[1], jour))
        if e["latitude"] is not None:
            avec_gps.append((img["url"], e["latitude"], e["longitude"], e["appareil"]))
        nb += 1
    con.commit()
 
    print(f"{nb} images analysées en {time.perf_counter() - debut:.1f} s, "
          f"{len(avec_gps)} nouvelles avec une position GPS")
    for url, lat, lon, app in avec_gps:
        print(f"  GPS {lat}, {lon} ({app}) : {url.rsplit('/', 1)[-1]}")
 
    # Petit contrôle : paires de photos presque identiques (la vraie détection sera faite en M5)
    lignes = con.execute("SELECT annonce, url, phash FROM images WHERE phash IS NOT NULL").fetchall()
    for i, a in enumerate(lignes):
        for b in lignes[i + 1:]:
            if a["annonce"] != b["annonce"] and distance(a["phash"], b["phash"]) <= SEUIL:
                print(f"  photos proches ({distance(a['phash'], b['phash'])} bits) : "
                      f"{a['annonce']} et {b['annonce']}")
    con.close()
 
 
if __name__ == "__main__":
    main()
 