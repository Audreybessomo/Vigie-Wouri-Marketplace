#!/usr/bin/env bash
# Exécution planifiée de la Vigie : un seul run à la fois, journal, purge, alerte si échec.
# Lancé par cron ou par vigie.timer. Le site Wouri doit déjà tourner (python serveur.py).
set -uo pipefail
cd "$(dirname "$0")/../.."                      # racine du dépôt
mkdir -p logs sauvegardes
PY="${VIGIE_PYTHON:-.venv/bin/python}"          # interpréteur du venv (Scrapy, Playwright, Pillow…)
[ -x "$PY" ] || PY=python3

exec 9>/tmp/vigie.lock
flock -n 9 || { echo "$(date -Is) un run est déjà en cours" >> logs/vigie_planifie.log; exit 0; }
set -a; [ -f .env ] && . ./.env; set +a         # ALERTE_WEBHOOK, SMTP_*, … viennent du .env (hors Git)

echo "=== $(date -Is) début ===" >> logs/vigie_planifie.log
"$PY" vigie.py >> logs/vigie_planifie.log 2>&1
rc=$?
echo "=== $(date -Is) fin (code $rc) ===" >> logs/vigie_planifie.log

"$PY" -m volet_asi.purge --appliquer >> logs/purge.log 2>&1      # a ses propres garde-fous
if [ "$rc" -ne 0 ]; then
  "$PY" -m volet_asi.alerte --echecs                             # liste les étapes en échec
  # vigie.py peut sortir en erreur avant d'écrire la table executions (ex. .env invalide) :
  [ -s logs/alertes.log ] || "$PY" -m volet_asi.alerte "Vigie : arrêt anormal (code $rc)" "$(tail -n 30 logs/vigie_planifie.log)"
fi
exit "$rc"
