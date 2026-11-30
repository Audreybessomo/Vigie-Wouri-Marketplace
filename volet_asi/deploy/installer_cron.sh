#!/usr/bin/env bash
# Tâches cron de la Vigie pour CE dépôt, sur macOS comme sous Linux (remplace l'édition à la main de crontab.txt).
#
#   bash volet_asi/deploy/installer_cron.sh                        affiche les lignes, n'installe rien
#   bash volet_asi/deploy/installer_cron.sh --installer            installe : sauvegarde 02:30, Vigie 03:00, contrôle 08:00
#   bash volet_asi/deploy/installer_cron.sh --installer --heure 14:35   Vigie à 14:35 (démonstration)
#   bash volet_asi/deploy/installer_cron.sh --retirer              retire les lignes de la Vigie
#   crontab -l                                                     vérifier ce qui est installé
#
# Le chemin du dépôt est écrit entre guillemets : il peut contenir des espaces. Les autres lignes de la crontab
# ne sont pas touchées (les nôtres portent la marque « # vigie-wouri »).
# macOS : cron doit avoir l'« Accès complet au disque » (Réglages Système > Confidentialité et sécurité),
# sinon il ne peut pas ouvrir un dépôt rangé dans Documents. Le Mac doit être allumé et le site lancé.
set -euo pipefail
DEPOT="$(cd "$(dirname "$0")/../.." && pwd)"
MARQUE="# vigie-wouri"
ACTION=afficher
HEURE=03:00
while [ $# -gt 0 ]; do
  case "$1" in
    --installer) ACTION=installer ;;
    --retirer) ACTION=retirer ;;
    --heure) HEURE="$2"; shift ;;
    *) echo "option inconnue : $1" >&2; exit 2 ;;
  esac
  shift
done
case "$HEURE" in
  [0-2][0-9]:[0-5][0-9]) ;;
  *) echo "--heure attend HH:MM, par exemple 14:35" >&2; exit 2 ;;
esac
H=$((10#${HEURE%%:*})); M=$((10#${HEURE##*:}))

lignes() {
  cat <<EOF
30 2 * * * cd "$DEPOT" && mkdir -p logs && .venv/bin/python -m volet_asi.sauvegarde >> logs/sauvegarde.log 2>&1 $MARQUE
$M $H * * * /bin/bash "$DEPOT/volet_asi/deploy/run_vigie.sh" $MARQUE
0 8 * * * cd "$DEPOT" && set -a && . ./.env && set +a && .venv/bin/python -m volet_asi.alerte --fraicheur 26 $MARQUE
EOF
}
autres_lignes() { crontab -l 2>/dev/null | grep -v -F "$MARQUE" || true; }

case "$ACTION" in
  afficher) lignes ;;
  installer) { autres_lignes; lignes; } | crontab - ; echo "Installé. Vérifier avec : crontab -l" ;;
  retirer) autres_lignes | crontab - ; echo "Lignes de la Vigie retirées." ;;
esac
