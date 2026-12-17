#!/usr/bin/env bash
# Install both interfaces of the garmin pair, then sign in to each once.
#   ./scripts/install_garmin.sh
set -euo pipefail
GCCLI_VERSION=v3.4.0
GARMIN_MCP="git+https://github.com/Taxuspt/garmin_mcp@8358db9d56a519317652468096f88cf0877d0988"

if ! command -v gccli >/dev/null; then
  if command -v brew >/dev/null; then
    brew install bpauli/tap/gccli
  else
    # build from source (needs Go; GOTOOLCHAIN=auto fetches the Go version gccli asks for)
    tmp=$(mktemp -d)
    git clone -q --depth 1 --branch "$GCCLI_VERSION" https://github.com/bpauli/gccli "$tmp/gccli"
    mkdir -p "$HOME/.local/bin"
    (cd "$tmp/gccli" && GOTOOLCHAIN=auto go build -o "$HOME/.local/bin/gccli" ./cmd/gccli)
    rm -rf "$tmp"
  fi
fi
uv sync --extra garmin   # python-garminconnect, for the reference values
uvx --python 3.12 --from "$GARMIN_MCP" garmin-mcp --help >/dev/null 2>&1 || true

cat <<'MSG'
Now sign in once to each interface (the tasks only read your data):
  uvx --python 3.12 --from git+https://github.com/Taxuspt/garmin_mcp@8358db9d56a519317652468096f88cf0877d0988 garmin-mcp-auth   # tokens in ~/.garminconnect
  gccli auth login you@example.com                                                      # tokens in your keychain
MSG
