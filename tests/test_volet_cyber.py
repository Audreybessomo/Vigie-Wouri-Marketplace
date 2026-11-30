"""Volet cybersécurité : journal du 14 novembre, détection du robot, photos avec GPS, sans le site.

tests/fixtures/journal_extrait.log est un extrait du vrai journal : une minute du robot, le visiteur
humain le plus rapide de la journée, bingbot et deux visiteurs ordinaires.
"""
import sqlite3
from pathlib import Path

import httpx2

from volet_cyber.detection import detecter, evaluer, raisons
from volet_cyber.journal import lire_journal, lire_robots, profils, type_de
from volet_cyber.photos_gps import photos_gps
from volet_cyber.robot_14_novembre import analyser, identifier_robot
from volet_cyber.telecharger_journaux import ClientPoli

FIXTURES = Path(__file__).parent / "fixtures"
JOURNAL, ROBOTS = FIXTURES / "journal_extrait.log", FIXTURES / "robots.txt"
ROBOT, HUMAIN_RAPIDE, BINGBOT = "154.72.108.20", "41.202.178.122", "157.55.39.12"


def tous_les_profils():
    return profils(lire_journal(JOURNAL)[0], lire_robots(ROBOTS))


def test_types_de_requetes():
    assert type_de("/images/a/p1-800.jpg") == "image"
    assert type_de("/static/annonce.js") == "ressource"
    assert type_de("/api/annonces/A0003/photos") == "api"
    assert type_de("/annonces/?page=2") == "page"


def test_identification_et_mesures_du_robot():
    a = analyser(JOURNAL, ROBOTS)
    assert a["ip"] == ROBOT
    assert "TECNO" in a["user_agent"]           # il se fait passer pour un téléphone
    assert a["debit_max_minute"] > 100
    assert a["part_images"] > 0.8
    assert a["adresses_interdites"] > 0 and a["requetes_interdites"] >= a["adresses_interdites"]
    assert not a["charge_css_js"] and a["part_sans_referer"] == 1


def test_la_detection_signale_le_robot_et_aucun_humain():
    tous = tous_les_profils()
    signalees = detecter(tous)
    assert set(signalees) == {ROBOT}
    assert HUMAIN_RAPIDE not in signalees and BINGBOT not in signalees
    assert evaluer(tous, ROBOT) == {"seuil": 60, "robot_detecte": True, "faux_positifs": 0,
                                    "autres_adresses": len(tous) - 1}


def test_le_debit_seul_ne_suffit_pas():
    humain = tous_les_profils()[HUMAIN_RAPIDE]
    assert humain["max_minute"] > 60   # le visiteur humain va vite…
    assert raisons(humain) == []       # …mais se comporte comme un navigateur : pas signalé


def test_photos_avec_gps():
    con = sqlite3.connect(":memory:")
    con.executescript("""
        CREATE TABLE images (url TEXT, annonce TEXT, source TEXT, appareil TEXT, latitude REAL, longitude REAL);
        CREATE TABLE annonces (id TEXT, partenaire TEXT, date_collecte TEXT);
        INSERT INTO images VALUES ('u1', 'A0017', 'wouri', 'itel S24', 4.054864, 9.76835),
                                  ('u2', 'A0018', 'wouri', 'Infinix HOT 40', NULL, NULL),
                                  ('u3', NULL, 'commons', NULL, 4.05, 9.7);
        INSERT INTO annonces VALUES ('A0017', 'le-coin-du-lecteur', '2026-11-29'),
                                    ('A0017', 'le-coin-du-lecteur', '2026-11-30');""")
    assert photos_gps(con) == [{"annonce": "A0017", "partenaire": "le-coin-du-lecteur", "latitude": 4.054864,
                                "longitude": 9.76835, "appareil": "itel S24", "url": "u1"}]
    con.execute("DROP TABLE annonces")  # sans la mission 2, la liste reste disponible
    assert photos_gps(con)[0]["partenaire"] is None


def test_telechargement_poli_des_journaux(tmp_path):
    vus, attentes = [], []

    def site(requete):
        vus.append((requete.method, requete.url.path, requete.headers["User-Agent"]))
        if requete.url.path == "/robots.txt":
            return httpx2.Response(200, text=ROBOTS.read_text())
        if requete.url.path == "/espace/connexion" and requete.method == "GET":
            return httpx2.Response(200, text='<input type="hidden" name="csrf" value="abc">')
        if requete.url.path == "/espace/connexion":
            return httpx2.Response(302, headers={"Location": "/espace/"})
        if requete.url.path == "/espace/journaux/":
            return httpx2.Response(200, text='<a href="/espace/journaux/acces-2026-11-14.log">14/11</a>')
        return httpx2.Response(200, text="ligne de journal\n")

    from m1_collecte import mission1
    from volet_cyber.telecharger_journaux import telecharger
    cfg = mission1.lire_config({"WOURI_URL": "http://wouri.test", "WOURI_GROUPE": "G99",
                                "WOURI_MOT_DE_PASSE": "secret", "VIGIE_COURRIEL": "test@example.org"})
    con = mission1.ouvrir_bd(":memory:")
    poli = ClientPoli(cfg, con, client=httpx2.Client(transport=httpx2.MockTransport(site)), dormir=attentes.append)
    fichiers = telecharger(poli, tmp_path)
    assert [f.name for f in fichiers] == ["acces-2026-11-14.log"]
    assert vus[0][1] == "/robots.txt"                                   # robots.txt lu en premier
    assert {ua for _, _, ua in vus} == {"VigieWouri/1.0 (+G99; test@example.org)"}
    assert len(attentes) >= 4                                           # Crawl-delay entre les requêtes
    assert con.execute("SELECT COUNT(*) FROM requetes").fetchone()[0] == len(vus)
