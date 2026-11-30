"""Volet IA : comparer les prétraitements des captures avant l'OCR, sur l'échantillon de référence.

Chaque prétraitement est essayé sur les captures des annonces de m5_lecture/reference.csv (prix affiché
relevé à la main) ; on compte les prix correctement lus. Le meilleur est enregistré dans
volet_ia/pretraitement_retenu.json, que la mission 5 utilise ensuite (m5_lecture/lecture_prix.py).

La mesure passe par le code de lecture de la Vigie lui-même (repérage du bandeau, redressement, OCR) : le
sujet demande que la Vigie utilise le prétraitement qui obtient le meilleur taux. evaluer_pretraitements.py
compare les mêmes prétraitements avec l'OCR simple de ocr_prix.py, sans modifier ce choix.

Usage (après la mission 5, quand reference.csv est rempli) : python volet_ia/comparaison_pretraitements.py
"""
import json
import sys
from datetime import date
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from m5_lecture import lecture_prix, verifier  # noqa: E402
from m5_lecture.taux_reference import MINIMUM, charger_reference  # noqa: E402

RETENU = Path(__file__).with_name("pretraitement_retenu.json")
CANDIDATS = {  # nom affiché -> prétraitements dont les lectures votent
    "aucun": ("aucun",),
    "agrandissement x3": ("agrandi",),
    "binarisation": ("binarise",),
    "agrandissement + binarisation": ("agrandi_binarise",),
    "vote des trois derniers": ("agrandi_binarise", "agrandi", "binarise"),
}


def mesurer(reference, captures, lire):
    """[(nom, bons, total)] : pour chaque candidat, les prix bien lus parmi les annonces de la référence.
    lire(chemin_capture, methodes) renvoie le prix lu ; captures : {annonce: chemin de la capture}."""
    resultats = []
    for nom, methodes in CANDIDATS.items():
        comparees = [a for a in reference if a in captures]
        bons = sum(lire(captures[a], methodes) == reference[a] for a in comparees)
        resultats.append((nom, bons, len(comparees)))
    return resultats


def retenir(resultats):
    """Le meilleur taux ; à égalité, le candidat le plus simple (le moins de lectures, donc le plus rapide)."""
    nom, _, _ = max(resultats, key=lambda r: (r[1] / r[2] if r[2] else 0, -len(CANDIDATS[r[0]])))
    return nom


def lire_avec(chemin, methodes):
    from PIL import Image
    with Image.open(RACINE / chemin) as capture:
        return lecture_prix.lire_prix_affiche(capture, methodes=methodes)["prix"]


if __name__ == "__main__":
    reference = charger_reference()
    if len(reference) < MINIMUM:
        sys.exit(f"reference.csv : {len(reference)} prix relevés à la main, il en faut au moins {MINIMUM}")
    captures = {annonce: chemin for annonce, chemin, _, _ in verifier.dernieres_captures(verifier.ouvrir())}
    resultats = mesurer(reference, captures, lire_avec)
    print("| Prétraitement avant l'OCR | Prix bien lus | Taux |\n|---|---|---|")
    for nom, bons, total in resultats:
        print(f"| {nom} | {bons} sur {total} | {bons / total:.0%} |" if total else f"| {nom} | - | - |")
    choix = retenir(resultats)
    _, bons, total = next(r for r in resultats if r[0] == choix)
    methodes = list(CANDIDATS[choix])
    # « pretraitement » porte le nom de la M5 (binarise…) : ocr_prix.py le relit aussi
    RETENU.write_text(json.dumps({"pretraitement": methodes[0] if len(methodes) == 1 else "vote",
                                  "methodes": methodes, "taux": round(bons / total, 4), "echantillon": total,
                                  "mesure": "lecture de la Vigie (m5_lecture/lecture_prix.py)",
                                  "date": date.today().isoformat()}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nRetenu pour la Vigie : {choix} (enregistré dans {RETENU.relative_to(RACINE)})")
