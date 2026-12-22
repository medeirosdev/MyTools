#!/usr/bin/env bash
# Installs MyTools for the current user: ~/.local/opt/MyTools, `mytools` command and menu entry.
set -euo pipefail
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.local/opt/MyTools"
BIN="$HOME/.local/bin"
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/256x256/apps"

if [[ "${1:-}" == "--uninstall" ]]; then
  rm -rf "$DEST" "$BIN/mytools" "$APPS/mytools.desktop" "$ICONS/mytools.png"
  echo "MyTools removido."
  exit 0
fi

mkdir -p "$DEST" "$BIN" "$APPS" "$ICONS"
if [[ "$SRC" != "$DEST" ]]; then
  rm -rf "$DEST"
  cp -a "$SRC" "$DEST"
fi
ln -sf "$DEST/MyTools" "$BIN/mytools"
ICON_SRC="$(find "$DEST" -path '*mytools/assets/icon.png' | head -n1)"
[[ -n "$ICON_SRC" ]] && cp "$ICON_SRC" "$ICONS/mytools.png"
cat > "$APPS/mytools.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=MyTools
Comment=Ferramentas offline para PDF, imagens e mídia
Exec=$DEST/MyTools
Icon=mytools
Terminal=false
Categories=Office;Graphics;Utility;
StartupWMClass=mytools
DESKTOP
update-desktop-database "$APPS" >/dev/null 2>&1 || true
echo "MyTools instalado em $DEST"
echo "Abra pelo menu de aplicativos ou rode 'mytools' (garanta que ~/.local/bin está no PATH)."
