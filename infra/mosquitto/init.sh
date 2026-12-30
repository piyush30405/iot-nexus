#!/bin/sh
# One-shot broker bootstrap: create the Dynamic Security state file on first start only.
# Idempotent: an existing file (and its device credentials) is never overwritten.
set -eu
STATE=/mosquitto/data/dynamic-security.json
if [ -f "$STATE" ]; then
  echo "dynsec state exists; nothing to do"
  exit 0
fi
: "${IOTN_MQTT_ADMIN_PASSWORD:?IOTN_MQTT_ADMIN_PASSWORD is required}"
mosquitto_ctrl dynsec init "$STATE" iotn-admin "$IOTN_MQTT_ADMIN_PASSWORD" >/dev/null
chown 1883:1883 "$STATE"
chmod 600 "$STATE"
echo "dynsec state initialised with admin client iotn-admin"
