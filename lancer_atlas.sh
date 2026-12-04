#!/usr/bin/env bash
# Lance ATLAS (Jarvis) sous Linux (Linux Mint, Ubuntu, Fedora, Bazzite...) :
# demarre Ollama si besoin, precharge le modele, puis lance Jarvis.
# Utilise la distrobox "atlas" si elle existe (Bazzite), sinon le Python du systeme.
set -euo pipefail
cd "$(dirname "$0")"

# Modele de la section "ollama:" de config.yaml.
MODELE="$(awk '/^ollama:/{s=1;next} /^[^ #]/{s=0} s&&/^  modele:/{gsub(/"/,"",$2);print $2;exit}' config.yaml 2>/dev/null || true)"
MODELE="${MODELE:-qwen3.5:4b}"

# Depuis le bac a sable Flatpak (VS Code), passer par l'hote.
HOTE=""
[ -f /.flatpak-info ] && HOTE="flatpak-spawn --host"

ouvrir_hud() {
  local url="http://127.0.0.1:8770/"
  for nav in brave-browser google-chrome google-chrome-stable chromium chromium-browser; do
    if $HOTE sh -c "command -v $nav" >/dev/null 2>&1; then
      $HOTE systemd-run --user --collect --quiet "$nav" --app="$url" && return
    fi
  done
  $HOTE systemd-run --user --collect --quiet flatpak run com.brave.Browser --app="$url" 2>/dev/null \
    || $HOTE xdg-open "$url"
}

# Deja lance ? On ne demarre pas un 2e Jarvis (double ecoute du micro) :
# on rouvre juste la fenetre du HUD.
if $HOTE pgrep -f "python -u jarvis14.py" >/dev/null; then
  echo "ATLAS tourne deja. Ouverture du HUD."
  ouvrir_hud
  sleep 2
  exit 0
fi

ollama_repond() { curl -sf http://127.0.0.1:11434/api/version >/dev/null; }

# Pendant un jeu, on ne rallume pas le GPU (voir scripts/atlas_jeu_auto.sh, optionnel).
EN_PAUSE_JEU=""
[ -f "$HOME/.cache/atlas/pause-jeu" ] || [ -f "$HOME/.cache/atlas/mode-jeu" ] && EN_PAUSE_JEU=1

if [ -z "$EN_PAUSE_JEU" ] && ! ollama_repond; then
  if $HOTE systemctl --user cat atlas-ollama >/dev/null 2>&1; then
    $HOTE systemctl --user start atlas-ollama          # service conteneur (Bazzite)
  elif systemctl is-enabled ollama >/dev/null 2>&1; then
    :                                                   # service systeme (installeur officiel)
  elif command -v ollama >/dev/null 2>&1; then
    nohup ollama serve >/dev/null 2>&1 &                # Ollama installe sans service
  else
    echo "Ollama introuvable (mode local). Installe-le : https://ollama.com/download"
  fi
fi

# Attend qu'Ollama reponde, puis precharge le modele en VRAM (en fond).
if [ -z "$EN_PAUSE_JEU" ]; then
  for _ in $(seq 1 30); do ollama_repond && break; sleep 1; done
  curl -sf http://127.0.0.1:11434/api/generate \
    -d "{\"model\":\"$MODELE\",\"prompt\":\"Bonjour\",\"stream\":false,\"think\":false,\"keep_alive\":\"30m\",\"options\":{\"num_predict\":1}}" >/dev/null &
fi

# Fermer le terminal arrete Jarvis proprement (Ctrl+C, fenetre fermee, fin normale).
trap '"$PWD/arreter_atlas.sh" >/dev/null' EXIT HUP TERM

UV="$(command -v uv || echo "$HOME/.local/bin/uv")"
if command -v distrobox >/dev/null 2>&1 && distrobox list 2>/dev/null | grep -qw atlas; then
  $HOTE distrobox enter atlas -- sh -c "cd '$PWD' && exec ~/.local/bin/uv run python -u jarvis14.py"
else
  "$UV" run python -u jarvis14.py
fi
