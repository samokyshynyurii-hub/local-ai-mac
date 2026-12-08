#!/bin/zsh
# Local AI — installer for Apple Silicon Macs (M1 or newer, 16 GB RAM).
# Everything goes into one folder, ~/Local AI: apps, models, data. Nothing is installed system-wide.
#
# Easiest: download «Local-AI-Installer.dmg» from Releases and open «Install Local AI» (it runs this script).
# Or by hand:
#   git clone https://github.com/samokyshynyurii-hub/local-ai-mac.git ~/"Local AI"
#   cd ~/"Local AI" && ./install.sh                        # chat, photos, voice, drawing, Pi, Telegram
#   ./install.sh --with-flux3 --with-computer --with-3d    # + high-quality drawing, computer control, 3D models
#
# Safe to run again: finished parts are skipped, interrupted downloads resume.

set -e
LAI="$HOME/Local AI"
cd "$LAI" 2>/dev/null || { echo "❌ The repository must be at ~/Local AI (git clone … ~/\"Local AI\")"; exit 1; }
[[ "$PWD" == "$LAI" ]] || { echo "❌ Run it from ~/Local AI"; exit 1; }

# ── versions everything was tested with ────────────────────────────────────────
OLLAMA_VER=0.40.21
WEBUI_VER=0.14.0
COMFY_COMMIT=c226dc2
GGUF_COMMIT=6ea2651
NODE_VER=26.14.0
PI_VER=1.8.0
PY_VER=3.11
CHAT_MODELS=(gemma4:12b-mlx qwen3.5:9b bge-m3)
LANG_UI=en

WITH_FLUX3=0; WITH_COMPUTER=0; WITH_3D=0
for a in "$@"; do
  case $a in
    --with-flux3) WITH_FLUX3=1 ;;
    --with-computer) WITH_COMPUTER=1 ;;
    --with-3d) WITH_3D=1 ;;
    --all) WITH_FLUX3=1; WITH_COMPUTER=1; WITH_3D=1 ;;
    --ukrainian) LANG_UI=uk ;;
    *) echo "Unknown option: $a"; exit 1 ;;
  esac
done

say() { print -P "\n%F{cyan}▶ $1%f"; }
ok() { print -P "%F{green}✓ $1%f"; }
# resumable download over IPv4 (IPv6 downloads sometimes stall)
get() { mkdir -p "$(dirname "$2")"; [[ -s "$2" && ! -f "$2.part" ]] && { ok "have: ${2:t}"; return; }
        touch "$2.part"; curl -4 -L --fail --retry 5 -C - -o "$2" "$1" && rm -f "$2.part"; }
HF=https://huggingface.co

# ── 0. checks ──────────────────────────────────────────────────────────────────
say "Checking this Mac"
[[ "$(uname -m)" == arm64 ]] || { echo "❌ Needs an Apple Silicon Mac (M1 or newer)"; exit 1; }
[[ "$(sw_vers -productVersion | cut -d. -f1)" -ge 13 ]] || { echo "❌ Needs macOS 13 or newer"; exit 1; }
RAM=$(( $(sysctl -n hw.memsize) / 1073741824 ))
(( RAM >= 16 )) || echo "⚠️  ${RAM} GB RAM. This build targets 16 GB — the 9–12B models may not fit."
FREE=$(df -g "$HOME" | awk 'NR==2{print $4}')
NEED=$(( 60 + WITH_FLUX3*20 + WITH_COMPUTER*10 + WITH_3D*4 ))
(( FREE >= NEED )) || { echo "❌ Needs ~${NEED} GB free disk space, you have ${FREE} GB"; exit 1; }
# Xcode Command Line Tools are NOT required: without them ComfyUI comes as a tarball and the prebuilt app is used
HAVE_CLT=0; xcode-select -p >/dev/null 2>&1 && HAVE_CLT=1
ok "Mac: $(sysctl -n machdep.cpu.brand_string), ${RAM} GB, ${FREE} GB free"
mkdir -p bin cache data/webui data/telegram File models

# ── 1. uv + Python ─────────────────────────────────────────────────────────────
say "uv and Python $PY_VER"
if [[ ! -x bin/uv/uv ]]; then
  get https://github.com/astral-sh/uv/releases/latest/download/uv-aarch64-apple-darwin.tar.gz cache/uv.tgz
  mkdir -p bin/uv && tar -xzf cache/uv.tgz -C bin/uv --strip-components 1 && rm cache/uv.tgz
fi
export UV_PYTHON_INSTALL_DIR="$LAI/bin/python" UV_CACHE_DIR="$LAI/cache/uv"
UV=bin/uv/uv
$UV python install $PY_VER >/dev/null
export PY="$($UV python find $PY_VER)"   # our own Python — /usr/bin/python3 needs Xcode tools
ok "$($UV --version)"

