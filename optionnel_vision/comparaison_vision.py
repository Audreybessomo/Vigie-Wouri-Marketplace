"""Partie optionnelle : modèle de vision et OCR comparés sur l'échantillon de référence.

Pour chaque méthode : taux de prix correctement lus (référence relevée à la main, m5_lecture/reference.csv)
et temps moyen par capture. Le modèle est lu dans la table analyses_vision (remplie par
« python optionnel_vision/vision.py --reference ») ; l'OCR de la Vigie est relancé ici et chronométré.
Le tableau indique aussi le nom, la taille et la version du modèle, et la machine utilisée.

    python optionnel_vision/comparaison_vision.py
    python optionnel_vision/comparaison_vision.py --modele gemma3:4b
"""
import argparse
import platform
import subprocess
import sys
import time
from pathlib import Path

import httpx2
from PIL import Image

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from m5_lecture import lecture_prix, verifier  # noqa: E402
from m5_lecture.taux_reference import charger_reference, taux  # noqa: E402
from optionnel_vision import vision  # noqa: E402


def lectures_du_modele(con, modele):
    """{annonce: (prix lu, durée)} : dernière analyse de chaque annonce par ce modèle."""
    lignes = con.execute("""SELECT annonce, prix_affiche, duree_s FROM analyses_vision a WHERE modele = ?
                            AND jour = (SELECT MAX(jour) FROM analyses_vision b
                                        WHERE b.annonce = a.annonce AND b.modele = a.modele)""", (modele,))
    return {annonce: (prix, duree) for annonce, prix, duree in lignes}


def lectures_ocr(con, annonces):
    """{annonce: (prix lu, durée)} : l'OCR de la Vigie (mission 5) relancé sur chaque capture."""
    captures = {a: chemin for a, chemin, *_ in verifier.dernieres_captures(con)}
    lus = {}
    for annonce in annonces:
        if annonce in captures:
            depart = time.perf_counter()
            with Image.open(RACINE / captures[annonce]) as capture:
                prix = lecture_prix.lire_prix_affiche(capture)["prix"]
            lus[annonce] = (prix, time.perf_counter() - depart)
    return lus


def machine():
    """Processeur et mémoire de la machine (macOS : sysctl ; ailleurs : ce que Python en sait)."""
    try:
        puce = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout
        memoire = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout)
        return f"{puce.strip()}, {memoire / 2**30:.0f} Go de mémoire, {platform.system()} {platform.release()}"
    except (OSError, ValueError):
        return f"{platform.processor() or platform.machine()}, {platform.system()} {platform.release()}"


def description_du_modele(modele):
    try:
        with httpx2.Client() as client:
            version, details = vision.verifier_ollama(client, modele)
        return (f"{modele} : famille {details.get('family', '?')}, {details.get('parameter_size', '?')} "
                f"paramètres, quantification {details.get('quantization_level', '?')}, Ollama {version}")
    except SystemExit as e:
        return f"{modele} (détails indisponibles : {e})"


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    options.add_argument("--modele", default=vision.MODELE)
    args = options.parse_args()

    reference = charger_reference()
    con = verifier.ouvrir()
    con.executescript(vision.SCHEMA)
    methodes = {f"Modèle de vision ({args.modele})": lectures_du_modele(con, args.modele),
                "OCR Tesseract de la Vigie": lectures_ocr(con, reference)}

    print(f"Échantillon : {len(reference)} annonces relevées à la main (m5_lecture/reference.csv)\n")
    print("| Méthode | Prix bien lus | Taux | Temps moyen par capture |")
    print("|---|---|---|---|")
    erreurs = {}
    for nom, lus in methodes.items():
        bons, total, erreurs[nom] = taux(reference, {a: prix for a, (prix, _) in lus.items()})
        durees = [d for a, (_, d) in lus.items() if a in reference and d is not None]
        moyenne = f"{sum(durees) / len(durees):.2f} s" if durees else "non mesuré"
        print(f"| {nom} | {bons} sur {total} | {bons / total:.0%} | {moyenne} |")
    print(f"\nModèle : {description_du_modele(args.modele)}")
    print(f"Machine : {machine()}")
    for nom, liste in erreurs.items():
        if liste:
            print(f"\nErreurs, {nom} :")
            for annonce, attendu, lu in liste:
                print(f"  {annonce} : attendu {attendu}, lu {lu}")
