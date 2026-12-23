#!/usr/bin/env bash
# Corre en el SERVIDOR (Ubuntu), con sudo, después de deploy/subir.sh. Es idempotente: sirve para instalar y para actualizar.
#   sudo bash ~/tableros-sigma-deploy/code/deploy/instalar_en_servidor.sh
# Variables opcionales: APP_DIR (default /opt/tableros-sigma), PUERTO (default 8510), BIND (default 0.0.0.0), USUARIO_SERVICIO (default tablero-sigma).
set -euo pipefail

[ "$(id -u)" = 0 ] || { echo "Correr con sudo."; exit 1; }
APP_DIR="${APP_DIR:-/opt/tableros-sigma}"
PUERTO="${PUERTO:-8510}"
PUERTO_STOCK="${PUERTO_STOCK:-8511}"   # Stock de Piso, servicio aparte
BIND="${BIND:-0.0.0.0}"          # 0.0.0.0 = red interna + Tailscale (como los otros tableros); 127.0.0.1 = solo tailscale serve
SVC_USER="${USUARIO_SERVICIO:-tablero-sigma}"
ORIGEN="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"           # .../tableros-sigma-deploy/code (raíz del repo)
STAGE="$(dirname "$ORIGEN")"                                          # .../tableros-sigma-deploy
LOG_DIR=/var/log/tablero-sigma

echo "== Paquetes =="
apt-get update -qq
apt-get install -y -qq python3-venv python3-pip rsync >/dev/null

echo "== Usuario de servicio ($SVC_USER, sin sudo ni shell) =="
id "$SVC_USER" >/dev/null 2>&1 || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin "$SVC_USER"
mkdir -p "$APP_DIR" "$LOG_DIR"

echo "== Código (no pisa data/, .env ni venv) =="
rsync -a --delete --exclude data --exclude .env --exclude venv "$ORIGEN"/ "$APP_DIR"/

echo "== Datos y .env (solo si se subieron con --con-datos / --con-env) =="
if [ -d "$STAGE/data" ]; then
  mkdir -p "$APP_DIR/data"
  rsync -a "$STAGE/data/" "$APP_DIR/data/"
  rm -rf "$STAGE/data"
  echo "   datos copiados"
fi
if [ -f "$STAGE/.env" ]; then
  mv "$STAGE/.env" "$APP_DIR/.env"
  echo "   .env instalado"
fi
[ -f "$APP_DIR/.env" ] || echo "   AVISO: falta $APP_DIR/.env (el ETL no va a andar hasta que lo subas con --con-env)."
mkdir -p "$APP_DIR/data/auth" "$APP_DIR/data/silver" "$APP_DIR/data/_meta"
# Producción: los datos se guardan en el servidor (ruta absoluta); el resto del .env queda como está
if [ -f "$APP_DIR/.env" ] && ! grep -q '^SIGMA_DATA_DIR=' "$APP_DIR/.env"; then echo "SIGMA_DATA_DIR=$APP_DIR/data" >> "$APP_DIR/.env"; fi

echo "== Entorno Python =="
[ -d "$APP_DIR/venv" ] || python3 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install -q --upgrade pip
"$APP_DIR/venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

echo "== Idioma de la página (evita que Chrome/Edge la traduzcan del inglés) =="
# Streamlit sirve static/index.html con lang="en". Se corrige en el HTML estático (se reaplica en cada instalación,
# porque pip puede restaurar el archivo original).
"$APP_DIR/venv/bin/python" - <<'PYEOF'
import pathlib, streamlit
f = pathlib.Path(streamlit.__file__).parent / "static" / "index.html"
h = f.read_text(encoding="utf-8")
n = h
if '<html lang="en"' in n:
    n = n.replace('<html lang="en"', '<html lang="es" translate="no"', 1)
if 'name="google"' not in n:
    n = n.replace("<head>", '<head><meta name="google" content="notranslate">', 1)
if n != h:
    f.write_text(n, encoding="utf-8")
    print("   index.html de Streamlit parcheado (lang=es + notranslate)")
else:
    print("   index.html ya estaba parcheado")
PYEOF

