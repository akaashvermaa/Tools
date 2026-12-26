#!/usr/bin/env bash
# Install (or remove) a clickable Linux desktop launcher for Aura Tools.
#
#   ./install-desktop.sh              add to Application Menu and Desktop
#   ./install-desktop.sh --no-desktop add to Application Menu only
#   ./install-desktop.sh --uninstall  remove installed launchers

set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
APP_MENU_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
APP_MENU_FILE="$APP_MENU_DIR/aura-tools.desktop"
DESKTOP_DIR="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
DESKTOP_FILE="$DESKTOP_DIR/Aura Tools.desktop"

uninstall=0
with_desktop=1
for arg in "$@"; do
  case "$arg" in
    --uninstall) uninstall=1 ;;
    --no-desktop) with_desktop=0 ;;
    -h|--help)
      echo "Usage: ./install-desktop.sh [--no-desktop | --uninstall]"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 1
      ;;
  esac
done

if [ "$uninstall" -eq 1 ]; then
  rm -f "$APP_MENU_FILE" "$DESKTOP_FILE"
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APP_MENU_DIR" 2>/dev/null || true
  echo "[+] Removed Aura Tools Linux launchers."
  exit 0
fi

chmod +x "$APP_DIR/run.sh" "$APP_DIR/run.command" "$APP_DIR/launch.py" "$APP_DIR/Aura Tools.desktop"

# Escape reserved characters for the .desktop Exec field (double-escaped: once for .desktop string, once for Exec quoting)
escape_exec() {
  printf '%s' "$1" | sed 's/\\/\\\\\\\\/g; s/"/\\\\"/g; s/\$/\\\\$/g; s/`/\\\\`/g'
}

EXEC_CMD="\"$(escape_exec "$APP_DIR/run.command")\""
ICON_PATH="$APP_DIR/aura/static/logo.png"

write_entry() {
  local target="$1"
  cat > "$target" <<EOF
[Desktop Entry]
Version=1.0
Type=Application
Name=Aura Tools
Comment=Local PDF, image, video, and downloader toolkit
Path=$APP_DIR
Exec=$EXEC_CMD
Icon=$ICON_PATH
Terminal=true
Categories=Utility;
StartupNotify=true
EOF
  chmod +x "$target"
  if command -v gio >/dev/null 2>&1; then
    gio set "$target" metadata::trusted true 2>/dev/null || true
  fi
}

mkdir -p "$APP_MENU_DIR"
write_entry "$APP_MENU_FILE"
echo "[+] Installed Application Menu launcher: $APP_MENU_FILE"

if [ "$with_desktop" -eq 1 ] && [ -d "$DESKTOP_DIR" ]; then
  write_entry "$DESKTOP_FILE"
  echo "[+] Installed Desktop shortcut: $DESKTOP_FILE"
fi

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APP_MENU_DIR" 2>/dev/null || true
fi

echo "[+] Done! You can now click 'Aura Tools' from your Application Menu or Desktop."
