#!/usr/bin/env bash
# Export the flow diagrams (docs/diagrams/*.dav) to animated SVG with DynamicArchitectViewer.
# CI runs it with --check to make sure the committed SVGs match their sources.
#   ./scripts/export_diagrams.sh          # write docs/diagrams/*.svg
#   ./scripts/export_diagrams.sh --check  # fail when an SVG is missing or stale
set -euo pipefail
cd "$(dirname "$0")/.."
npx --yes dynamic-architect-viewer-cli@1.5.4 export "$@" docs/diagrams/*.dav
