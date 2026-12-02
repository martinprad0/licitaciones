#!/usr/bin/env bash
# Despliega en un servidor por SSH: código, copia consistente de la base y servicios de usuario.
# Uso: deploy/deploy.sh <host-ssh>
set -euo pipefail
HOST="${1:?Uso: deploy/deploy.sh <host-ssh>}"
cd "$(dirname "$0")/.."

echo "== Copia consistente de la base"
python3 - <<'PY'
import sqlite3
src = sqlite3.connect("file:data/licitaciones.db?mode=ro", uri=True)
dst = sqlite3.connect("data/licitaciones.deploy.db")
src.backup(dst)
dst.close(); src.close()
PY

echo "== Código"
ssh "$HOST" 'mkdir -p ~/licitaciones/data ~/.config/systemd/user'
rsync -az --delete --exclude data/ --exclude .env --exclude __pycache__/ --exclude .git/ ./ "$HOST":licitaciones/
echo "== Base de datos"
rsync -az --progress data/licitaciones.deploy.db "$HOST":licitaciones/data/licitaciones.db.new
rm -f data/licitaciones.deploy.db

echo "== Servicios"
ssh "$HOST" '
  set -e
  cd ~/licitaciones
  systemctl --user stop licitaciones.service licitaciones-sync.timer 2>/dev/null || true
  rm -f data/licitaciones.db-wal data/licitaciones.db-shm
  mv data/licitaciones.db.new data/licitaciones.db
  cp deploy/licitaciones.service deploy/licitaciones-sync.service deploy/licitaciones-sync.timer ~/.config/systemd/user/
  systemctl --user daemon-reload
  systemctl --user enable --now licitaciones.service licitaciones-sync.timer
  sleep 2
  curl -fsS -o /dev/null -w "servidor local: %{http_code}\n" http://127.0.0.1:8787/api/resumen
  loginctl show-user "$USER" -p Linger
'
echo "Listo. Si Linger=no, ejecuta en el servidor: sudo loginctl enable-linger \$USER"
echo "Falta publicar http://127.0.0.1:8787 detrás de tu proxy o túnel (Caddy, nginx, cloudflared)."
