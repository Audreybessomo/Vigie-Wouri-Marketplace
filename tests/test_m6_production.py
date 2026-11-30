"""Mission 6 : une seule commande, des étapes indépendantes, pas de doublons, et le rapport ; sans le site."""
import sqlite3
import sys
from pathlib import Path

import pytest

import vigie
from m6_production.rapport import doublons, produire

CAPTURE = Path(__file__).parent / "fixtures" / "captures" / "A0013.png"
JOUR = "2026-11-30"


@pytest.fixture
def base(tmp_path, monkeypatch):
    chemin = tmp_path / "vigie.db"
    monkeypatch.setenv("VIGIE_BASE", str(chemin))
    return chemin


def test_une_etape_en_echec_n_interrompt_pas_les_suivantes(base, tmp_path):
    etapes = [
        vigie.Etape("premiere", "", [sys.executable, "-c", "print('bonjour')"]),
        vigie.Etape("plante", "", [sys.executable, "-c", "import sys; sys.stderr.write('panne simulée\\n'); sys.exit(3)"]),
        vigie.Etape("pas_ecrite", "", [sys.executable, "inexistant.py"], "inexistant.py"),
        vigie.Etape("derniere", "", [sys.executable, "-c", "pass"]),
    ]
    fichier, resultats = vigie.executer(etapes, racine=tmp_path, dossier_rapports=tmp_path / "rapports")
    assert [(nom, statut) for nom, statut, *_ in resultats] == [
        ("premiere", "reussie"), ("plante", "echec"), ("pas_ecrite", "absente"), ("derniere", "reussie")]
    assert resultats[1][3] == "panne simulée" and resultats[1][4] == 3
    assert fichier.exists() and "panne simulée" in fichier.read_text(encoding="utf-8")
    con = sqlite3.connect(base)
    assert con.execute("SELECT COUNT(*) FROM executions").fetchone()[0] == 4


def base_remplie(chemin):
    con = sqlite3.connect(chemin)
    con.executescript(f"""
        CREATE TABLE annonces (id TEXT, partenaire TEXT, prix INTEGER, date_collecte TEXT);
        CREATE TABLE partenaires (id TEXT);
        CREATE TABLE photos (annonce TEXT, url TEXT, largeur INTEGER);
        CREATE TABLE images (url TEXT, annonce TEXT, source TEXT, statut TEXT, appareil TEXT, latitude REAL, longitude REAL);
        CREATE TABLE captures (annonce TEXT, chemin TEXT, sha256 TEXT, date TEXT, url TEXT, navigateur TEXT);
        CREATE TABLE verifications (annonce TEXT, prix_saisi INTEGER, prix_lu INTEGER, ecart INTEGER, statut TEXT, source TEXT, date TEXT);
        CREATE TABLE signalements (annonce TEXT, type TEXT, detail TEXT, capture TEXT, date TEXT);
        CREATE TABLE controles (chemin TEXT, jeton TEXT, jour TEXT, source TEXT);
        CREATE TABLE commons (fichier TEXT, ville TEXT, licence TEXT, credit TEXT, page TEXT);
        INSERT INTO annonces VALUES ('A0013', 'les-feuilles-du-wouri', 14500, '{JOUR}'), ('A0017', 'le-coin-du-lecteur', 9000, '{JOUR}');
        INSERT INTO partenaires VALUES ('P01');
        INSERT INTO photos VALUES ('A0013', 'u1', 800), ('A0017', 'u2', 800);
        INSERT INTO images VALUES ('u1', 'A0013', 'wouri', 'telechargee', NULL, NULL, NULL),
                                  ('u2', 'A0017', 'wouri', 'inchangee', 'itel S24', 4.054864, 9.76835);
        INSERT INTO captures VALUES ('A0013', '{CAPTURE}', 'x', '{JOUR}T10:00:00', 'http://w/annonce/a0013', 'chromium');
        INSERT INTO verifications VALUES ('A0013', 14500, 11500, -3000, 'ecart', 'bandeau', '{JOUR}');
        INSERT INTO signalements VALUES ('A0013', 'prix', 'prix affiché 11500 FCFA (bandeau), prix saisi 14500 FCFA, écart -3000', '{CAPTURE}', '{JOUR}');
        INSERT INTO controles VALUES ('/annonce/a0013', '991C8C8D', '{JOUR}', 'capture');
        INSERT INTO commons VALUES ('File:Douala.jpg', 'Douala', 'CC BY-SA 4.0',
            '« Douala », Ndi Samba, CC BY-SA 4.0, via Wikimedia Commons', 'https://commons.wikimedia.org/wiki/File:Douala.jpg');""")
    return con


def test_rapport_complet(tmp_path):
    con = base_remplie(tmp_path / "vigie.db")
    texte = produire(con, JOUR, "2026-11-30T06:30:00", [("captures", "reussie", 12.0, None)], tmp_path).read_text(encoding="utf-8")
    assert "| Annonces collectées | 2 |" in texte and "| Captures du jour | 1 |" in texte
    assert "| A0013 | prix affiché différent |" in texte and "![A0013](miniatures/A0013.png)" in texte
    assert (tmp_path / "miniatures" / "A0013.png").exists()           # miniature de la capture
    assert "| A0017 | le-coin-du-lecteur | 4.05486 | 9.76835 | itel S24 |" in texte   # photo avec GPS
    assert "Ndi Samba, CC BY-SA 4.0" in texte                          # mention de crédit Commons
    assert "Aucune erreur." in texte


def test_rapport_meme_si_les_autres_missions_n_ont_pas_tourne(tmp_path):
    texte = produire(sqlite3.connect(":memory:"), JOUR, dossier=tmp_path).read_text(encoding="utf-8")
    assert texte.count("Non disponible") >= 3


def test_les_doublons_sont_signales(tmp_path):
    con = base_remplie(tmp_path / "vigie.db")
    assert doublons(con) == []
    con.execute(f"INSERT INTO captures VALUES ('A0013', '{CAPTURE}', 'x', '{JOUR}T11:00:00', 'u', 'chromium')")
    assert doublons(con) == [("captures", 1)]


def test_vider_repart_d_une_base_vide(base):
    base.write_bytes(b"ancienne base")
    vigie.vider()
    assert not base.exists()
