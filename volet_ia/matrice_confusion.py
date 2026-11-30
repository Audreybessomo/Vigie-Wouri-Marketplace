"""Volet IA : matrice de confusion de la détection des annonces suspectes, sur l'échantillon de référence.

- vérité : une annonce est suspecte si le prix affiché, relevé à la main (m5_lecture/reference.csv),
  diffère du prix saisi par le partenaire (table annonces de la mission 2) ;
- prédiction : la Vigie l'a signalée (table verifications de la mission 5, statut « ecart »).
Précision = parmi les annonces signalées, la part vraiment suspecte ; rappel = parmi les annonces
vraiment suspectes, la part signalée.

Usage (après la mission 5, quand reference.csv est rempli) : python volet_ia/matrice_confusion.py
"""
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from m5_lecture import verifier  # noqa: E402
from m5_lecture.taux_reference import charger_reference  # noqa: E402


def matrice(verite, prediction):
    """verite, prediction : {annonce: True si suspecte}. Compte vrais/faux positifs et négatifs."""
    m = {"vp": 0, "fp": 0, "fn": 0, "vn": 0}
    for annonce, suspecte in verite.items():
        signalee = prediction.get(annonce, False)
        m[("v" if signalee == suspecte else "f") + ("p" if signalee else "n")] += 1
    return m


def precision_rappel(m):
    precision = m["vp"] / (m["vp"] + m["fp"]) if m["vp"] + m["fp"] else None
    rappel = m["vp"] / (m["vp"] + m["fn"]) if m["vp"] + m["fn"] else None
    return precision, rappel


def charger(con, reference):
    saisis = verifier.prix_saisis(con)
    statuts = dict(con.execute("SELECT annonce, statut FROM verifications v WHERE date = "
                               "(SELECT MAX(date) FROM verifications w WHERE w.annonce = v.annonce)"))
    verite = {a: prix != saisis[a] for a, prix in reference.items() if a in saisis}
    prediction = {a: statuts.get(a) == "ecart" for a in verite}
    return verite, prediction


def pourcentage(valeur):
    return "non définie" if valeur is None else f"{valeur:.0%}"


if __name__ == "__main__":
    verite, prediction = charger(verifier.ouvrir(), charger_reference())
    if not verite:
        sys.exit("Rien à comparer : remplir reference.csv et lancer les missions 2 et 5")
    m = matrice(verite, prediction)
    precision, rappel = precision_rappel(m)
    print(f"Échantillon : {len(verite)} annonces\n")
    print("| | Vraiment suspecte | Vraiment conforme |\n|---|---|---|")
    print(f"| Signalée par la Vigie | {m['vp']} | {m['fp']} |")
    print(f"| Non signalée | {m['fn']} | {m['vn']} |")
    print(f"\nPrécision : {pourcentage(precision)} ; rappel : {pourcentage(rappel)}")
