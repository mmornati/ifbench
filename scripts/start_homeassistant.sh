#!/usr/bin/env bash
# Start a throwaway Home Assistant with the demo integration for the homeassistant pair.
#
#   ./scripts/start_homeassistant.sh            # installs on first run, then starts it
#   eval "$(./scripts/start_homeassistant.sh)"  # same, and exports IFBENCH_HASS_URL/TOKEN
#
# Everything lives in $IFBENCH_HASS_DIR (default ~/.cache/ifbench/homeassistant).
# Needs uv. Home Assistant 2026.12 runs on Python 3.14; uv fetches it if needed.
# Stop it with: kill "$(cat ~/.cache/ifbench/homeassistant/hass.pid)"
set -euo pipefail

VERSION=2026.12.2
DIR=${IFBENCH_HASS_DIR:-$HOME/.cache/ifbench/homeassistant}
PORT=${IFBENCH_HASS_PORT:-8123}
URL="http://127.0.0.1:$PORT"
USER_NAME=ifbench
CFG="$DIR/config"
HERE=$(cd "$(dirname "$0")" && pwd)

mkdir -p "$CFG"
if [ ! -x "$DIR/venv/bin/hass" ]; then
  echo "Installing Home Assistant $VERSION in $DIR/venv ..." >&2
  uv venv -q --python 3.14 "$DIR/venv" >&2
  uv pip install -q --python "$DIR/venv/bin/python" "homeassistant==$VERSION" numpy >&2
fi

cat > "$CFG/configuration.yaml" <<YAML
homeassistant:
  name: ifbench demo home
  unit_system: metric
  time_zone: Europe/Paris
  latitude: 45.76
  longitude: 4.83
  elevation: 170
  country: FR
http:
  server_port: $PORT
  server_host: 127.0.0.1
api:
demo:
YAML

if [ ! -f "$DIR/password" ]; then
  (umask 077; head -c 18 /dev/urandom | base64 | tr -d '/+=' > "$DIR/password")
  "$DIR/venv/bin/hass" --script auth -c "$CFG" add "$USER_NAME" "$(cat "$DIR/password")" >&2
fi

if ! curl -s -o /dev/null "$URL/api/"; then
  echo "Starting Home Assistant on $URL ..." >&2
  nohup "$DIR/venv/bin/hass" -c "$CFG" > "$DIR/hass.log" 2>&1 &
  echo $! > "$DIR/hass.pid"
fi
for _ in $(seq 1 180); do
  code=$(curl -s -o /dev/null -w '%{http_code}' "$URL/api/" || true)
  [ "$code" = 401 ] && break
  sleep 1
done
[ "$code" = 401 ] || { echo "Home Assistant did not start; see $DIR/hass.log" >&2; exit 1; }
# The demo integration sets up its entities a little after the API comes up.
sleep 5

if [ ! -s "$DIR/token" ]; then
  (umask 077; uv run --project "$HERE/.." python "$HERE/ha_token.py" "$URL" "$USER_NAME" \
    "$(cat "$DIR/password")" > "$DIR/token")
fi
echo "export IFBENCH_HASS_URL=$URL"
echo "export IFBENCH_HASS_TOKEN=\"\$(cat '$DIR/token')\""
