#!/usr/bin/env bash
# Exécution planifiée de la Vigie : un seul run à la fois, rotation des journaux, purge, alerte si échec.
# Lancé par cron (macOS ou Linux) ou par vigie.timer (systemd). Le site Wouri doit déjà tourner (python serveur.py).
set -uo pipefail
cd "$(dirname "$0")/../.."                      # racine du dépôt
mkdir -p logs sauvegardes
# cron démarre avec un PATH minimal : sans ces dossiers, tesseract (installé par Homebrew sur macOS) est introuvable
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
# cron ne définit pas non plus TMPDIR : pytesseract écrit alors son image dans /tmp, et tesseract n'arrive pas à
# l'ouvrir (échec de la lecture des captures constaté sous cron le 30/11/2026). On reprend le dossier temporaire
# de l'utilisateur, comme dans une session normale (macOS seulement ; ailleurs getconf échoue et rien ne change).
if [ -z "${TMPDIR:-}" ] && T="$(getconf DARWIN_USER_TEMP_DIR 2>/dev/null)"; then export TMPDIR="$T"; fi
PY="${VIGIE_PYTHON:-.venv/bin/python}"          # interpréteur du venv (Scrapy, Playwright, Pillow…)
[ -x "$PY" ] || PY=python3
horodatage() { date '+%Y-%m-%dT%H:%M:%S%z'; }   # « date -Is » n'existe pas sur macOS
taille() { if [ -f "$1" ]; then wc -c < "$1" | tr -d ' '; else echo 0; fi; }

# Un seul run à la fois. flock (Linux) n'existe pas sur macOS : on prend alors un verrou avec mkdir, qui est
# atomique partout. Un verrou laissé par un run tué (son processus n'existe plus) est repris.
if command -v flock >/dev/null 2>&1; then
  exec 9>/tmp/vigie.lock
  flock -n 9 || { echo "$(horodatage) un run est déjà en cours" >> logs/vigie_planifie.log; exit 0; }
else
  VERROU=/tmp/vigie.lock.d
  if ! mkdir "$VERROU" 2>/dev/null; then
    if kill -0 "$(cat "$VERROU/pid" 2>/dev/null)" 2>/dev/null; then
      echo "$(horodatage) un run est déjà en cours" >> logs/vigie_planifie.log
      exit 0
    fi
    rm -rf "$VERROU"                                # verrou abandonné par un run tué
    mkdir "$VERROU" 2>/dev/null || exit 0
  fi
  echo $$ > "$VERROU/pid"
  trap 'rm -rf "$VERROU"' EXIT
fi
set -a; [ -f .env ] && . ./.env; set +a         # ALERTE_WEBHOOK, SMTP_*, ALERTE_NOTIFICATION… viennent du .env (hors Git)

# Rotation des journaux (remplace logrotate, absent de macOS) : sous le verrou, personne n'écrit dedans.
"$PY" -m volet_asi.rotation >> logs/rotation.log 2>&1

echo "=== $(horodatage) début ===" >> logs/vigie_planifie.log
"$PY" vigie.py >> logs/vigie_planifie.log 2>&1
rc=$?
echo "=== $(horodatage) fin (code $rc) ===" >> logs/vigie_planifie.log

"$PY" -m volet_asi.purge --appliquer >> logs/purge.log 2>&1      # a ses propres garde-fous
if [ "$rc" -ne 0 ]; then
  avant=$(taille logs/alertes.log)
  "$PY" -m volet_asi.alerte --echecs                             # liste les étapes en échec
  # Si --echecs n'a rien signalé, vigie.py s'est arrêté avant d'écrire la table executions (ex. .env invalide).
  # On compare la taille du journal des alertes : un ancien contenu ne doit pas faire taire la nouvelle alerte.
  if [ "$(taille logs/alertes.log)" -le "$avant" ]; then
    "$PY" -m volet_asi.alerte "Vigie : arrêt anormal (code $rc)" "$(tail -n 30 logs/vigie_planifie.log)"
  fi
fi
exit "$rc"
