#!/usr/bin/env bash
# ATLAS pendant les jeux (service utilisateur, sans sudo) : la carte graphique
# est toujours rendue au jeu.
#
# Toutes les 5 s : un jeu tourne-t-il ? (jeu Steam = processus
# « reaper SteamLaunch AppId=<n> » qui utilise vraiment le GPU ; aussi gamescope,
# ou motifs perso dans ATLAS_JEU_MOTIFS, ex. "heroic|lutris-wrapper").
# Deux comportements, selon « jeu: mode: » dans config.yaml :
#   - leger (defaut) : Ollama GPU arrete, Ollama PROCESSEUR (atlas-ollama-cpu,
#                      zero VRAM) demarre avec un modele adapte ; ATLAS continue
#                      d'ecouter et repond en version allegee (drapeau mode-jeu).
#   - pause          : Ollama arrete, ATLAS n'ecoute plus (drapeau pause-jeu).
# Jeu termine (30 s sans jeu : un lanceur disparait parfois quelques secondes au
# demarrage) : retour a l'Ollama GPU, drapeau retire.
# Ollama GPU n'est relance QUE si c'est ce script qui l'a arrete.
#
# Installer   : scripts/atlas_jeu_auto.sh installer
# Desinstaller: scripts/atlas_jeu_auto.sh desinstaller
# Etat        : systemctl --user status atlas-jeu-auto
set -uo pipefail

DOSSIER="$HOME/.cache/atlas"
CONFIG="$(dirname "$(realpath "$0")")/../config.yaml"
INTERVALLE=5
REPRISE_APRES=6          # verifications sans jeu avant de reprendre (6 x 5 s)
MOTIFS_EXTRA="${ATLAS_JEU_MOTIFS:-}"
UNITE="$HOME/.config/systemd/user/atlas-jeu-auto.service"
QUADLET_CPU="$HOME/.config/containers/systemd/atlas-ollama-cpu.container"

journal() { echo "$(date '+%H:%M:%S') $*"; }

# Un jeu Steam ne compte que s'il utilise vraiment le GPU : apres un jeu, un
# lanceur (Ubisoft Connect, EA...) peut rester ouvert sous le meme « reaper »
# en n'utilisant que quelques dizaines de Mo de VRAM.
VRAM_MIN_JEU=300   # Mo

jeu_steam_actif() {
  local lanceurs pid mo p
  # [1-9] : un AppId reel (pas 0). Le motif ne se trouve pas lui-meme.
  lanceurs=" $(pgrep -f 'SteamLaunch AppId=[1-9]' | tr '\n' ' ') "
  [ "$lanceurs" = "  " ] && return 1
  command -v nvidia-smi >/dev/null || return 0      # pas de mesure possible : prudence
  # Processus graphiques : « | 0 N/A N/A <PID> <type> <nom> <N>MiB | »
  while read -r pid mo; do
    [ "${mo:-0}" -ge "$VRAM_MIN_JEU" ] || continue
    p=$pid
    while [ -n "$p" ] && [ "$p" -gt 1 ]; do          # remonte vers le reaper du jeu
      case "$lanceurs" in *" $p "*) return 0 ;; esac
      p=$(ps -o ppid= -p "$p" 2>/dev/null | tr -d ' ')
    done
  done < <(nvidia-smi 2>/dev/null | awk '$NF=="|" && $(NF-1) ~ /MiB$/ && $5 ~ /^[0-9]+$/ \
                                             {m=$(NF-1); sub("MiB","",m); print $5, m}')
  return 1
}

jeu_en_cours() {
  jeu_steam_actif && return 0
  pgrep -x 'gamescope|gamescope-wl' >/dev/null && return 0
  [ -n "$MOTIFS_EXTRA" ] && pgrep -f "$MOTIFS_EXTRA" >/dev/null && return 0
  return 1
}

# Reglage « jeu: » de config.yaml (mode, modele) ; valeur par defaut sinon.
reglage_jeu() {
  local v
  v=$(awk -v cle="$1" '/^jeu:/{s=1;next} /^[^ #]/{s=0} s && $1==cle":" {gsub(/"/,"",$2); print $2; exit}' \
      "$CONFIG" 2>/dev/null)
  echo "${v:-$2}"
}

drapeau_actif() { ls "$DOSSIER"/pause-jeu "$DOSSIER"/mode-jeu 2>/dev/null | head -1; }

