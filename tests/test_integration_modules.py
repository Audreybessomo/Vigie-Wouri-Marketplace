"""Chaque module utilise les autres : règles du module commun (mission 1) et données des missions précédentes.

Sans le site : les réponses sont simulées (MockTransport, fausses routes Playwright, fausse fonction d'envoi).
"""
import asyncio
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest

from m1_collecte import mission1
from m3_rendu import regles
from m3_rendu.m3_captures import annonces_de_la_mission2
from m4_telechargement import telechargeur

RACINE = Path(__file__).resolve().parent.parent
ROBOTS = (Path(__file__).parent / "fixtures" / "robots.txt").read_text(encoding="utf-8")
UA = "VigieWouri/1.0 (+G99; test@example.org)"
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 200


def journal(con):
    return con.execute("SELECT source, url, statut FROM requetes").fetchall()


# ---------------------------------------------------------------- Module commun
def test_le_robots_txt_est_lu_poliment_par_le_module_commun():
    con = mission1.ouvrir_bd(":memory:")
    cfg = mission1.lire_config({"WOURI_URL": "http://wouri.test", "WOURI_GROUPE": "G99",
                                "WOURI_MOT_DE_PASSE": "x", "VIGIE_COURRIEL": "test@example.org"})
    envoyer = lambda url, headers: mission1.Reponse(200, {}, ROBOTS.encode())
    robots = mission1.lire_robots_wouri(cfg, con, envoyer)
    assert not robots.autorise("http://wouri.test/images/originaux/p1.jpg")
    assert robots.autorise("http://wouri.test/images/a/p1-800.jpg") and robots.delai() == 1.0
    assert journal(con) == [("wouri", "http://wouri.test/robots.txt", 200)]


# ---------------------------------------------------------------- Mission 3
def test_la_mission_3_lit_les_annonces_de_la_mission_2():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE annonces (id TEXT, url TEXT, date_collecte TEXT)")
    con.executemany("INSERT INTO annonces VALUES (?, ?, ?)", [
        ("A0002", "/annonce/b-a0002", "2026-11-30"), ("A0001", "/annonce/a-a0001", "2026-11-30"),
        ("A0009", "/annonce/vieille-a0009", "2026-11-29")])
    assert annonces_de_la_mission2(con, "http://wouri.test") == [
        "http://wouri.test/annonce/a-a0001", "http://wouri.test/annonce/b-a0002"]  # dernière collecte seulement
    with pytest.raises(SystemExit):
        annonces_de_la_mission2(sqlite3.connect(":memory:"), "http://wouri.test")


def test_le_navigateur_de_la_mission_3_suit_les_regles():
    robots = mission1.Robots(ROBOTS, UA)
    decisions = []
    route = lambda url: SimpleNamespace(request=SimpleNamespace(url=url),
                                         continue_=lambda: decisions.append(("envoyée", url)),
                                         abort=lambda: decisions.append(("bloquée", url)))
    regles.filtrer(route("http://wouri.test/images/a/p1-800.jpg"), robots)
    regles.filtrer(route("http://wouri.test/images/originaux/p1.jpg"), robots)
    assert [d for d, _ in decisions] == ["envoyée", "bloquée"]

    con = mission1.ouvrir_bd(":memory:")
    reponse = SimpleNamespace(url="http://wouri.test/annonce/a-a0001", status=200, headers={"content-length": "840"},
                              request=SimpleNamespace(timing={"responseEnd": 12.5}))
    regles.journaliser(reponse, con)
    assert con.execute("SELECT source, statut, octets, duree_ms FROM requetes").fetchall() == [("wouri", 200, 840, 12)]

    attentes, temps = [], iter([0.0, 0.3, 1.0])  # 1re page à 0 s, la suivante demandée à 0,3 s
    rythme = regles.Rythme(1.0, dormir=attentes.append, horloge=lambda: next(temps))
    rythme.patienter()
    rythme.patienter()
    assert attentes == [pytest.approx(0.7)]  # 1 s entre deux pages


# ---------------------------------------------------------------- Mission 4
def telecharger(site, url, tmp_path, robots=True):
    con = mission1.ouvrir_bd(":memory:")
    rythme = telechargeur.Rythme(0.0, mission1.Robots(ROBOTS, UA) if robots else None, con, "wouri")

    async def scenario():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(site)) as client:
            return await telechargeur.telecharger(client, asyncio.Semaphore(2), rythme, url, None, tmp_path)
    return asyncio.run(scenario()), con


def test_le_telechargeur_refuse_une_adresse_interdite_sans_la_demander(tmp_path):
    demandes = []
    resultat, con = telecharger(lambda r: demandes.append(r) or httpx2.Response(200),
                                "http://wouri.test/images/originaux/p1.jpg", tmp_path)
    assert resultat["statut"] == "refusee" and demandes == [] and journal(con) == []


def test_le_telechargeur_journalise_et_respecte_retry_after(tmp_path):
    reponses = iter([httpx2.Response(429, headers={"Retry-After": "0"}),
                     httpx2.Response(200, content=JPEG, headers={"Content-Type": "image/jpeg", "ETag": '"v1"'})])
    resultat, con = telecharger(lambda r: next(reponses), "http://wouri.test/images/a/p1-800.jpg", tmp_path)
    assert resultat["statut"] == "telechargee" and resultat["octets"] == len(JPEG)
    assert journal(con) == [("wouri", "http://wouri.test/images/a/p1-800.jpg", 429),
                            ("wouri", "http://wouri.test/images/a/p1-800.jpg", 200)]


def test_l_api_commons_passe_par_le_journal_du_module_commun():
    sys.path.insert(0, str(RACINE / "m4_telechargement"))
    import commons
    con = mission1.ouvrir_bd(":memory:")

    async def scenario():
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(lambda r: httpx2.Response(200, json={}))) as client:
            return await commons.requete_api(client, mission1.creer_limiteur("commons"), {"action": "query"}, con)
    assert asyncio.run(scenario()) == {}
    assert [(s, st) for s, _, st in journal(con)] == [("commons", 200)]
