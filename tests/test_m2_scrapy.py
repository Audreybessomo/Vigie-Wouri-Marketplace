"""Mission 2 : l'araignée Scrapy, la validation et l'enregistrement, sur les pages enregistrées (sans le site)."""
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from scrapy.exceptions import DropItem
from scrapy.http import HtmlResponse, Request, Response

from m1_collecte import mission1
from m2_collecte import intermediaires
from m2_collecte.araignee import AnnoncesSpider
from m2_collecte.pipelines import SQLitePipeline, ValidationPipeline

FIXTURES = Path(__file__).parent / "fixtures"
BASE = "http://127.0.0.1:8000"


def page(nom, chemin):
    return HtmlResponse(url=BASE + chemin, body=(FIXTURES / nom).read_bytes(), encoding="utf-8",
                        request=Request(BASE + chemin))


def elements(sorties, type_):
    return [s for s in sorties if isinstance(s, dict) and s["_type"] == type_]


def test_la_liste_mene_aux_fiches_et_a_la_page_suivante():
    sorties = list(AnnoncesSpider().parse_liste(page("liste_page1.html", "/annonces/")))
    adresses = [s.url for s in sorties if isinstance(s, Request)]
    assert len([a for a in adresses if "/annonce/" in a]) == 12
    assert BASE + "/annonces/?page=2" in adresses
    assert elements(sorties, "controle")[0]["chemin"] == "/annonces/"


def test_une_fiche_donne_l_annonce_et_ses_photos_en_adresses_completes():
    sorties = list(AnnoncesSpider().parse_fiche(page("fiche_a0001.html", "/annonce/la-saison-des-tisserands-a0001")))
    (annonce,) = elements(sorties, "annonce")
    assert annonce["id"] == "A0001" and annonce["prix"] == 14000 and annonce["partenaire"] == "librairie-mont-febe"
    photos = elements(sorties, "photo")
    assert sorted(p["largeur"] for p in photos) == [400, 800, 1200]
    assert all(p["url"].startswith(BASE + "/images/") for p in photos)  # comme la mission 3


def test_validation_et_enregistrement_sans_doublon():
    con = sqlite3.connect(":memory:")
    validation, sqlite = ValidationPipeline(con), SQLitePipeline(con)
    sorties = list(AnnoncesSpider().parse_fiche(page("fiche_a0001.html", "/annonce/la-saison-des-tisserands-a0001")))
    sorties += list(AnnoncesSpider().parse_partenaire(page("partenaire_coin_du_lecteur.html", "/partenaire/le-coin-du-lecteur")))
    for _ in range(2):  # deux collectes le même jour
        for element in sorties:
            sqlite.process_item(validation.process_item(element))
    compter = lambda table: con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    assert (compter("annonces"), compter("partenaires"), compter("photos"), compter("photos_partenaires")) == (1, 1, 3, 6)
    assert compter("controles") == 2
    assert con.execute("SELECT id, prix, partenaire FROM annonces").fetchone() == ("A0001", 14000, "librairie-mont-febe")


def test_une_annonce_invalide_est_rejetee_et_journalisee():
    con = sqlite3.connect(":memory:")
    (annonce,) = elements(AnnoncesSpider().parse_fiche(page("fiche_a0001.html", "/annonce/x-a0001")), "annonce")
    with pytest.raises(DropItem):
        ValidationPipeline(con).process_item(dict(annonce, prix=0, isbn="123"))
    assert con.execute("SELECT type FROM rejets").fetchall() == [("annonce",)]


def test_chaque_requete_est_journalisee_dans_requetes():
    con = mission1.ouvrir_bd(":memory:")
    mw = intermediaires.JournalRequetesMiddleware(con)
    requete = Request(BASE + "/annonces/", meta={"download_latency": 0.25})
    mw.process_response(requete, Response(requete.url, status=200, body=b"page"))
    assert con.execute("SELECT source, url, statut, octets, duree_ms FROM requetes").fetchall() == [
        ("wouri", BASE + "/annonces/", 200, 4, 250)]


@pytest.mark.parametrize("entetes, attente", [({"Retry-After": "7"}, 7.0), ({}, 5.0)])
def test_un_429_met_scrapy_en_pause(monkeypatch, entetes, attente):
    appels = []
    moteur = SimpleNamespace(pause=lambda: appels.append("pause"), unpause=lambda: None)
    monkeypatch.setattr(intermediaires.reactor, "callLater", lambda delai, f: appels.append(delai))
    mw = intermediaires.RetryAfterMiddleware(SimpleNamespace(engine=moteur))
    requete = Request(BASE + "/annonces/")
    resultat = mw.process_response(requete, Response(requete.url, status=429, headers=entetes))
    assert isinstance(resultat, Request) and resultat.meta["essai_refus"] == 1
    assert appels == ["pause", attente]
