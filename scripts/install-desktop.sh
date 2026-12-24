#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS="$DATA_HOME/applications"
ICONS="$DATA_HOME/icons/hicolor/scalable/apps"
mkdir -p "$APPS" "$ICONS"
install -m 644 "$ROOT/siliconcanvas/data/siliconcanvas.svg" "$ICONS/siliconcanvas.svg"
sed -e "s|@EXEC@|$ROOT/bin/siliconcanvas gui|g" \
    -e "s|@PROJECT_ROOT@|$ROOT|g" \
    -e "s|@ICON@|$ICONS/siliconcanvas.svg|g" \
    "$ROOT/packaging/siliconcanvas.desktop.in" > "$APPS/siliconcanvas.desktop"
if command -v desktop-file-validate >/dev/null 2>&1; then
  desktop-file-validate "$APPS/siliconcanvas.desktop"
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPS" >/dev/null 2>&1 || true
fi
echo "Installed desktop entry: $APPS/siliconcanvas.desktop"
