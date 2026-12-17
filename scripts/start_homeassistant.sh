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
  # Plus the requirements the demo integration and its dependencies would otherwise
  # install on first start (racing the demo setup on slow machines).
  uv pip install -q --python "$DIR/venv/bin/python" "homeassistant==$VERSION" \
    numpy==2.3.2 PyTurboJPEG==1.8.3 mutagen==1.48.1 pyspeex-noise==1.0.2 pymicro-vad==1.0.1 \
    hassil==3.13.1 home-assistant-intents==2026.12.1 gazetteer-matcher==1.1.0 \
    unicode-rbnf==2.5.2 infrared-protocols==10.9.0 rf-protocols==4.3.0 aiohasupervisor==0.11.0 \
    async-timeout==4.0.3 ha-ffmpeg==3.2.2 home-assistant-frontend==20261125.5 pyqrcode==1.2.1 \
    pyotp==2.10.0 >&2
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
  # Home Assistant 2026.12 moves the http: YAML into .storage/http as a "pending" trial
  # and, with nobody to confirm it in the UI, restarts after 5 minutes to revert to the
  # default config, which a plain `hass` process does not survive. Store the config as
  # the confirmed ("stable") one instead.
  mkdir -p "$CFG/.storage"
  PORT=$PORT "$DIR/venv/bin/python" - "$CFG/.storage/http" <<'PY'
import datetime, json, os, sys
conf = {
    "server_port": int(os.environ["PORT"]), "server_host": ["127.0.0.1"],
    "cors_allowed_origins": ["https://cast.home-assistant.io"], "login_attempts_threshold": -1,
    "ip_ban_enabled": True, "ssl_profile": "intermediate_v6", "use_x_frame_options": True,
    "ssl_peer_certificate_remote": False,
    "created_at": datetime.datetime.now(datetime.UTC).isoformat(), "error": None,
    "error_message": None,
}
data = {"stable": conf, "pending": None, "yaml_migration_done": True}
with open(sys.argv[1], "w") as f:
    json.dump({"version": 3, "minor_version": 2, "key": "http", "data": data}, f, indent=2)
PY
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

if [ ! -s "$DIR/token" ]; then
  (umask 077; uv run --project "$HERE/.." python "$HERE/ha_token.py" "$URL" "$USER_NAME" \
    "$(cat "$DIR/password")" > "$DIR/token")
fi
# The demo integration sets up its entities a little after the API comes up.
for _ in $(seq 1 120); do
  code=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $(cat "$DIR/token")" \
    "$URL/api/states/light.living_room_rgbww_lights" || true)
  [ "$code" = 200 ] && break
  sleep 1
done
echo "export IFBENCH_HASS_URL=$URL"
echo "export IFBENCH_HASS_TOKEN=\"\$(cat '$DIR/token')\""
