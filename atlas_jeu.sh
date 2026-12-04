#!/usr/bin/env bash
# Libere / reprend le GPU pour jouer. Sans sudo.
#   ./atlas_jeu.sh pause    -> libere la VRAM (arrete le service atlas-ollama s'il existe,
#                              sinon decharge les modeles d'Ollama)
#   ./atlas_jeu.sh reprise  -> redemarre / reprend Ollama
#   ./atlas_jeu.sh etat     -> etat d'Ollama + VRAM
set -euo pipefail
HOTE=""
[ -f /.flatpak-info ] && HOTE="flatpak-spawn --host"
API=http://127.0.0.1:11434

service_atlas() { $HOTE systemctl --user cat atlas-ollama >/dev/null 2>&1; }

decharger_modeles() {
  curl -sf "$API/api/ps" | python3 -c 'import json,sys; [print(m["name"]) for m in json.load(sys.stdin).get("models", [])]' \
    | while read -r m; do
        curl -sf "$API/api/generate" -d "{\"model\":\"$m\",\"keep_alive\":0}" >/dev/null || true
      done
}

case "${1:-etat}" in
  pause)   if service_atlas; then $HOTE systemctl --user stop atlas-ollama; else decharger_modeles; fi ;;
  reprise) if service_atlas; then $HOTE systemctl --user start atlas-ollama; fi ;;
  etat)    ;;
  *) echo "usage: $0 pause|reprise|etat"; exit 1 ;;
esac
if curl -sf "$API/api/version" >/dev/null; then echo "Ollama : actif"; else echo "Ollama : arrete"; fi
command -v nvidia-smi >/dev/null && $HOTE nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader || true