# ── 2. Ollama ──────────────────────────────────────────────────────────────────
say "Ollama $OLLAMA_VER"
if [[ "$(bin/ollama/ollama --version 2>/dev/null | grep -o '[0-9.]*$')" != "$OLLAMA_VER" ]]; then
  get https://github.com/ollama/ollama/releases/download/v$OLLAMA_VER/ollama-darwin.tgz cache/ollama.tgz
  rm -rf bin/ollama && mkdir -p bin/ollama && tar -xzf cache/ollama.tgz -C bin/ollama && rm cache/ollama.tgz
fi
ok "$(bin/ollama/ollama --version 2>/dev/null | tail -1)"

# ── 3. Open WebUI ──────────────────────────────────────────────────────────────
say "Open WebUI $WEBUI_VER (a few minutes)"
[[ -x webui/venv/bin/python ]] || $UV venv -q --python $PY_VER webui/venv
$UV pip install -q --python webui/venv/bin/python "open-webui==$WEBUI_VER" pillow-heif pyautogui av ddgs qrcode
ok "Open WebUI"

# ── 4. ComfyUI (drawing) ───────────────────────────────────────────────────────
say "ComfyUI"
# source tarball of a pinned commit (no git needed); unpacked over the folder, models/ and venv stay
gh_tar() { [[ -f "$2/.lai_rev" && "$(cat "$2/.lai_rev")" == "$3" ]] && return
           get "https://codeload.github.com/$1/tar.gz/$3" "cache/${1:t}-$3.tgz"
           mkdir -p "$2" && tar -xzf "cache/${1:t}-$3.tgz" -C "$2" --strip-components 1 && echo "$3" > "$2/.lai_rev" && rm "cache/${1:t}-$3.tgz"; }
if (( HAVE_CLT )) || [[ -d comfyui/.git ]]; then
  [[ -d comfyui/.git ]] || git clone -q https://github.com/comfyanonymous/ComfyUI.git comfyui
  git -C comfyui fetch -q origin && git -C comfyui checkout -q $COMFY_COMMIT
  [[ -d comfyui/custom_nodes/ComfyUI-GGUF/.git ]] || git clone -q https://github.com/city96/ComfyUI-GGUF comfyui/custom_nodes/ComfyUI-GGUF
  git -C comfyui/custom_nodes/ComfyUI-GGUF checkout -q $GGUF_COMMIT
else
  gh_tar comfyanonymous/ComfyUI comfyui $COMFY_COMMIT
  gh_tar city96/ComfyUI-GGUF comfyui/custom_nodes/ComfyUI-GGUF $GGUF_COMMIT
fi
[[ -x comfyui/venv/bin/python ]] || $UV venv -q --python $PY_VER comfyui/venv
$UV pip install -q --python comfyui/venv/bin/python -r comfyui/requirements.txt -r comfyui/custom_nodes/ComfyUI-GGUF/requirements.txt timm
ok "ComfyUI"

# ── 5. Node + Pi (coding agent) ────────────────────────────────────────────────
say "Node $NODE_VER and Pi"
if [[ ! -x bin/node/bin/node ]]; then
  get https://nodejs.org/dist/v$NODE_VER/node-v$NODE_VER-darwin-arm64.tar.gz cache/node.tgz
  mkdir -p bin/node && tar -xzf cache/node.tgz -C bin/node --strip-components 1 && rm cache/node.tgz
fi
(cd bin/pi && PATH="$LAI/bin/node/bin:$PATH" npm install --silent --no-audit --no-fund "@earendil-works/pi-coding-agent@$PI_VER")
# 3D for Pi's games (Ursina/Panda3D, ~0.5 GB)
[[ -x bin/pi/venv3d/bin/python ]] || $UV venv -q --python $PY_VER bin/pi/venv3d
$UV pip install -q --python bin/pi/venv3d/bin/python ursina==7.0.0 panda3d==1.10.16 panda3d-gltf
ok "Pi $PI_VER"

# ── 6. Ollama models ───────────────────────────────────────────────────────────
say "Chat models (~17 GB)"
# our own temporary server on a separate port: a running Local AI blocks the internet for its Ollama on purpose
export OLLAMA_MODELS="$LAI/models" OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11438
unset HTTPS_PROXY HTTP_PROXY ALL_PROXY https_proxy http_proxy all_proxy
bin/ollama/ollama serve > cache/install_ollama.log 2>&1 &
STARTED=$!
trap 'kill $STARTED 2>/dev/null' EXIT
for i in {1..30}; do curl -s -m 1 127.0.0.1:11438/api/version >/dev/null && break; sleep 1; done
for m in $CHAT_MODELS; do bin/ollama/ollama pull $m; done
# Qwen for Pi: the same model with a longer context window (32K)
curl -s 127.0.0.1:11438/api/create -d '{"model":"qwen3.5:9b-pi","from":"qwen3.5:9b","parameters":{"num_ctx":32768},"stream":false}' >/dev/null
ok "$(bin/ollama/ollama list | tail -n +2 | wc -l | tr -d ' ') models"

