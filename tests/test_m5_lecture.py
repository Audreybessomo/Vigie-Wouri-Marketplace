"""Mission 5 : lecture des captures, comparaison au prix saisi et annonces suspectes, sans le site.

Les captures de tests/fixtures/captures/ ont été prises une fois sur le site (groupe G10) :
  A0001 sans bandeau, prix 14 000 ; A0013 bandeau 11 500 (prix saisi 14 500) ;
  A0023 bandeau 5 000 (prix saisi 7 500) ; A0038 bandeau 18 500 (conforme).
Les tests de lecture réelle sont ignorés si Tesseract n'est pas installé.
"""
import sqlite3
from pathlib import Path

import pytest
from PIL import Image

from m5_lecture import lecture_prix
from m5_lecture.taux_reference import taux
from m5_lecture.verifier import SCHEMA, comparer, distance, executer, photos_proches

CAPTURES = Path(__file__).parent / "fixtures" / "captures"
tesseract = pytest.mark.skipif(not lecture_prix.tesseract_disponible(), reason="Tesseract n'est pas installé")


# ---------------------------------------------------------------- Règles, sans OCR
@pytest.mark.parametrize("texte, prix", [
    ("PROMO\n11 500 FCFA", 11500), ("Prix : 14 000 FCFA", 14000), ("PROMO\n21000FCFA", 21000),
    ("Prix : 3 500 FCFA", 3500), ("La saison des tisserands", None), ("", None)])
def test_extraire_prix(texte, prix):
    assert lecture_prix.extraire_prix(texte) == prix


@pytest.mark.parametrize("texte, jeton", [
    ("Contrôle visuel : 0CAA5F73", "0CAA5F73"),
    ("Controle visuel : OCAASF73", "0CAA5F73"),   # O lu à la place de 0, S à la place de 5
    ("Controle visuel : DDIEF351", "DD1EF351"),   # I lu à la place de 1
    ("Controle visuel : 51F1lEABC", None),        # 9 caractères : rejeté plutôt que deviné
    ("", None)])
def test_extraire_jeton(texte, jeton):
    assert lecture_prix.extraire_jeton(texte) == jeton


def test_comparer():
    assert comparer(14500, 11500) == (-3000, "ecart")
    assert comparer(18500, 18500) == (0, "conforme")
    assert comparer(14500, None) == (None, "illisible")
    assert comparer(None, 9000) == (None, "prix_saisi_inconnu")


def test_photos_presque_identiques_entre_annonces_differentes():
    base = "f" * 64                              # empreinte de 256 bits, en hexadécimal
    proche = "0" + "f" * 63                      # 4 bits de différence
    loin = "0" * 64                              # 256 bits de différence
    images = [("A0011", "u1", base), ("A0109", "u2", proche), ("A0011", "u3", proche), ("A0050", "u4", loin)]
    assert distance(base, proche) == 4
    paires = [(a, b, d) for a, b, d, *_ in photos_proches(images)]
    # deux paires A0011/A0109 (u1-u2 : 4 bits, u2-u3 : 0 bit) ; jamais une annonce avec elle-même ni A0050
    assert paires == [("A0011", "A0109", 4), ("A0109", "A0011", 0)]


def test_detection_du_bandeau_par_sa_couleur():
    assert lecture_prix.zone_du_bandeau(Image.open(CAPTURES / "A0013.png")) is not None
    assert lecture_prix.zone_du_bandeau(Image.open(CAPTURES / "A0001.png")) is None


def test_taux_sur_la_reference():
    assert taux({"A0001": 14000, "A0013": 11500}, {"A0001": 14000, "A0013": 41500}) == (1, 2, [("A0013", 11500, 41500)])


# ---------------------------------------------------------------- Étape complète, OCR simulé
def base_de_test():
    con = sqlite3.connect(":memory:")
    con.executescript(SCHEMA)
    con.executescript("""
        CREATE TABLE captures (annonce TEXT, chemin TEXT, sha256 TEXT, date TEXT, url TEXT, navigateur TEXT);
        CREATE TABLE annonces (id TEXT, prix INTEGER, date_collecte TEXT);
        CREATE TABLE images (url TEXT, annonce TEXT, phash TEXT);""")
    for annonce, prix in (("A0001", 14000), ("A0013", 14500)):
        con.execute("INSERT INTO captures VALUES (?, ?, 'x', '2026-11-30T10:00:00', ?, 'chromium')",
                    (annonce, str(CAPTURES / f"{annonce}.png"), f"http://127.0.0.1:8000/annonce/x-{annonce.lower()}"))
        con.execute("INSERT INTO annonces VALUES (?, ?, '2026-11-30')", (annonce, prix))
    con.executemany("INSERT INTO images VALUES (?, ?, ?)", [("u1", "A0001", "f" * 64), ("u2", "A0013", "0" + "f" * 63)])
    return con


def test_executer_signale_et_ne_cree_pas_de_doublon():
    con = base_de_test()
    lus = {"A0001": {"prix": 14000, "source": "page"}, "A0013": {"prix": 11500, "source": "bandeau"}}
    lire_prix = lambda capture: lus["A0013" if capture.height > 600 else "A0001"]
    for _ in range(2):  # deux exécutions le même jour
        bilan = executer(con, "2026-11-30", lire_prix=lire_prix, lire_jeton=lambda capture: "0CAA5F73")
    assert bilan["conforme"] == 1 and bilan["ecart"] == 1
    assert con.execute("SELECT annonce, prix_saisi, prix_lu, ecart, statut FROM verifications ORDER BY annonce").fetchall() == [
        ("A0001", 14000, 14000, 0, "conforme"), ("A0013", 14500, 11500, -3000, "ecart")]
    assert sorted(con.execute("SELECT annonce, type FROM signalements")) == [
        ("A0001", "photo"), ("A0013", "photo"), ("A0013", "prix")]
    assert con.execute("SELECT COUNT(*) FROM controles WHERE source = 'capture'").fetchone()[0] == 2


# ---------------------------------------------------------------- Lecture réelle avec Tesseract
@tesseract
@pytest.mark.parametrize("annonce, prix, source", [
    ("A0001", 14000, "page"), ("A0013", 11500, "bandeau"), ("A0023", 5000, "bandeau"), ("A0038", 18500, "bandeau")])
def test_lecture_reelle_du_prix_affiche(annonce, prix, source):
    lu = lecture_prix.lire_prix_affiche(Image.open(CAPTURES / f"{annonce}.png"))
    assert (lu["prix"], lu["source"]) == (prix, source)


@tesseract
def test_lecture_reelle_du_controle_visuel():
    assert lecture_prix.lire_controle_visuel(Image.open(CAPTURES / "A0001.png")) == "D597BD24"
