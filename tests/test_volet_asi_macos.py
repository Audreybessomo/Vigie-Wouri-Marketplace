"""Volet ASI sur macOS : rotation des journaux (remplace logrotate), notification d'alerte, planification."""
import gzip
import subprocess
from datetime import date
from pathlib import Path

from volet_asi import alerte
from volet_asi.rotation import tourner

DEPLOY = Path(__file__).resolve().parent.parent / "volet_asi" / "deploy"


def test_rotation_une_archive_par_semaine(tmp_path):
    journal = tmp_path / "vigie.log"
    journal.write_text("ligne 1\n")
    archive = tourner(journal, jour=date(2026, 11, 30))
    assert archive.name == "vigie.log.2026-W49.gz"
    assert gzip.open(archive).read() == b"ligne 1\n"     # contenu intact dans l'archive
    assert journal.exists() and journal.stat().st_size == 0  # journal vidé, mais toujours là
    journal.write_text("ligne 2\n")
    assert tourner(journal, jour=date(2026, 12, 3)) is None  # même semaine : rien
    assert tourner(journal, jour=date(2026, 12, 7)).name == "vigie.log.2026-W50.gz"


def test_rotation_garde_les_8_dernieres_semaines(tmp_path):
    journal = tmp_path / "vigie.log"
    for semaine in range(12):
        journal.write_text(f"semaine {semaine}\n")
        tourner(journal, jour=date.fromisocalendar(2026, 30 + semaine, 1))
    archives = sorted(p.name for p in tmp_path.glob("vigie.log.*.gz"))
    assert len(archives) == 8
    assert archives[0] == "vigie.log.2026-W34.gz" and archives[-1] == "vigie.log.2026-W41.gz"


def test_rotation_ignore_un_journal_vide_ou_absent(tmp_path):
    (tmp_path / "vide.log").touch()
    assert tourner(tmp_path / "vide.log") is None
    assert tourner(tmp_path / "absent.log") is None
    assert list(tmp_path.glob("*.gz")) == []


def test_notification_macos_seulement_si_demandee(tmp_path, monkeypatch):
    appels = []
    monkeypatch.setattr(alerte.subprocess, "run", lambda commande, **kw: appels.append(commande))
    monkeypatch.setattr(alerte.sys, "platform", "darwin")
    monkeypatch.delenv("ALERTE_NOTIFICATION", raising=False)
    alerte.alerter("Vigie : test", "détail", journal=tmp_path / "alertes.log")
    assert appels == []                                   # par défaut : aucune notification
    monkeypatch.setenv("ALERTE_NOTIFICATION", "1")
    assert alerte.alerter("Vigie : échec", 'collecte "boum"', journal=tmp_path / "alertes.log") == []
    commande = appels[0]
    assert commande[0] == "osascript"
    assert commande[-2:] == ["Vigie : échec", 'collecte "boum"']  # passés en arguments, jamais dans le script


def test_notification_en_echec_ne_bloque_pas_l_alerte(tmp_path, monkeypatch):
    def echec(*a, **kw):
        raise FileNotFoundError("osascript")
    monkeypatch.setattr(alerte.subprocess, "run", echec)
    monkeypatch.setattr(alerte.sys, "platform", "darwin")
    monkeypatch.setenv("ALERTE_NOTIFICATION", "1")
    erreurs = alerte.alerter("Vigie : test", journal=tmp_path / "alertes.log")
    assert erreurs and erreurs[0].startswith("notification")
    assert "Vigie : test" in (tmp_path / "alertes.log").read_text(encoding="utf-8")


def test_lignes_cron_avec_chemin_entre_guillemets():
    sortie = subprocess.run(["bash", str(DEPLOY / "installer_cron.sh"), "--heure", "14:35"],
                            capture_output=True, text=True, check=True).stdout
    lignes = sortie.splitlines()
    assert len(lignes) == 3 and all(l.endswith("# vigie-wouri") for l in lignes)
    assert lignes[1].startswith('35 14 * * * /bin/bash "/') and 'run_vigie.sh"' in lignes[1]


def test_scripts_shell_sans_erreur_de_syntaxe():
    for script in ("run_vigie.sh", "installer_cron.sh"):
        subprocess.run(["bash", "-n", str(DEPLOY / script)], check=True)
