"""Volet IA : comparaison des prétraitements et matrice de confusion, sur des données d'exemple."""
from volet_ia.comparaison_pretraitements import CANDIDATS, mesurer, retenir
from volet_ia.matrice_confusion import matrice, precision_rappel


def test_mesurer_et_retenir_le_meilleur_pretraitement():
    reference = {"A0001": 14000, "A0013": 11500, "A0023": 5000}
    captures = {"A0001": "c1.png", "A0013": "c13.png", "A0023": "c23.png"}
    lectures = {  # prix lu par annonce selon les prétraitements (simulé)
        ("aucun",): {"A0001": 14000, "A0013": 41500, "A0023": None},
        ("agrandi_binarise",): {"A0001": 14000, "A0013": 11500, "A0023": 5000},
    }
    lire = lambda chemin, methodes: lectures.get(methodes, {}).get(
        {v: k for k, v in captures.items()}[chemin])
    resultats = mesurer(reference, captures, lire)
    assert ("aucun", 1, 3) in resultats and ("agrandissement + binarisation", 3, 3) in resultats
    assert retenir(resultats) == "agrandissement + binarisation"


def test_a_taux_egal_le_plus_simple_est_retenu():
    resultats = [(nom, 3, 3) for nom in CANDIDATS]
    assert len(CANDIDATS[retenir(resultats)]) == 1


def test_matrice_de_confusion_precision_et_rappel():
    verite = {"A1": True, "A2": True, "A3": False, "A4": False, "A5": True}
    prediction = {"A1": True, "A2": False, "A3": True, "A4": False, "A5": True}
    m = matrice(verite, prediction)
    assert m == {"vp": 2, "fp": 1, "fn": 1, "vn": 1}
    assert precision_rappel(m) == (2 / 3, 2 / 3)
    assert precision_rappel({"vp": 0, "fp": 0, "fn": 0, "vn": 3}) == (None, None)
