#!/bin/zsh
# UI-TARS-1.5-7B (computer control) → Ollama model «ui-tars:7b» (Q8_0, with vision).
# Current Ollama can't import Qwen2.5-VL from safetensors, so a temporary Ollama 0.12.11 converts it;
# the finished model is moved into ~/Local AI/models and everything temporary is deleted.
set -e
LAI="$HOME/Local AI"; cd "$LAI/cache"
[[ -f "$LAI/models/manifests/registry.ollama.ai/library/ui-tars/7b" ]] && { echo "ui-tars:7b already installed"; exit 0; }
mkdir -p uitars_src ollama_old old_models
"${PY:-python3}" -I - <<'PY'
import json, urllib.request
files = [x["path"] for x in json.load(urllib.request.urlopen("https://huggingface.co/api/models/ByteDance-Seed/UI-TARS-1.5-7B/tree/main"))
         if x["type"] == "file" and not x["path"].endswith((".md", ".gitattributes", ".png", ".jpg"))]
open("uitars_files.txt", "w").write("\n".join(files))
PY
for f in $(cat uitars_files.txt); do
  [[ -s uitars_src/$f ]] || curl -4 -L --fail --retry 5 -C - -o uitars_src/$f "https://huggingface.co/ByteDance-Seed/UI-TARS-1.5-7B/resolve/main/$f"
done
[[ -x ollama_old/ollama ]] || { curl -4 -L --fail -o ollama_old.tgz https://github.com/ollama/ollama/releases/download/v0.12.11/ollama-darwin.tgz
                               tar -xzf ollama_old.tgz -C ollama_old && rm ollama_old.tgz; }
printf 'FROM ./uitars_src\nPARAMETER temperature 0\nPARAMETER num_ctx 8192\n' > Modelfile.uitars
OLLAMA_HOST=127.0.0.1:11436 OLLAMA_MODELS="$PWD/old_models" ollama_old/ollama serve > old_serve.log 2>&1 &
SRV=$!; sleep 4
OLLAMA_HOST=127.0.0.1:11436 ollama_old/ollama create ui-tars:7b -f Modelfile.uitars --quantize q8_0
kill $SRV; sleep 2
"${PY:-python3}" -I - <<'PY'
import json, os, shutil
src, dst = "old_models", os.path.expanduser("~/Local AI/models")
man = src + "/manifests/registry.ollama.ai/library/ui-tars/7b"
m = json.load(open(man))
os.makedirs(dst + "/blobs", exist_ok=True)
for l in [m["config"]] + m["layers"]:
    f = l["digest"].replace(":", "-")
    if not os.path.exists(f"{dst}/blobs/{f}"):
        shutil.move(f"{src}/blobs/{f}", f"{dst}/blobs/{f}")
os.makedirs(dst + "/manifests/registry.ollama.ai/library/ui-tars", exist_ok=True)
shutil.copy(man, dst + "/manifests/registry.ollama.ai/library/ui-tars/7b")
PY
rm -rf old_models ollama_old uitars_src Modelfile.uitars old_serve.log uitars_files.txt
echo "✅ ui-tars:7b ready"
