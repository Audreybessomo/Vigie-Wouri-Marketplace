"""Volet IA, pas 2 : comparer les prétraitements avant l'OCR sur l'échantillon de référence.
 
Pour chaque prétraitement (voir ocr_prix.py), on lit le prix de chaque capture de l'échantillon
commun (m5_lecture/reference.csv, voir reference_commune.py) et on le compare au prix relevé
à la main (colonne prix_affiche). On obtient le taux de prix
correctement lus, et le temps moyen par capture.
 
Résultats :
  - volet_ia/resultats_ia.md : le tableau (à recopier dans resultats.md du groupe) et les erreurs.
Ce script mesure l'OCR simple de ocr_prix.py. Le prétraitement utilisé par la Vigie est choisi par
comparaison_pretraitements.py, avec le code de lecture de la Vigie, et enregistré dans
pretraitement_retenu.json : ce script ne modifie plus ce fichier.
 
Lancement depuis la racine du dépôt :
    python volet_ia/evaluer_pretraitements.py
"""
import time
from pathlib import Path
 
from ocr_prix import PRETRAITEMENTS, lire_prix
from reference_commune import REFERENCE, charger_reference
 
RAPPORT = Path("volet_ia/resultats_ia.md")
 
 
def main():
    reference = charger_reference()
    print(f"{len(reference)} annonces de référence")
    resultats = []
    for p in PRETRAITEMENTS:
        debut, justes, erreurs = time.perf_counter(), 0, []
        for l in reference:
            lu, _ = lire_prix(l["capture"], p)
            if lu == l["prix_affiche"]:
                justes += 1
            else:
                erreurs.append((l["annonce"], l["prix_affiche"], lu))
        duree = (time.perf_counter() - debut) / len(reference)
        taux = justes / len(reference)
        resultats.append({"nom": p, "justes": justes, "taux": taux, "duree": duree, "erreurs": erreurs})
        print(f"  {p:15} {justes}/{len(reference)} = {taux:.0%}  ({duree:.2f} s par capture)")
 
    gagnant = max(resultats, key=lambda r: (r["taux"], -r["duree"]))
    print(f"Meilleur avec ce code d'OCR : {gagnant['nom']} "
          f"(le choix de la Vigie se fait avec volet_ia/comparaison_pretraitements.py)")
 
    lignes = ["# Volet IA : qualité de la lecture des prix", "",
              f"Échantillon : {len(reference)} annonces de `{REFERENCE.as_posix()}` (prix relevés à la main).", "",
              "| Prétraitement | Prix bien lus | Taux | Temps moyen par capture |",
              "|---|---|---|---|"]
    for r in resultats:
        marque = " **(meilleur ici)**" if r is gagnant else ""
        lignes.append(f"| {r['nom']}{marque} | {r['justes']}/{len(reference)} | {r['taux']:.0%} | {r['duree']:.2f} s |")
    lignes += ["", "brut = capture entière ; les autres recadrent d'abord sur le bandeau (ou la colonne du prix), "
               "puis : aucun = rien de plus ; agrandi = ×3 ; binarise = noir et blanc ; "
               "agrandi_binarise = les deux. Noms identiques à ceux de la M5.", "",
               "Ce tableau mesure l'OCR simple de `volet_ia/ocr_prix.py`. Le prétraitement utilisé par la Vigie "
               "est choisi avec son propre code de lecture : `python volet_ia/comparaison_pretraitements.py`.", "",
               "## Erreurs de lecture", ""]
    for r in resultats:
        if r["erreurs"]:
            detail = ", ".join(f"{a} (attendu {v}, lu {lu})" for a, v, lu in r["erreurs"])
            lignes.append(f"- **{r['nom']}** : {detail}")
    RAPPORT.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    print(f"Tableau écrit dans {RAPPORT}")
 
 
if __name__ == "__main__":
    main()
 