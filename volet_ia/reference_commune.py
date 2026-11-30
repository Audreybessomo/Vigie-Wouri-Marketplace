"""Lecture de l'échantillon de référence COMMUN au groupe.
 
Le sujet demande un seul fichier reference.csv : c'est celui de la M5, m5_lecture/reference.csv
(colonnes annonce;prix_affiche;releve_par;date_releve;remarque, relevé à la main).
Le volet IA ne le recopie pas : il le lit, et y ajoute seulement ce qui lui manque :
  - le chemin de la capture de chaque annonce (table captures de la base) ;
  - la vérité « suspecte oui/non », relevée à la main dans volet_ia/suspectes.csv
    (fichier séparé pour ne pas modifier celui de la M5).
"""
import csv
import os
import sqlite3
from pathlib import Path
 
from dotenv import load_dotenv
 
load_dotenv()
CHEMIN_BASE = Path(os.environ.get("VIGIE_BASE", "donnees/vigie.db"))
REFERENCE = Path("m5_lecture/reference.csv")
SUSPECTES = Path("volet_ia/suspectes.csv")
MINIMUM = 30
 
 
def lire_csv(chemin):
    """Lit un CSV séparé par ; ou par , (on regarde la première ligne)."""
    with open(chemin, encoding="utf-8-sig", newline="") as f:
        entete = f.readline()
        f.seek(0)
        return list(csv.DictReader(f, delimiter=";" if ";" in entete else ","))
 
 
def dernieres_captures():
    con = sqlite3.connect(CHEMIN_BASE)
    captures = {a: c for a, c in con.execute("SELECT annonce, chemin FROM captures ORDER BY date")}
    con.close()
    return captures
 
 
def charger_reference():
    """Liste de dicts : annonce, prix_affiche (int), capture, suspecte (True/False/None)."""
    captures = dernieres_captures()
    suspectes = {}
    if SUSPECTES.exists():
        for l in lire_csv(SUSPECTES):
            valeur = l.get("suspecte", "").strip().lower()
            if valeur in ("oui", "non"):
                suspectes[l["annonce"].strip()] = valeur == "oui"
    resultat = []
    for l in lire_csv(REFERENCE):
        annonce, prix = l["annonce"].strip(), l.get("prix_affiche", "").replace(" ", "").strip()
        if not prix or annonce not in captures or not Path(captures[annonce]).exists():
            continue                                       # pas de prix relevé ou pas de capture : ignorée
        resultat.append({"annonce": annonce, "prix_affiche": int(prix), "capture": captures[annonce],
                         "suspecte": suspectes.get(annonce)})
    if len(resultat) < MINIMUM:
        raise SystemExit(f"Seulement {len(resultat)} annonces de {REFERENCE} ont un prix et une capture : "
                         f"il en faut au moins {MINIMUM} (lancer la M3 avec --toutes ?).")
    return resultat
 