echo "== Permisos =="
chown -R "$SVC_USER":"$SVC_USER" "$APP_DIR" "$LOG_DIR"
# El DW (dw-logistica, cron de DW_USER) lee data/silver y data/_meta: entra por el grupo del servicio. data/auth queda cerrado.
DW_USER="${DW_USER:-administrador}"
chmod 750 "$APP_DIR/data"
chmod 700 "$APP_DIR/data/auth"
find "$APP_DIR/data/silver" "$APP_DIR/data/_meta" -type d -exec chmod 750 {} +
find "$APP_DIR/data/silver" "$APP_DIR/data/_meta" -type f -exec chmod 640 {} +
if id "$DW_USER" >/dev/null 2>&1; then usermod -aG "$SVC_USER" "$DW_USER"; fi
[ -f "$APP_DIR/.env" ] && chmod 600 "$APP_DIR/.env"
find "$APP_DIR/data/auth" -type f -exec chmod 600 {} \; 2>/dev/null || true

echo "== Ingreso único de gerencia (lectura de auth_config.yaml de tableros-pejinakis) =="
SSO_CONF="${SSO_CONF:-/opt/tableros-pejinakis/auth_config.yaml}"
if [ -f "$SSO_CONF" ]; then
  command -v setfacl >/dev/null || apt-get install -y -qq acl >/dev/null
  setfacl -m "u:$SVC_USER:r" "$SSO_CONF"
  runuser -u "$SVC_USER" -- test -r "$SSO_CONF" && echo "   $SVC_USER puede leer $SSO_CONF" \
    || echo "   AVISO: $SVC_USER no puede leer $SSO_CONF (revisar permisos de la carpeta): el ingreso único queda apagado"
else
  echo "   AVISO: no está $SSO_CONF: el ingreso único queda apagado"
fi

echo "== Servicio systemd ($BIND:$PUERTO) =="
sed -e "s|@APP_DIR@|$APP_DIR|g" -e "s|@PUERTO@|$PUERTO|g" -e "s|@BIND@|$BIND|g" -e "s|@SVC_USER@|$SVC_USER|g" \
    "$APP_DIR/deploy/tablero-sigma.service" > /etc/systemd/system/tablero-sigma.service
systemctl daemon-reload
systemctl enable tablero-sigma >/dev/null
systemctl restart tablero-sigma

echo "== Servicio systemd Stock de Piso ($BIND:$PUERTO_STOCK) =="
sed -e "s|@APP_DIR@|$APP_DIR|g" -e "s|@PUERTO_STOCK@|$PUERTO_STOCK|g" -e "s|@BIND@|$BIND|g" -e "s|@SVC_USER@|$SVC_USER|g" \
    "$APP_DIR/deploy/tablero-stock.service" > /etc/systemd/system/tablero-stock.service
systemctl daemon-reload
systemctl enable tablero-stock >/dev/null
systemctl restart tablero-stock

echo "== Cron del ETL (06:00 y 16:00 de Salta = 09:00 y 19:00 UTC) y rotación de logs =="
sed -e "s|@APP_DIR@|$APP_DIR|g" -e "s|@SVC_USER@|$SVC_USER|g" "$APP_DIR/deploy/cron-tableros" > /etc/cron.d/tablero-sigma
chmod 644 /etc/cron.d/tablero-sigma
cp "$APP_DIR/deploy/logrotate-tableros" /etc/logrotate.d/tablero-sigma

sleep 3
echo
systemctl --no-pager --lines=0 status tablero-sigma | head -5 || true
echo "Escuchando:"; ss -ltn | grep ":$PUERTO_STOCK " || echo "  (stock todavía no escucha: journalctl -u tablero-stock -n 50)"
ss -ltn | grep ":$PUERTO " || echo "  (todavía no escucha: mirá 'journalctl -u tablero-sigma -n 50')"
echo "Zona horaria del servidor: $(timedatectl show -p Timezone --value 2>/dev/null || date +%Z). El cron está escrito en UTC: 09:00 UTC = 06:00 Salta y 19:00 UTC = 16:00 Salta."
echo
echo "Siguiente paso (acceso por Tailscale con HTTPS):"
echo "  sudo tailscale serve --bg --https=8443 http://127.0.0.1:$PUERTO"
echo "  tailscale serve status"
