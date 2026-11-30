"""Volet IA : préparer volet_ia/suspectes.csv, la vérité « suspecte oui/non » relevée à la main.
 
Le prix affiché est déjà relevé à la main dans m5_lecture/reference.csv (fichier commun du groupe).
Pour la matrice de confusion, il manque seulement la vérité « cette annonce est-elle suspecte ? ».
Ce script crée volet_ia/suspectes.csv pour les MÊMES annonces, avec des indices pour aider
(bandeau détecté, photo qui ressemble à celle d'une autre annonce) ; la colonne suspecte reste
vide : c'est un humain qui la remplit en regardant les captures.
 
Il signale aussi les annonces à bandeau ou à photo copiée ABSENTES de reference.csv : sans elles,
l'échantillon ne contiendrait presque pas de cas suspects et la mesure serait peu parlante.
 
Lancement depuis la racine du dépôt :
    python volet_ia/preparer_suspectes.py
Le fichier existant n'est JAMAIS écrasé (pour ne pas perdre le travail fait à la main).
"""
import csv
import sqlite3
 
from PIL import Image
 
from bandeau import boite_bandeau
from reference_commune import CHEMIN_BASE, REFERENCE, SUSPECTES, dernieres_captures, lire_csv
 
SEUIL_PHOTO = 40              # même seuil que analyse_images.py (bits sur 256)
 
 
def distance(h1, h2):
    return bin(int(h1, 16) ^ int(h2, 16)).count("1")
 
 
def main():
    if SUSPECTES.exists():
        raise SystemExit(f"{SUSPECTES} existe déjà : supprime-le toi-même si tu veux vraiment le refaire.")
    captures = dernieres_captures()
    dans_reference = [l["annonce"].strip() for l in lire_csv(REFERENCE)]
 
    avec_bandeau = set()
    for annonce, chemin in captures.items():
        with Image.open(chemin) as im:
            if boite_bandeau(im):
                avec_bandeau.add(annonce)
 
    con = sqlite3.connect(CHEMIN_BASE)
    lignes = con.execute("SELECT annonce, phash FROM images "
                         "WHERE source = 'wouri' AND phash IS NOT NULL").fetchall()
    con.close()
    proches = {}
    for i, (a, ha) in enumerate(lignes):
        for b, hb in lignes[i + 1:]:
            if a != b and distance(ha, hb) <= SEUIL_PHOTO:
                proches.setdefault(a, set()).add(b)
                proches.setdefault(b, set()).add(a)
 
    with open(SUSPECTES, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["annonce", "bandeau_detecte", "photo_proche_de", "suspecte", "remarque"])
        for annonce in dans_reference:
            w.writerow([annonce, "oui" if annonce in avec_bandeau else "non",
                        " ".join(sorted(proches.get(annonce, []))), "", ""])
    print(f"{SUSPECTES} : {len(dans_reference)} annonces (celles de {REFERENCE}).")
    print("À remplir à la main : suspecte = oui si le prix du bandeau diffère du prix écrit,")
    print("ou si la photo est une copie de celle de l'annonce indiquée dans photo_proche_de.")
 
    manquantes = sorted((avec_bandeau | set(proches)) - set(dans_reference))
    if manquantes:
        print(f"\nAttention : {len(manquantes)} annonces à bandeau ou à photo copiée ne sont pas dans "
              f"{REFERENCE} :\n  {' '.join(manquantes)}")
        print("Les ajouter à reference.csv (prix relevé à la main) rendrait la mesure plus parlante.")
 
 
if __name__ == "__main__":
    main()
 