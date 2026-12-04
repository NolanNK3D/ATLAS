#!/usr/bin/env bash
# Arrete ATLAS proprement (equivalent de Ctrl+C) et ferme la fenetre du HUD.
# Ollama reste actif (il libere la VRAM seul).
HOTE=""
[ -f /.flatpak-info ] && HOTE="flatpak-spawn --host"

$HOTE pkill -INT -f "python -u jarvis14.py" && echo "ATLAS arrete." \
  || echo "ATLAS ne tournait pas."
# Ferme la fenetre d'application du HUD (navigateur lance avec --app=...).
$HOTE pkill -f -- "--app=http://127.0.0.1:8770" || true
sleep 1
