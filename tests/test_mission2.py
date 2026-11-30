from pathlib import Path

import pytest
from pydantic import ValidationError

from mission1 import ouvrir_bd
from mission2 import Annonce, Partenaire, lire_fiche, lire_liste, lire_partenaire, Stockage

import asyncio

from scrapy.http import HtmlResponse, Request

import mission2
from mission1 import Config
from mission2 import MiddlewareJournal, PipelineStockage, SpiderWouri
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

CFG = Config(url="http://127.0.0.1:8001", groupe="G10",
             mot_de_passe="x", courriel="test@example.org")


def test_spider_liste_suit_fiches_et_pagination():
    spider = SpiderWouri(cfg=CFG, jour=JOUR)
    url = CFG.url + "/annonces/"
    reponse = HtmlResponse(url, body=page("liste_page1.html").encode("utf-8"),
                           encoding="utf-8")
    sorties = list(spider.parse_liste(reponse))
    items = [s for s in sorties if isinstance(s, dict)]
    requetes = [s for s in sorties if isinstance(s, Request)]
    assert items[0]["type"] == "liste"
    assert len(requetes) == 13  # 12 fiches + la page suivante
    assert requetes[-1].url == CFG.url + "/annonces/?page=2"


def test_pipeline_enregistre_une_fiche():
    conn = ouvrir_bd(":memory:")
    pipeline = PipelineStockage(conn)
    brut = lire_fiche(page("fiche_a0001.html"), "/annonce/la-saison-des-tisserands-a0001", JOUR)
    pipeline.process_item({"type": "fiche", "brut": brut})
    assert compter(conn, "annonces") == 1


def test_middleware_429_respecte_retry_after(monkeypatch):
    pauses = []

    async def faux_sleep(secondes):
        pauses.append(secondes)

    monkeypatch.setattr(mission2.asyncio, "sleep", faux_sleep)
    mw = MiddlewareJournal(ouvrir_bd(":memory:"))
    requete = Request(CFG.url + "/annonces/")
    reponse = HtmlResponse(requete.url, status=429, headers={"Retry-After": "7"},
                           body=b"", request=requete)
    suite = asyncio.run(mw.process_response(requete, reponse))
    assert pauses == [7.0]
    assert isinstance(suite, Request)
    assert suite.meta["essais_vigie"] == 1
    assert mw.conn.execute("SELECT statut FROM requetes").fetchone() == (429,)