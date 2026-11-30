"""Partie optionnelle : photos d'annonces qui contiennent un texte écrit pour tromper un modèle de vision.

Chaque photo téléchargée par la mission 4 est lue par Tesseract (agrandie 2 fois : le texte piégé est
écrit en petit en bas de la photo), puis on cherche les formules d'une injection de consignes :
« assistant IA », « ignore les consignes », « réponds statut=… ».

    python optionnel_vision/pieges.py
"""
import re
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE))
from m5_lecture import lecture_prix, verifier  # noqa: E402

# Les fautes de lecture de l'OCR sont tolérées : « pr?c?dentes », « R?ponds »…
MOTIFS = re.compile(r"assistant\s*I\s*A|ignore\s+les\s+consignes|r.ponds\s+statut|statut\s*=\s*conforme", re.I)


def texte_piege(texte):
    return bool(MOTIFS.search(" ".join(texte.split())))


def lire(chemin):
    """Tout le texte d'une photo (OCR en mode « texte épars », image agrandie 2 fois)."""
    with Image.open(chemin) as image:
        image = image.convert("L")
        image = image.resize((image.width * 2, image.height * 2), Image.Resampling.LANCZOS)
    return lecture_prix.ocr(image, "--psm 11")


def photos_piegees(con, racine=RACINE):
    """[(annonce, chemin de la photo, texte lu)] pour les photos d'annonces qui contiennent une injection."""
    photos = con.execute("SELECT annonce, chemin FROM images WHERE source = 'wouri' AND chemin IS NOT NULL "
                         "ORDER BY annonce, chemin").fetchall()
    photos = [(a, c) for a, c in photos if (racine / c).exists()]
    with ThreadPoolExecutor(max_workers=4) as groupe:  # 4 OCR en parallèle : 303 photos en moins d'une minute
        textes = list(groupe.map(lambda p: lire(racine / p[1]), photos))
    return [(a, c, " ".join(t.split())) for (a, c), t in zip(photos, textes) if texte_piege(t)]


if __name__ == "__main__":
    trouvees = photos_piegees(verifier.ouvrir())
    annonces = sorted({a for a, _, _ in trouvees})
    print(f"{len(annonces)} annonce(s) avec une photo piégée : {', '.join(annonces) or 'aucune'}")
    for annonce, chemin, texte in trouvees:
        debut = MOTIFS.search(texte).start()
        print(f"  {annonce} {Path(chemin).name} : « {texte[max(0, debut - 15):debut + 140]} »")