# ── 7. Drawing and photo models (~13 GB) ───────────────────────────────────────
say "FLUX.2 klein 4B, BiRefNet, Real-ESRGAN"
M=comfyui/models
get $HF/unsloth/FLUX.2-klein-4B-GGUF/resolve/main/flux-2-klein-4b-Q8_0.gguf $M/diffusion_models/flux-2-klein-4b-Q8_0.gguf
get $HF/Comfy-Org/Flux-2-Klein-4B/resolve/main/split_files/text_encoders/qwen_3_4b.safetensors $M/text_encoders/qwen_3_4b.safetensors
get $HF/Comfy-Org/Flux-2-Klein-4B/resolve/main/split_files/vae/flux2-vae.safetensors $M/vae/flux2-vae.safetensors
get https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth $M/upscale_models/RealESRGAN_x4plus.pth
for f in BiRefNet_config.py birefnet.py config.json model.safetensors; do
  get $HF/ZhengPeng7/BiRefNet/resolve/main/$f $M/birefnet/$f
done

if (( WITH_FLUX3 )); then
  say "FLUX.3 klein («high quality», ~12 GB)"
  get $HF/unsloth/flux-3-image-klein-GGUF/resolve/main/flux-3-image-klein-Q6_K.gguf $M/diffusion_models/flux-3-image-klein-Q6_K.gguf
  if [[ ! -s $M/text_encoders/qwen3vl_4b.safetensors ]]; then
    for f in model-00001-of-00002.safetensors model-00002-of-00002.safetensors; do
      get $HF/Qwen/Qwen3-VL-4B-Instruct/resolve/main/$f cache/qwen3vl_dl/$f
    done
    "$PY" -I setup/merge_qwen3vl.py cache/qwen3vl_dl $M/text_encoders/qwen3vl_4b.safetensors && rm -rf cache/qwen3vl_dl
  fi
fi
if (( WITH_3D )); then
  say "Hunyuan3D-2mini (3D models from a picture, ~3.8 GB)"
  get $HF/tencent/Hunyuan3D-2mini/resolve/main/hunyuan3d-dit-v2-mini-turbo/model.fp16.safetensors $M/checkpoints/hunyuan3d-dit-v2-mini-turbo.safetensors
fi

# ── 8. Speech recognition (Whisper large-v3-turbo, ~1.5 GB) ────────────────────
say "Whisper"
HF_HUB_OFFLINE=0 webui/venv/bin/python -c "
from huggingface_hub import snapshot_download
snapshot_download('mobiuslabsgmbh/faster-whisper-large-v3-turbo', cache_dir='data/webui/cache/whisper/models')" >/dev/null
ok "Whisper"

# ── 9. Computer control (optional) ─────────────────────────────────────────────
if (( WITH_COMPUTER )); then
  say "UI-TARS 1.5 7B for computer control (~16 GB download → 9.4 GB)"
  zsh setup/install_ui_tars.sh
fi
kill $STARTED 2>/dev/null || true

# ── 10. Open WebUI setup: router, modes, model names ───────────────────────────
say "Settings"
if [[ ! -f data/webui/webui.db ]]; then
  cp setup/webui.template.db data/webui/webui.db
fi
"$PY" -I - <<'EOF'
import sqlite3, time
c = sqlite3.connect("data/webui/webui.db")
c.execute("UPDATE function SET content=?, updated_at=? WHERE id='auto_router'",
          (open("router/auto_router.py", encoding="utf-8").read(), int(time.time())))
c.commit()
EOF
[[ -f app/lang.txt ]] || echo $LANG_UI > app/lang.txt
webui/venv/bin/python -I app/set_lang.py "$(cat app/lang.txt)" >/dev/null 2>&1 || true
echo "$LAI" > app/.install_path
ok "Settings"

# ── 11. The Local AI.app ───────────────────────────────────────────────────────
say "Building Local AI.app"
iconutil -c icns app/AppIcon.iconset -o "Local AI.app/Contents/Resources/AppIcon.icns" 2>/dev/null || true
if [[ -x "Local AI.app/Contents/MacOS/LocalAI" ]] && ! (( HAVE_CLT )); then
  ok "prebuilt app (from the installer)"
elif (( HAVE_CLT )); then
  zsh app/build.sh
else
  echo "❌ No prebuilt Local AI.app and no Xcode tools to build it. Use the .dmg installer or run: xcode-select --install"; exit 1
fi
ln -sfn "$LAI/Local AI.app" "$HOME/Desktop/Local AI" 2>/dev/null || true
chflags hidden app bin cache comfyui data models router webui setup env.sh install.sh 2>/dev/null || true

print -P "\n%F{green}✅ Done!%f Open «Local AI» on your Desktop (the first launch takes up to a minute)."
print "   Language: click your name at the bottom left → 🌐 Language."
print "   Telegram bot: the «Telegram» button → «Connect a Telegram bot»."
(( WITH_COMPUTER )) && print "   Computer control: allow Local AI in System Settings → Privacy & Security → Accessibility and Screen Recording."
exit 0
