"""Mission 4 : téléchargeur, Wikimedia Commons, empreintes et EXIF, sans le site ni Internet.

Les réponses du site et de l'API Commons sont simulées (httpx2.MockTransport) ; les images sont fabriquées
avec Pillow.
"""
import asyncio
import hashlib
import random
import sys
from pathlib import Path

import httpx2
import pytest
from PIL import Image, ImageDraw, ImageEnhance

from m1_collecte import mission1
from m4_telechargement import analyse_images, telechargeur

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "m4_telechargement"))
import commons  # noqa: E402  (commons.py importe telechargeur comme un module voisin)

URL = "http://wouri.test/images/a/p1-1200.jpg"
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200


def lancer(site, tmp_path, connu=None):
    """Télécharge URL depuis un faux site ; renvoie (résultat, statuts enregistrés dans la table requetes)."""
    con = mission1.ouvrir_bd(":memory:")
    rythme = telechargeur.Rythme(0.0, None, con, "wouri")

    async def scenario():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(site)) as client:
            return await telechargeur.telecharger(client, asyncio.Semaphore(2), rythme, URL, connu, tmp_path)
    resultat = asyncio.run(scenario())
    return resultat, [statut for (statut,) in con.execute("SELECT statut FROM requetes ORDER BY id")]


def image_jpeg(contenu=JPEG, **entetes):
    return httpx2.Response(200, content=contenu, headers={"Content-Type": "image/jpeg", **entetes})


# ---------------------------------------------------------------- Téléchargeur
def test_if_none_match_une_image_inchangee_n_est_pas_retelechargee(tmp_path):
    envoyes = []

    def site(requete):
        envoyes.append(requete.headers.get("If-None-Match"))
        if requete.headers.get("If-None-Match") == '"v1"':
            return httpx2.Response(304)                 # « vous l'avez déjà »
        return image_jpeg(ETag='"v1"')

    premier, _ = lancer(site, tmp_path)
    assert premier["statut"] == "telechargee" and premier["etag"] == '"v1"'

    second, statuts = lancer(site, tmp_path, connu=premier)  # 2e exécution : l'ETag est connu
    assert envoyes == [None, '"v1"']                         # If-None-Match envoyé seulement la 2e fois
    assert second["statut"] == "inchangee" and statuts == [304]
    assert second["octets"] == len(JPEG)                     # volume économisé, compté dans le bilan


@pytest.mark.parametrize("reponse, motif", [
    (httpx2.Response(200, content=b"<html>erreur</html>", headers={"Content-Type": "text/html"}), "type refusé"),
    (image_jpeg(b"<html>je ne suis pas une image</html>"), "pas une image"),      # le serveur ment sur le type
    (image_jpeg(**{"Content-Length": str(telechargeur.TAILLE_MAX + 1)}), "trop grande"),
])
def test_ce_qui_n_est_pas_une_image_est_refuse_sans_rien_ecrire(tmp_path, reponse, motif):
    resultat, _ = lancer(lambda requete: reponse, tmp_path)
    assert resultat["statut"] == "refusee" and motif in resultat["motif"]
    assert list(tmp_path.iterdir()) == []                    # aucun fichier, même partiel


def test_reprise_apres_une_erreur_temporaire(tmp_path, monkeypatch):
    monkeypatch.setattr(mission1, "ATTENTE_PAR_DEFAUT", 0)   # pas de vraie attente pendant le test
    suite = iter(["coupure", 500, 200])

    def site(requete):
        etape = next(suite)
        if etape == "coupure":
            raise httpx2.ConnectError("coupure réseau", request=requete)
        return httpx2.Response(500) if etape == 500 else image_jpeg()

    resultat, statuts = lancer(site, tmp_path)
    assert resultat["statut"] == "telechargee"
    assert statuts == [None, 500, 200]                       # les 3 essais sont journalisés


def test_ecriture_par_blocs_et_sha256(tmp_path):
    grosse = JPEG + bytes(range(256)) * 1000                 # 256 Ko : plusieurs blocs de 64 Ko
    resultat, _ = lancer(lambda requete: image_jpeg(grosse), tmp_path)
    assert Path(resultat["chemin"]).read_bytes() == grosse
    assert resultat["sha256"] == hashlib.sha256(grosse).hexdigest()
    assert list(tmp_path.glob("*.part")) == []               # le fichier temporaire a disparu


# ---------------------------------------------------------------- Wikimedia Commons
@pytest.mark.parametrize("code, nom, autorisee", [
    ("cc-by-sa-4.0", "CC BY-SA 4.0", True),
    ("cc-by-2.0", "CC BY 2.0", True),
    ("cc0", "CC0", True),
    ("pd", "Public domain", True),
    ("cc-by-nc-sa-4.0", "CC BY-NC-SA 4.0", False),          # pas d'usage commercial : refusée
    ("cc-by-nd-3.0", "CC BY-ND 3.0", False),                # pas de modification : refusée
    ("", "Fair use", False),
])
def test_seules_les_licences_autorisees_sont_retenues(code, nom, autorisee):
    meta = {"License": {"value": code}, "LicenseShortName": {"value": nom}}
    assert commons.licence_autorisee(meta) is autorisee


