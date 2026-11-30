"""Volet IA, pas 3 : matrice de confusion de la détection des annonces suspectes.
 
Sur l'échantillon de référence, on compare :
  - la VÉRITÉ, décidée à la main par le groupe : volet_ia/suspectes.csv (preparer_suspectes.py) ;
  - la DÉCISION DE LA VIGIE, prise automatiquement, avec les deux règles du sujet :
      1. le prix lu par la Vigie (table verifications de la M5, prétraitement retenu) diffère du prix saisi ;
      2. une photo de l'annonce est presque identique à celle d'une autre annonce (empreinte M4).
 
              | Vigie : suspecte | Vigie : conforme
  vraie suspecte |   VP (bien vu)   |   FN (raté)
  vraie conforme |   FP (fausse alerte) | VN (bien vu)
 
  précision = VP / (VP + FP) : quand la Vigie alerte, a-t-elle raison ?
  rappel    = VP / (VP + FN) : parmi les vraies suspectes, combien la Vigie en trouve ?
 
Le prix saisi vient de la table verifications de la M5 (c'est le prix collecté par la M2) :
lancer la M5 (ou vigie.py) avant ce script.
 
Lancement depuis la racine du dépôt (après evaluer_pretraitements.py) :
    python volet_ia/matrice_confusion.py
Le résultat est ajouté à volet_ia/resultats_ia.md.
"""
import os
import sqlite3
from pathlib import Path
 
from dotenv import load_dotenv
 
from ocr_prix import pretraitement_retenu
from reference_commune import SUSPECTES, charger_reference
 
load_dotenv()
CHEMIN_BASE = Path(os.environ.get("VIGIE_BASE", "donnees/vigie.db"))
RAPPORT = Path("volet_ia/resultats_ia.md")
SEUIL_PHOTO = 40                      # même seuil que analyse_images.py (bits sur 256)
 
 
def distance(h1, h2):
    return bin(int(h1, 16) ^ int(h2, 16)).count("1")
 
 
def prix_saisis_en_base(con):
    """Prix saisis de la table verifications (M5), si elle existe ; sinon dictionnaire vide."""
    try:
        return {r[0]: r[1] for r in con.execute("SELECT annonce, prix_saisi FROM verifications")
                if r[1] is not None}
    except sqlite3.OperationalError:              # table absente : la M5 n'a pas encore tourné
        return {}
 
 
def prix_lus_par_la_vigie(con):
    """Prix affiché lu par la Vigie (M5, prétraitement retenu), à sa dernière vérification de chaque annonce."""
    return dict(con.execute("SELECT annonce, prix_lu FROM verifications v WHERE date = "
                            "(SELECT MAX(date) FROM verifications w WHERE w.annonce = v.annonce)"))


def annonces_photo_copiee(con):
    """Annonces dont une photo est à moins de SEUIL_PHOTO bits d'une photo d'une AUTRE annonce."""
    lignes = con.execute("SELECT annonce, phash FROM images "
                         "WHERE source = 'wouri' AND phash IS NOT NULL").fetchall()
    resultat = set()
    for i, (a, ha) in enumerate(lignes):
        for b, hb in lignes[i + 1:]:
            if a != b and distance(ha, hb) <= SEUIL_PHOTO:
                resultat.update((a, b))
    return resultat
 
 
def main():
    reference = [l for l in charger_reference() if l["suspecte"] is not None]
    if len(reference) < 30:
        raise SystemExit(f"Seulement {len(reference)} annonces avec suspecte = oui/non dans {SUSPECTES} : "
                         f"il en faut au moins 30.")
 
    con = sqlite3.connect(CHEMIN_BASE)
    saisis = prix_saisis_en_base(con)
    if not saisis:
        raise SystemExit("Table verifications vide ou absente : lancer d'abord la M5 (prix saisis).")
    lus = prix_lus_par_la_vigie(con)  # la décision évaluée est celle de la Vigie, pas une nouvelle lecture
    copiees = annonces_photo_copiee(con)
    con.close()
    origine = "table verifications (M5)"
    pretraitement = pretraitement_retenu()
    print(f"{len(reference)} annonces ; prix saisi et prix lu par la Vigie : {origine} ; "
          f"prétraitement retenu : {pretraitement}")
 
    vp = fp = fn = vn = 0
    erreurs = []
    for l in reference:
        annonce = l["annonce"]
        prix_saisi = saisis.get(annonce)
        prix_lu = lus.get(annonce)
        raisons = []
        if prix_lu is not None and prix_saisi is not None and prix_lu != prix_saisi:
            raisons.append(f"prix lu {prix_lu} ≠ saisi {prix_saisi}")
        if annonce in copiees:
            raisons.append("photo copiée")
        vigie = bool(raisons)                                      # décision de la Vigie
        verite = l["suspecte"]                                     # décision du groupe, à la main
        if vigie and verite:
            vp += 1
        elif vigie and not verite:
            fp += 1
            erreurs.append(f"{annonce} : fausse alerte ({', '.join(raisons)})")
        elif not vigie and verite:
            fn += 1
            erreurs.append(f"{annonce} : suspecte ratée (prix lu {prix_lu}, saisi {prix_saisi})")
        else:
            vn += 1
 
    precision = vp / (vp + fp) if vp + fp else 0.0
    rappel = vp / (vp + fn) if vp + fn else 0.0
    print(f"VP={vp} FP={fp} FN={fn} VN={vn} -> précision {precision:.0%}, rappel {rappel:.0%}")
    for e in erreurs:
        print("  ", e)
 
    texte = ["", "## Détection des annonces suspectes : matrice de confusion", "",
             f"Échantillon : {len(reference)} annonces ; vérité = `volet_ia/suspectes.csv` rempli à la main ; "
             f"prix saisi et prix lu par la Vigie : {origine}, prétraitement retenu « {pretraitement} » ; "
             f"photo copiée = empreinte à {SEUIL_PHOTO} bits ou moins (sur 256).", "",
             "| | Vigie : suspecte | Vigie : conforme |", "|---|---|---|",
             f"| **Vraiment suspecte** | {vp} (VP) | {fn} (FN) |",
             f"| **Vraiment conforme** | {fp} (FP) | {vn} (VN) |", "",
             f"- Précision = VP / (VP + FP) = {vp}/{vp + fp} = **{precision:.0%}**",
             f"- Rappel = VP / (VP + FN) = {vp}/{vp + fn} = **{rappel:.0%}**", ""]
    if erreurs:
        texte += ["Erreurs :", ""] + [f"- {e}" for e in erreurs]
    ancien = RAPPORT.read_text(encoding="utf-8") if RAPPORT.exists() else "# Volet IA\n"
    ancien = ancien.split("\n## Détection des annonces suspectes")[0].rstrip("\n") + "\n"   # pas de doublon
    RAPPORT.write_text(ancien + "\n".join(texte) + "\n", encoding="utf-8")
    print(f"Ajouté à {RAPPORT}")
 
 
if __name__ == "__main__":
    main()
 