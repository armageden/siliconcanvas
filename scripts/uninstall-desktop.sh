#!/usr/bin/env bash
set -euo pipefail
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
rm -f "$DATA_HOME/applications/siliconcanvas.desktop" "$DATA_HOME/icons/hicolor/scalable/apps/siliconcanvas.svg"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true
fi
echo "Removed SiliconCanvas desktop entry"
