from pathlib import Path

import pytest
from pydantic import ValidationError

from mission1 import ouvrir_bd
from mission2 import Annonce, Partenaire, lire_fiche, lire_liste, lire_partenaire, Stockage

FIXTURES = Path(__file__).parent / "fixtures"
JOUR = "2026-11-30"


def page(nom):
    return (FIXTURES / nom).read_text(encoding="utf-8")


def test_lire_liste():
    r = lire_liste(page("liste_page1.html"))
    assert len(r["annonces"]) == 12
    assert r["annonces"][0]["id"] == "A0001"
    assert r["annonces"][0]["url"] == "/annonce/la-saison-des-tisserands-a0001"
    assert r["suivante"] == "/annonces/?page=2"
    assert len(r["jeton"]) == 16


def test_lire_fiche():
    r = lire_fiche(page("fiche_a0001.html"), "/annonce/la-saison-des-tisserands-a0001", JOUR)
    annonce = Annonce(**r["annonce"])  # la validation Pydantic passe
    assert annonce.id == "A0001"
    assert annonce.titre == "La saison des tisserands"
    assert annonce.auteur == "Inès Simo"
    assert annonce.isbn == "9782087985418"
    assert annonce.prix == 14000
    assert annonce.etat == "usé"
    assert annonce.partenaire == "librairie-mont-febe"
    assert str(annonce.publiee_le) == "2026-11-12"
    assert len(annonce.jeton) == 16


def test_photos_de_la_fiche():
    r = lire_fiche(page("fiche_a0001.html"), "/annonce/x", JOUR)
    assert sorted(l for _, l in r["photos"]) == [400, 800, 1200]


def test_lire_partenaire():
    r = lire_partenaire(page("partenaire_coin_du_lecteur.html"),
                        "/partenaire/le-coin-du-lecteur", JOUR)
    p = Partenaire(**r["partenaire"])
    assert p.id == "P01"
    assert p.nom == "Le Coin du Lecteur"
    assert p.adresse == "Bonamoussadi, Douala"
    assert p.nb_annonces == 13
    assert len(p.jeton) == 16
    assert len(r["photos"]) == 6  # 2 photos de ville x 3 tailles


def test_annonce_invalide_rejetee():
    brut = lire_fiche(page("fiche_a0001.html"), "/x", JOUR)["annonce"]
    with pytest.raises(ValidationError):
        Annonce(**{**brut, "prix": -5})
    with pytest.raises(ValidationError):
        Annonce(**{**brut, "isbn": "123"})
    with pytest.raises(ValidationError):
        Annonce(**{**brut, "etat": "cassé"})

def compter(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def stockage():
    conn = ouvrir_bd(":memory:")
    return Stockage(conn), conn


def test_enregistrer_fiche():
    s, conn = stockage()
    brut = lire_fiche(page("fiche_a0001.html"), "/annonce/la-saison-des-tisserands-a0001", JOUR)
    assert s.enregistrer_fiche(brut) is True
    assert compter(conn, "annonces") == 1
    assert compter(conn, "photos") == 3
    assert compter(conn, "controles") == 1


def test_deux_executions_le_meme_jour_sans_doublons():
    s, conn = stockage()
    brut = lire_fiche(page("fiche_a0001.html"), "/annonce/la-saison-des-tisserands-a0001", JOUR)
    s.enregistrer_fiche(brut)
    s.enregistrer_fiche(brut)
    assert compter(conn, "annonces") == 1
    assert compter(conn, "photos") == 3
    assert compter(conn, "controles") == 1


def test_annonce_invalide_rejetee_et_journalisee(caplog):
    s, conn = stockage()
    brut = lire_fiche(page("fiche_a0001.html"), "/annonce/x", JOUR)
    brut["annonce"]["prix"] = -5
    assert s.enregistrer_fiche(brut) is False
    assert compter(conn, "annonces") == 0
    assert "rejetée" in caplog.text
    assert compter(conn, "controles") == 1  # le jeton a quand même été rencontré


def test_enregistrer_partenaire_et_ses_photos():
    s, conn = stockage()
    brut = lire_partenaire(page("partenaire_coin_du_lecteur.html"),
                           "/partenaire/le-coin-du-lecteur", JOUR)
    assert s.enregistrer_partenaire(brut) is True
    assert compter(conn, "partenaires") == 1
    assert compter(conn, "photos_partenaires") == 6
    assert compter(conn, "photos") == 0  # les photos de ville ne vont pas dans photos
    assert conn.execute(
        "SELECT partenaire FROM photos_partenaires LIMIT 1"
    ).fetchone() == ("P01",)

def test_jeton_de_la_liste_enregistre():
    s, conn = stockage()
    liste = lire_liste(page("liste_page1.html"))
    s.enregistrer_liste(liste, "/annonces/", JOUR)
    assert conn.execute("SELECT source FROM controles").fetchone() == ("html",)