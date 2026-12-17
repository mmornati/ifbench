#!/usr/bin/env bash
# Install both interfaces of the homeassistant pair: ha-mcp and hass-cli.
#   ./scripts/install_homeassistant.sh
set -euo pipefail
uv tool install --python 3.14 ha-mcp==9.5.0   # needs Python 3.14
uv tool install --python 3.13 homeassistant-cli==1.0.1
hass-cli --version
command -v ha-mcp
