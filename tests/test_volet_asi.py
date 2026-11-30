"""Volet ASI : purge, sauvegarde, alerte, mesures. Sans le site : base et fichiers créés dans tmp_path."""
import gzip
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from volet_asi import alerte, economie_304, mesures
from volet_asi.mesures import en_utc
from volet_asi.purge import purger
from volet_asi.sauvegarde import sauvegarder

BASE_REELLE = Path(__file__).resolve().parent.parent / "donnees" / "vigie.db"
DDL = """
CREATE TABLE annonces (id TEXT, date_collecte TEXT, UNIQUE (id, date_collecte));
CREATE TABLE photos (annonce TEXT, url TEXT, largeur INTEGER, UNIQUE (annonce, url));
CREATE TABLE images (url TEXT PRIMARY KEY, annonce TEXT, source TEXT, chemin TEXT);
CREATE TABLE captures (annonce TEXT, chemin TEXT UNIQUE, sha256 TEXT, date TEXT, url TEXT, navigateur TEXT);
CREATE TABLE requetes (id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, url TEXT, statut INTEGER, octets INTEGER,
                       duree_ms INTEGER, date TEXT);
CREATE TABLE executions (execution TEXT, etape TEXT, debut TEXT, duree_s REAL, statut TEXT, code INTEGER,
                         message TEXT, UNIQUE (execution, etape));
"""


def depot(tmp_path):
    (tmp_path / "donnees" / "captures").mkdir(parents=True)
    (tmp_path / "donnees" / "images" / "annonces").mkdir(parents=True)
    (tmp_path / "donnees" / "images" / "commons").mkdir(parents=True)
    base = tmp_path / "donnees" / "vigie.db"
    con = sqlite3.connect(base)
    con.executescript(DDL)
    return con, base


def fichier(tmp_path, relatif, taille=10):
    p = tmp_path / relatif
    p.write_bytes(b"x" * taille)
    return relatif


def test_purge_des_captures_de_plus_de_30_jours(tmp_path):
    con, base = depot(tmp_path)
    maintenant = datetime(2026, 12, 15, 3, 0)
    vieille = fichier(tmp_path, "donnees/captures/A1_2026-11-10.png")
    recente = fichier(tmp_path, "donnees/captures/A2_2026-11-20.png")
    con.execute("INSERT INTO captures VALUES ('A1', ?, '', ?, '', '')", (vieille, "2026-11-10T07:00:00"))
    con.execute("INSERT INTO captures VALUES ('A2', ?, '', ?, '', '')", (recente, "2026-11-20T07:00:00"))
    con.commit()
    purger(base, tmp_path, maintenant=maintenant, simulation=True)
    assert (tmp_path / vieille).exists()                      # la simulation ne supprime rien
    bilan = purger(base, tmp_path, maintenant=maintenant, simulation=False)
    assert not (tmp_path / vieille).exists() and (tmp_path / recente).exists()
    assert bilan["captures"] == 1 and con.execute("SELECT COUNT(*) FROM captures").fetchone()[0] == 1


def test_purge_des_annonces_retirees(tmp_path):
    con, base = depot(tmp_path)
    con.executemany("INSERT INTO annonces VALUES (?, ?)",
                    [("A1", "2026-12-14")] + [(f"A{i}", d) for i in range(2, 7) for d in ("2026-12-14", "2026-12-15")])
    retiree = fichier(tmp_path, "donnees/images/annonces/p1-1200.jpg")
    active = fichier(tmp_path, "donnees/images/annonces/p2-1200.jpg")
    commons = fichier(tmp_path, "donnees/images/commons/douala.jpg")
    con.executemany("INSERT INTO images VALUES (?, ?, ?, ?)", [("u1", "A1", "wouri", retiree),
                    ("u2", "A2", "wouri", active), ("u3", None, "commons", commons)])
    con.executemany("INSERT INTO photos VALUES (?, ?, 1200)", [("A1", "u1"), ("A2", "u2")])
    con.commit()
    bilan = purger(base, tmp_path, simulation=False)
    assert bilan["images"] == 1 and bilan["photos_lignes"] == 1
    assert not (tmp_path / retiree).exists()
    assert (tmp_path / active).exists() and (tmp_path / commons).exists()      # actives et Commons intactes
    # la ligne photos de l'annonce retirée a disparu : le téléchargeur ne la retéléchargera pas
    assert con.execute("SELECT annonce FROM photos").fetchall() == [("A2",)]