def test_mention_de_credit_generee():
    meta = {"Artist": {"value": '<a href="//commons.wikimedia.org/wiki/User:Bamiboi">Bamiboi</a>'}}
    auteur = commons.texte(meta, "Artist")                   # le HTML de l'API est retiré
    assert auteur == "Bamiboi"
    assert commons.mention_credit("File:BEAC.jpg", auteur, "CC BY-SA 4.0",
                                  "https://creativecommons.org/licenses/by-sa/4.0",
                                  "https://commons.wikimedia.org/wiki/File:BEAC.jpg") == (
        "« BEAC.jpg », Bamiboi, CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0), "
        "via Wikimedia Commons : https://commons.wikimedia.org/wiki/File:BEAC.jpg")


def fichier_commons(titre, mime="image/jpeg"):
    return {"ns": 6, "title": titre, "imageinfo": [{"mime": mime, "url": f"https://upload.test/{titre}"}]}


def test_commons_suit_la_continuation_des_resultats():
    demandes = []

    def api(requete):
        params = dict(requete.url.params)
        demandes.append(params)
        if "gcmcontinue" not in params:                      # 1re page : l'API annonce une suite
            return httpx2.Response(200, json={
                "continue": {"gcmcontinue": "page-2", "continue": "gcmcontinue||"},
                "query": {"pages": [fichier_commons("File:A.jpg"), fichier_commons("File:B.jpg")]}})
        return httpx2.Response(200, json={"query": {"pages": [   # 2e page : plus de suite
            fichier_commons("File:C.jpg"), fichier_commons("File:D.webm", "video/webm")]}})

    async def chercher(maximum):
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(api)) as client:
            return await commons.fichiers_de_la_ville(client, mission1.creer_limiteur("commons"),
                                                      "Douala", "Category:Douala", maximum)

    trouves = asyncio.run(chercher(10))
    assert [f["titre"] for f in trouves] == ["File:A.jpg", "File:B.jpg", "File:C.jpg"]  # la vidéo est ignorée
    assert len(demandes) == 2 and demandes[1]["gcmcontinue"] == "page-2"
    assert demandes[0]["gcmtitle"] == "Category:Douala"
    assert int(demandes[0]["iiurlwidth"]) <= 800                                       # miniatures ≤ 800 px

    demandes.clear()
    assert len(asyncio.run(chercher(2))) == 2 and len(demandes) == 1  # assez d'images : pas de requête de plus


# ---------------------------------------------------------------- Empreinte perceptuelle et EXIF
def photo(chemin, graine, luminosite=1.0, qualite=90):
    """Une « photo » faite de rectangles de couleur, toujours la même pour une même graine."""
    alea = random.Random(graine)
    image = Image.new("RGB", (400, 300), "white")
    dessin = ImageDraw.Draw(image)
    for _ in range(25):
        x, y = alea.randrange(400), alea.randrange(300)
        dessin.rectangle([x, y, x + alea.randrange(20, 120), y + alea.randrange(20, 90)],
                         fill=tuple(alea.randrange(256) for _ in range(3)))
    ImageEnhance.Brightness(image).enhance(luminosite).save(chemin, quality=qualite)
    return chemin


def test_empreinte_perceptuelle_reconnait_une_photo_retouchee(tmp_path):
    originale = photo(tmp_path / "originale.jpg", graine=1)
    retouchee = photo(tmp_path / "retouchee.jpg", graine=1, luminosite=1.15, qualite=40)  # éclaircie, recompressée
    autre = photo(tmp_path / "autre.jpg", graine=2)
    empreinte = {p.stem: analyse_images.dhash(p) for p in (originale, retouchee, autre)}

    assert hashlib.sha256(originale.read_bytes()).digest() != hashlib.sha256(retouchee.read_bytes()).digest()
    assert len(empreinte["originale"]) * 4 == 256                                   # 256 bits
    assert analyse_images.distance(empreinte["originale"], empreinte["retouchee"]) < analyse_images.SEUIL
    assert analyse_images.distance(empreinte["originale"], empreinte["autre"]) > analyse_images.SEUIL


def test_exif_appareil_date_et_position_gps(tmp_path):
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = "TECNO", "CAMON 30"          # Make, Model
    exif[0x0132] = "2026:11:14 09:30:00"                      # DateTime
    exif[0x8825] = {1: "N", 2: (4.0, 3.0, 17.5), 3: "E", 4: (9.0, 46.0, 6.0)}   # GPS : Douala
    Image.new("RGB", (40, 30), "orange").save(tmp_path / "gps.jpg", exif=exif)
    Image.new("RGB", (40, 30), "orange").save(tmp_path / "sans.jpg")

    assert analyse_images.lire_exif(tmp_path / "gps.jpg") == {
        "appareil": "TECNO CAMON 30", "date_prise": "2026:11:14 09:30:00",
        "latitude": 4.054861, "longitude": 9.768333, "description": None}
    sans = analyse_images.lire_exif(tmp_path / "sans.jpg")
    assert sans["appareil"] is None and sans["latitude"] is None and sans["longitude"] is None
