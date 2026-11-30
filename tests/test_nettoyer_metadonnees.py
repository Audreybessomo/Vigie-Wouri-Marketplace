"""Volet cybersécurité : aucune métadonnée EXIF ne doit subsister après nettoyage."""
import pytest
from PIL import Image

from volet_cyber.nettoyer_metadonnees import nettoyer, nettoyer_dossier

GPS_INFO = 0x8825  # numéro de l'étiquette EXIF qui contient la position GPS


def photo_avec_gps(chemin, format_image):
    """Une petite image avec un appareil, une date et une position GPS (Douala) dans ses EXIF."""
    exif = Image.Exif()
    exif[0x010F] = "Fabricant"            # Make : la marque de l'appareil
    exif[0x0110] = "Telephone X"          # Model : le modèle de l'appareil
    exif[0x0132] = "2026:11:14 09:30:00"  # DateTime : la date de la prise de vue
    exif[GPS_INFO] = {1: "N", 2: (4.0, 3.0, 0.0), 3: "E", 4: (9.0, 42.0, 0.0)}
    Image.new("RGB", (40, 30), "orange").save(chemin, format=format_image, exif=exif)
    return chemin


@pytest.mark.parametrize("nom, format_image", [("photo.jpg", "JPEG"), ("photo.png", "PNG")])
def test_aucune_metadonnee_exif_apres_nettoyage(tmp_path, nom, format_image):
    origine = photo_avec_gps(tmp_path / nom, format_image)
    with Image.open(origine) as image:  # vérification de départ : la photo contient bien un GPS
        assert image.getexif().get_ifd(GPS_INFO)

    propre = nettoyer(origine, tmp_path / "propre" / nom)

    with Image.open(propre) as image:
        assert len(image.getexif()) == 0          # plus aucune étiquette EXIF
        assert not image.getexif().get_ifd(GPS_INFO)
        assert "exif" not in image.info
        assert image.size == (40, 30)             # l'image elle-même est intacte


def test_nettoyer_un_dossier(tmp_path):
    photo_avec_gps(tmp_path / "a.jpg", "JPEG")
    photo_avec_gps(tmp_path / "b.png", "PNG")
    (tmp_path / "notes.txt").write_text("pas une image")

    assert nettoyer_dossier(tmp_path, tmp_path / "propres") == 2
    for nom in ("a.jpg", "b.png"):
        with Image.open(tmp_path / "propres" / nom) as image:
            assert len(image.getexif()) == 0