def test_purge_refuse_une_collecte_incomplete(tmp_path):
    con, base = depot(tmp_path)
    con.executemany("INSERT INTO annonces VALUES (?, '2026-12-14')", [(f"A{i}",) for i in range(5)])
    con.execute("INSERT INTO annonces VALUES ('A0', '2026-12-15')")       # 1 annonce revue sur 5
    f = fichier(tmp_path, "donnees/images/annonces/p.jpg")
    con.execute("INSERT INTO images VALUES ('u', 'A3', 'wouri', ?)", (f,))
    con.commit()
    bilan = purger(base, tmp_path, simulation=False)
    assert (tmp_path / f).exists() and bilan["avertissement"]


def test_purge_ne_sort_jamais_des_dossiers_de_donnees(tmp_path):
    con, base = depot(tmp_path)
    (tmp_path / "ailleurs").mkdir()
    hors = fichier(tmp_path, "ailleurs/precieux.txt")
    con.execute("INSERT INTO captures VALUES ('A1', ?, '', '2020-01-01T00:00:00', '', '')", (hors,))
    con.commit()
    purger(base, tmp_path, simulation=False)
    assert (tmp_path / hors).exists()


def test_economie_304_apres_une_seconde_execution(tmp_path):
    con, base = depot(tmp_path)
    run1, run2 = "2026-12-01T03:00:00", "2026-12-02T03:00:00"
    con.executemany("INSERT INTO executions VALUES (?, 'collecte', ?, 1, 'reussie', 0, NULL)", [(run1, run1), (run2, run2)])
    t1, t2 = en_utc(run1), en_utc(run2)
    con.executemany("INSERT INTO requetes (source, url, statut, octets, duree_ms, date) VALUES ('wouri', ?, ?, ?, 5, ?)", [
        ("http://x/images/a/1.jpg", 200, 5000, t1), ("http://x/images/a/2.jpg", 200, 3000, t1),
        ("http://x/images/a/1.jpg", 304, 0, t2), ("http://x/images/a/2.jpg", 200, 3100, t2)])
    con.commit()
    m = economie_304.mesurer(base)
    assert m["réponses 304"] == 1 and m["octets économisés"] == 5000 and m["requêtes du run 2"] == 2
    assert m["dont images"] == 1


def test_sauvegarde_integre_et_rotation(tmp_path):
    con, base = depot(tmp_path)
    con.execute("INSERT INTO annonces VALUES ('A1', '2026-12-01')")
    con.commit()
    for jour in range(1, 6):
        derniere = sauvegarder(base, tmp_path / "sauv", garder=3, jour=f"2026-12-0{jour}")
    assert len(list((tmp_path / "sauv").glob("*.db.gz"))) == 3                 # rotation
    restauree = tmp_path / "restauree.db"
    restauree.write_bytes(gzip.open(derniere).read())
    assert sqlite3.connect(restauree).execute("SELECT COUNT(*) FROM annonces").fetchone()[0] == 1


def test_alerte_etapes_en_echec_et_absentes(tmp_path):
    con, base = depot(tmp_path)
    con.executemany("INSERT INTO executions VALUES ('2026-12-02T03:00:00', ?, '', 1, ?, 1, ?)", [
        ("collecte", "echec", "boum"), ("journaux", "absente", "pas écrite"), ("lecture", "reussie", None)])
    con.commit()
    assert alerte.etapes_en_echec(base) == [("collecte", "boum")]      # « absente » n'est pas un échec


def test_alerte_fraicheur_avec_dates_utc(tmp_path):
    con, base = depot(tmp_path)
    ancienne = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat(timespec="seconds")
    con.execute("INSERT INTO requetes (source, url, statut, octets, duree_ms, date) VALUES ('wouri', 'u', 200, 1, 1, ?)",
                (ancienne,))
    con.commit()
    assert alerte.collecte_trop_ancienne(base, 26) is True
    assert alerte.collecte_trop_ancienne(base, 48) is False


def test_alerte_est_journalisee_meme_sans_reseau(tmp_path):
    assert alerte.alerter("Vigie : test", "détail", journal=tmp_path / "logs" / "alertes.log") == []
    assert "Vigie : test" in (tmp_path / "logs" / "alertes.log").read_text(encoding="utf-8")


def test_mesures_sur_la_base_livree(tmp_path):
    copie = tmp_path / "vigie.db"
    shutil.copy(BASE_REELLE, copie)
    con = sqlite3.connect(copie)
    tableau, runs = mesures.durees(con)
    assert len(runs) >= 1 and "collecte" in tableau and "**Total**" in tableau
    # (les volumes par exécution dépendent du fuseau horaire de la machine : pas testés sur la base livrée)
