#!/usr/bin/env bash
# Install both interfaces of the Playwright pair, pinned, with their browsers.
#   ./scripts/install_playwright.sh
set -euo pipefail
npm install -g @playwright/cli@0.1.26 @playwright/mcp@0.0.87
playwright-cli install-browser chromium
npx --yes @playwright/mcp@0.0.87 install-browser chrome-for-testing
playwright-cli --version
playwright-mcp --version
