"""Volet cybersécurité : retirer toutes les métadonnées d'une image avant de la republier.

Les photos des partenaires peuvent contenir des métadonnées EXIF : l'appareil, la date et surtout la
position GPS de la prise de vue. Ce script recopie uniquement les pixels dans une image neuve : les
métadonnées (EXIF, GPS, XMP, commentaires, profil de couleur) ne sont donc jamais recopiées.

Usage : python -m volet_cyber.nettoyer_metadonnees photo.jpg photo_propre.jpg
        python -m volet_cyber.nettoyer_metadonnees dossier_photos/ dossier_propre/
"""
import sys
from pathlib import Path

from PIL import Image, ImageOps

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def nettoyer(source, destination):
    """Écrit dans `destination` une copie de l'image `source` sans aucune métadonnée."""
    source, destination = Path(source), Path(destination)
    with Image.open(source) as image:
        format_image = image.format
        # 1. Appliquer l'orientation EXIF aux pixels : sans elle, la photo nettoyée serait tournée
        image = ImageOps.exif_transpose(image)
        # 2. Se ramener à un mode simple (une image en palette perdrait ses couleurs)
        if image.mode not in ("RGB", "RGBA", "L"):
            image = image.convert("RGBA" if "transparency" in image.info else "RGB")
        if format_image == "JPEG" and image.mode == "RGBA":
            image = image.convert("RGB")  # le JPEG ne gère pas la transparence
        # 3. Une image neuve, construite à partir des seuls pixels : aucune métadonnée n'est copiée
        propre = Image.frombytes(image.mode, image.size, image.tobytes())
    destination.parent.mkdir(parents=True, exist_ok=True)
    options = {"quality": 95} if format_image == "JPEG" else {}
    propre.save(destination, format=format_image, **options)
    return destination


def nettoyer_dossier(dossier_source, dossier_destination):
    """Nettoie toutes les images d'un dossier ; renvoie le nombre d'images traitées."""
    nombre = 0
    for fichier in sorted(Path(dossier_source).iterdir()):
        if fichier.suffix.lower() in EXTENSIONS:
            nettoyer(fichier, Path(dossier_destination) / fichier.name)
            nombre += 1
    return nombre


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    source, destination = Path(sys.argv[1]), Path(sys.argv[2])
    if source.is_dir():
        print(f"{nettoyer_dossier(source, destination)} image(s) nettoyée(s) dans {destination}")
    else:
        print(f"Image nettoyée : {nettoyer(source, destination)}")
