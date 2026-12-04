# Installation sous Linux (Linux Mint, Ubuntu, Debian…)

ATLAS tourne sous Linux en session **X11** (Linux Mint Cinnamon par défaut) comme
**Wayland** (KDE, GNOME). La session est détectée toute seule
(`WAYLAND_DISPLAY` / `XDG_SESSION_TYPE`) :

| Fonction | X11 (Mint Cinnamon) | Wayland (KDE / GNOME) |
|---|---|---|
| Presse-papiers | `xclip` (ou `xsel`) | `wl-clipboard` |
| Capture d'écran | `gnome-screenshot`, sinon Pillow | `spectacle` (KDE), `gnome-screenshot`, `grim` |
| Volume / muet | `wpctl` (PipeWire), sinon `pactl` | idem |
| Lecture / pause | `playerctl` | idem |
| Notifications, rappels | `notify-send` + minuteurs `systemd --user` | idem |
| Applis intégrées | `gnome-calculator`, `xed`, `nemo`, `cinnamon-settings` | `kcalc`, `kwrite`, `dolphin`… |

Le contrôle de la souris (`tools/souris.py`) reste réservé à Windows.

## 1. Paquets système (Linux Mint 22 / Ubuntu 24.04)

```bash
sudo apt update
sudo apt install -y git curl libportaudio2 ffmpeg xclip playerctl libnotify-bin \
     pipewire-bin wireplumber pulseaudio-utils gnome-screenshot
# Optionnel : faire sonner / envoyer un lien au téléphone
sudo apt install -y kdeconnect
```

## 2. uv et Python 3.13

ATLAS demande Python 3.13 ; `uv` le télécharge tout seul (rien à compiler) :

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
git clone <url-du-depot> atlas && cd atlas
uv sync
```

## 3. Ollama (mode local)

```bash
curl -fsSL https://ollama.com/install.sh | sh     # installe le service « ollama »
ollama pull qwen3.5:4b
```

## 4. Configuration

```bash
cp config.example.yaml config.yaml
```

Renseigne au minimum `assistant.domicile` (ta ville) et, si tu utilises le cloud,
tes clés dans `config.yaml` (jamais versionné). `uv run python scripts/doctor.py`
vérifie l'installation.

## 5. Lancer / arrêter

```bash
./lancer_atlas.sh      # démarre Ollama si besoin, précharge le modèle, lance ATLAS + HUD
./arreter_atlas.sh
./atlas_jeu.sh pause   # libère la VRAM pour jouer (./atlas_jeu.sh reprise ensuite)
```

Le HUD s'ouvre en fenêtre d'application avec Brave, Chrome ou Chromium s'ils sont
installés, sinon dans le navigateur par défaut.

## Dépannage

- **« PortAudio library not found »** : `sudo apt install libportaudio2`.
- **Presse-papiers vide sous X11** : installe `xclip`.
- **Volume sans effet** : vérifie que PipeWire tourne (`wpctl status`) ; sinon
  `pactl` (PulseAudio) est utilisé automatiquement.