entrer_jeu() {
  local mode drapeau etat=""
  mode=$(reglage_jeu mode leger)
  if systemctl --user is-active --quiet atlas-ollama; then
    systemctl --user stop atlas-ollama
    etat="ollama"
  fi
  if [ "$mode" = "leger" ] && [ -f "$QUADLET_CPU" ]; then
    drapeau="$DOSSIER/mode-jeu"
    echo "$etat" > "$drapeau"
    systemctl --user start atlas-ollama-cpu
    # Precharge le petit modele en RAM (en fond) : premiere reponse plus rapide.
    ( for _ in $(seq 1 30); do
        curl -sf http://127.0.0.1:11434/api/version >/dev/null && break; sleep 1
      done
      curl -sf http://127.0.0.1:11434/api/generate \
        -d "{\"model\":\"$(reglage_jeu modele qwen3:4b-instruct)\",\"keep_alive\":-1}" >/dev/null ) &
    journal "jeu detecte : GPU libere, ATLAS en mode leger (processeur)"
  else
    echo "$etat" > "$DOSSIER/pause-jeu"
    journal "jeu detecte : GPU libere, ATLAS en pause"
  fi
}

sortir_jeu() {
  local drapeau=$1
  systemctl --user stop atlas-ollama-cpu 2>/dev/null
  if [ "$(cat "$drapeau")" = "ollama" ]; then
    systemctl --user start atlas-ollama
    journal "jeu termine : Ollama GPU relance"
  fi
  rm -f "$drapeau"
  journal "ATLAS reprend en mode normal"
}

surveiller() {
  mkdir -p "$DOSSIER"
  local absent=0 drapeau
  journal "surveillance des jeux demarree"
  while true; do
    drapeau=$(drapeau_actif)
    if jeu_en_cours; then
      absent=0
      [ -z "$drapeau" ] && entrer_jeu
    elif [ -n "$drapeau" ]; then
      absent=$((absent + 1))
      [ "$absent" -ge "$REPRISE_APRES" ] && { sortir_jeu "$drapeau"; absent=0; }
    fi
    sleep "$INTERVALLE"
  done
}

installer_quadlet_cpu() {
  mkdir -p "$(dirname "$QUADLET_CPU")"
  cat > "$QUADLET_CPU" <<'EOF2'
# ATLAS - Ollama sur PROCESSEUR seulement (aucune VRAM) : utilise pendant les jeux
# par scripts/atlas_jeu_auto.sh, a la place de atlas-ollama (meme port).
[Unit]
Description=ATLAS - Ollama processeur (mode jeu)
Conflicts=atlas-ollama.service

[Container]
Image=docker.io/ollama/ollama:latest
ContainerName=atlas-ollama-cpu
SecurityLabelDisable=true
PublishPort=127.0.0.1:11434:11434
Volume=%h/.ollama:/root/.ollama
# Garde le modele en RAM tout le jeu (le service s'arrete a la fin du jeu).
Environment=OLLAMA_KEEP_ALIVE=-1
Environment=OLLAMA_MAX_LOADED_MODELS=1
Environment=OLLAMA_NUM_PARALLEL=1
Environment=OLLAMA_FLASH_ATTENTION=1
Environment=OLLAMA_CONTEXT_LENGTH=8192

[Service]
# Le jeu passe avant : ATLAS ne prend le processeur que s'il est libre.
CPUWeight=30
Restart=on-failure
EOF2
}

HOTE=""
[ -f /.flatpak-info ] && HOTE="flatpak-spawn --host"

case "${1:-surveiller}" in
  surveiller) surveiller ;;
  quadlet-cpu) installer_quadlet_cpu; $HOTE systemctl --user daemon-reload; echo "OK" ;;
  installer)
    mkdir -p "$(dirname "$UNITE")"
    cat > "$UNITE" <<EOF
[Unit]
Description=ATLAS - pause automatique pendant les jeux

[Service]
ExecStart=$(realpath "$0") surveiller
Restart=on-failure

[Install]
WantedBy=default.target
EOF
    installer_quadlet_cpu
    $HOTE systemctl --user daemon-reload
    $HOTE systemctl --user enable --now atlas-jeu-auto
    echo "Installe et demarre."
    ;;
  desinstaller)
    $HOTE systemctl --user disable --now atlas-jeu-auto
    $HOTE systemctl --user stop atlas-ollama-cpu 2>/dev/null
    rm -f "$UNITE" "$QUADLET_CPU" "$DOSSIER/pause-jeu" "$DOSSIER/mode-jeu"
    $HOTE systemctl --user daemon-reload
    echo "Desinstalle."
    ;;
  *) echo "usage: $0 installer|desinstaller|surveiller"; exit 1 ;;
esac
