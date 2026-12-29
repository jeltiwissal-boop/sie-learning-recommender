#!/bin/sh
# Démarrage Render : restauration de la base (si réplication configurée) puis uvicorn sur $PORT.
set -euf   # -f : pas d’expansion de « * » dans la commande uvicorn
PORT="${PORT:-10000}"
WEB_CONCURRENCY="${WEB_CONCURRENCY:-1}"
export DB_PATH="${DB_PATH:-/app/data/organic.db}"
export LITESTREAM_PATH="${LITESTREAM_PATH:-organic.db}"
export LITESTREAM_REGION="${LITESTREAM_REGION:-auto}"
export LITESTREAM_ENDPOINT="${LITESTREAM_ENDPOINT:-}"
LITESTREAM_CONFIG="${LITESTREAM_CONFIG:-/etc/litestream.yml}"
mkdir -p "$(dirname "$DB_PATH")"

for v in SECRET_KEY RECSYS_HMAC_SALT ADMIN_PASSWORD; do
  eval "val=\${$v:-}"
  if [ -z "$val" ]; then
    echo "[organic] ERREUR : la variable $v n'est pas définie dans Render (Environment). Arrêt." >&2
    exit 1
  fi
done

APP="uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers $WEB_CONCURRENCY --proxy-headers --forwarded-allow-ips=*"

if [ -n "${LITESTREAM_BUCKET:-}" ] && [ -n "${LITESTREAM_ACCESS_KEY_ID:-}" ] && [ -n "${LITESTREAM_SECRET_ACCESS_KEY:-}" ]; then
  echo "[organic] Persistance : restauration de $DB_PATH depuis le bucket ${LITESTREAM_BUCKET}/${LITESTREAM_PATH}"
  if litestream restore -config "$LITESTREAM_CONFIG" -if-db-not-exists -if-replica-exists "$DB_PATH"; then
    exec litestream replicate -config "$LITESTREAM_CONFIG" -exec "$APP"
  fi
  # Restauration impossible (ex. limite quotidienne de transactions B2 : 403). Le site démarre quand même, mais SANS
  # réplication : rien n'est écrit dans le bucket, dont les données restent intactes et seront restaurées au prochain
  # redémarrage réussi. Les données créées pendant ce mode dégradé seront perdues à ce redémarrage.
  echo "[organic] ERREUR : restauration depuis ${LITESTREAM_BUCKET} impossible (voir le message ci-dessus)." >&2
  echo "[organic] MODE DÉGRADÉ : démarrage sans base restaurée et SANS réplication ; le bucket n'est pas modifié." >&2
  exec $APP
else
  echo "[organic] ATTENTION : aucune réplication configurée (LITESTREAM_*)."
  echo "[organic] Le disque Render gratuit est éphémère : comptes, interactions et versions du modèle seront PERDUS à chaque redémarrage ou redéploiement."
  exec $APP
fi
