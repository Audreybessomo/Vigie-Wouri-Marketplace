"""Volet ASI : alerte en cas d'échec de la collecte.

    python -m volet_asi.alerte --echecs        l'exécution la plus récente a-t-elle des étapes en échec ?
    python -m volet_asi.alerte --fraicheur 26  aucune requête vers Wouri depuis 26 h ? (cron/timer à l'arrêt)
    python -m volet_asi.alerte "sujet" "message"

Toute alerte est écrite dans logs/alertes.log. Elle est en plus envoyée si le .env le permet :
  ALERTE_WEBHOOK=https://...   (Slack, Discord, ntfy : POST JSON {"text": ...})
  SMTP_HOTE, SMTP_PORT, SMTP_UTILISATEUR, SMTP_MOT_DE_PASSE, ALERTE_DE, ALERTE_A   (courriel)
  ALERTE_NOTIFICATION=1        (macOS : notification à l'écran, sans aucun service en ligne)
"""
import json
import os
import smtplib
import sqlite3
import subprocess
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
BASE = RACINE / "donnees" / "vigie.db"
JOURNAL_ALERTES = RACINE / "logs" / "alertes.log"


def alerter(sujet, message="", journal=JOURNAL_ALERTES):
    """Écrit l'alerte puis tente de l'envoyer. Renvoie la liste des erreurs d'envoi (jamais d'exception)."""
    journal = Path(journal)
    journal.parent.mkdir(parents=True, exist_ok=True)
    with open(journal, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')} {sujet}\n{message}\n---\n")
    erreurs = []
    if url := os.environ.get("ALERTE_WEBHOOK"):
        try:
            requete = urllib.request.Request(url, json.dumps({"text": f"{sujet}\n{message[-1500:]}"}).encode(),
                                             {"Content-Type": "application/json"})
            urllib.request.urlopen(requete, timeout=10)
        except Exception as e:
            erreurs.append(f"webhook : {e}")
    if (hote := os.environ.get("SMTP_HOTE")) and os.environ.get("ALERTE_A"):
        try:
            m = EmailMessage()
            m["Subject"], m["To"] = sujet, os.environ["ALERTE_A"]
            m["From"] = os.environ.get("ALERTE_DE", "vigie@localhost")
            m.set_content(message)
            with smtplib.SMTP(hote, int(os.environ.get("SMTP_PORT", 587)), timeout=15) as s:
                s.starttls()
                if os.environ.get("SMTP_UTILISATEUR"):
                    s.login(os.environ["SMTP_UTILISATEUR"], os.environ["SMTP_MOT_DE_PASSE"])
                s.send_message(m)
        except Exception as e:
            erreurs.append(f"courriel : {e}")
    if os.environ.get("ALERTE_NOTIFICATION") == "1" and sys.platform == "darwin":
        try:
            # Sujet et message passés en arguments (argv) : jamais insérés dans le code AppleScript.
            subprocess.run(["osascript", "-e", "on run argv",
                            "-e", 'display notification (item 2 of argv) with title (item 1 of argv) sound name "Basso"',
                            "-e", "end run", sujet, message[-200:] or sujet],
                           check=True, capture_output=True, timeout=10)
        except Exception as e:
            erreurs.append(f"notification : {e}")
    return erreurs


def etapes_en_echec(base):
    """Étapes en échec de l'exécution la plus récente (« absente » n'est pas un échec : étape non écrite)."""
    con = sqlite3.connect(base)
    derniere = con.execute("SELECT MAX(execution) FROM executions").fetchone()[0]
    lignes = con.execute("SELECT etape, message FROM executions WHERE execution = ? AND statut = 'echec'",
                         (derniere,)).fetchall()
    con.close()
    return lignes


def collecte_trop_ancienne(base, heures):
    """Vrai si Wouri n'a reçu aucune requête depuis `heures` h : le planificateur ne lance plus rien."""
    con = sqlite3.connect(base)
    d = con.execute("SELECT MAX(date) FROM requetes WHERE source = 'wouri'").fetchone()[0]
    con.close()
    return d is None or datetime.fromisoformat(d) < datetime.now(timezone.utc) - timedelta(hours=heures)


def envoyer(sujet, message=""):
    """alerter(), puis affiche les envois ratés : sous cron, ils arrivent dans le courrier local (/var/mail)."""
    for erreur in alerter(sujet, message):
        print(f"alerte non envoyée par {erreur}", file=sys.stderr)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--echecs"]:
        echecs = etapes_en_echec(BASE)
        if echecs:
            sujet = "Vigie : échec de la collecte" if any(e == "collecte" for e, _ in echecs) \
                else "Vigie : étapes en échec"
            envoyer(sujet, "\n".join(f"- {e} : {m}" for e, m in echecs))
            sys.exit(1)
    elif args[:1] == ["--fraicheur"]:
        if collecte_trop_ancienne(BASE, float(args[1])):
            envoyer("Vigie : aucune collecte récente", f"Aucune requête vers Wouri depuis {args[1]} h")
            sys.exit(1)
    elif args:
        envoyer(args[0], args[1] if len(args) > 1 else "")
