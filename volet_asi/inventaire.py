"""Volet ASI : nombre et taille des fichiers produits par une exécution complète.

    python -m volet_asi.inventaire                       dossiers par défaut
    python -m volet_asi.inventaire donnees/images rapports     dossiers au choix
"""
import sys
from collections import defaultdict
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DEFAUT = ["donnees/images/annonces", "donnees/images/commons", "donnees/captures", "rapports", "donnees/vigie.db",
          "donnees/vigie.log"]


def lisible(n):
    for unite in ("o", "Ko", "Mo", "Go"):
        if n < 1024 or unite == "Go":
            return f"{n} o" if unite == "o" else f"{n:.1f} {unite}"
        n /= 1024


def inventaire(chemins, racine=RACINE):
    lignes, nb, taille = [], 0, 0
    for c in chemins:
        c = racine / c
        fichiers = [c] if c.is_file() else [f for f in c.rglob("*") if f.is_file()]
        types = defaultdict(lambda: [0, 0])
        for f in fichiers:
            k = f.suffix.lower() or "(sans extension)"
            types[k][0] += 1
            types[k][1] += f.stat().st_size
        for ext, (n, o) in sorted(types.items()):
            lignes.append(f"| {c.relative_to(racine)} | {ext} | {n} | {lisible(o)} |")
            nb, taille = nb + n, taille + o
    return "\n".join(["| Emplacement | Type | Fichiers | Taille |", "|---|---|---:|---:|", *lignes,
                      f"| **Total** | | **{nb}** | **{lisible(taille)}** |"])


if __name__ == "__main__":
    print(inventaire(sys.argv[1:] or DEFAUT))
