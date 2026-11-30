"""Mission 5 : taux de prix correctement lus par l'OCR, sur l'échantillon de référence.

reference.csv contient au moins 30 annonces dont le prix AFFICHÉ (celui du bandeau promo s'il y en a un,
sinon celui de la ligne « Prix : ») a été relevé à la main par le groupe, en regardant la capture.

Deux usages :
  python m5_lecture/taux_reference.py
      compare la référence aux prix lus par la Vigie (table verifications, dernière exécution) ;
  python m5_lecture/taux_reference.py --pretraitement binarise
      relit les captures de la référence avec un autre prétraitement (utile au volet IA).
"""
import argparse
import csv
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from m5_lecture import lecture_prix, verifier  # noqa: E402

REFERENCE = Path(__file__).with_name("reference.csv")
MINIMUM = 30


def charger_reference(chemin=REFERENCE):
    """{annonce: prix relevé à la main}, en ignorant les lignes pas encore remplies."""
    with open(chemin, encoding="utf-8", newline="") as fichier:
        lignes = csv.DictReader(fichier, delimiter=";")
        return {l["annonce"].strip(): int(l["prix_affiche"].replace(" ", ""))
                for l in lignes if (l.get("prix_affiche") or "").strip()}


def taux(reference, lus):
    """(nombre de prix bien lus, nombre d'annonces comparées, [(annonce, attendu, lu)] des erreurs)."""
    erreurs = [(a, attendu, lus.get(a)) for a, attendu in reference.items() if lus.get(a) != attendu]
    return len(reference) - len(erreurs), len(reference), erreurs


def prix_lus_par_la_vigie(con):
    return dict(con.execute("SELECT annonce, prix_lu FROM verifications v WHERE date = "
                            "(SELECT MAX(date) FROM verifications w WHERE w.annonce = v.annonce)"))


def prix_relus(con, annonces, methode):
    from PIL import Image
    captures = {a: chemin for a, chemin, _, _ in verifier.dernieres_captures(con)}
    lus = {}
    for annonce in annonces:
        if annonce in captures:
            with Image.open(RACINE / captures[annonce]) as capture:
                lus[annonce] = lecture_prix.lire_prix_affiche(capture, methode)["prix"]
    return lus


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    options.add_argument("--pretraitement", choices=lecture_prix.PRETRAITEMENTS,
                         help="relire les captures avec ce prétraitement au lieu d'utiliser la base")
    args = options.parse_args()
    reference = charger_reference()
    if len(reference) < MINIMUM:
        print(f"Attention : {len(reference)} prix relevés dans reference.csv, il en faut au moins {MINIMUM}")
    con = verifier.ouvrir()
    lus = prix_relus(con, reference, args.pretraitement) if args.pretraitement else prix_lus_par_la_vigie(con)
    bons, total, erreurs = taux(reference, lus)
    print(f"Lecture : {args.pretraitement or 'celle de la Vigie (dernière exécution)'} ; "
          f"prix correctement lus : {bons} sur {total} ({bons / total:.0%})" if total else "Référence vide")
    for annonce, attendu, lu in erreurs:
        print(f"  {annonce} : attendu {attendu}, lu {lu}")
