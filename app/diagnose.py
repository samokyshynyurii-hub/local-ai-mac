"""Діагностика Local AI: перевіряє все й виправляє типові збої. Пише app/diagnose.html.
   python diagnose.py [--fix]"""

import glob
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

LAI = os.path.expanduser("~/Local AI")
OUT = os.path.join(LAI, "app", "diagnose.html")
LANG = "en" if (open(os.path.join(LAI, "app", "lang.txt")).read().strip() == "en"
               if os.path.exists(os.path.join(LAI, "app", "lang.txt")) else False) else "uk"


def T(uk, en):
    return en if LANG == "en" else uk


def get(url, timeout=3, data=None):
    try:
        req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception:
        return None


def services():
    return {
        "Ollama": get("http://127.0.0.1:11434/api/version") is not None,
        "Open WebUI": get("http://127.0.0.1:8080/health") is not None,
        "ComfyUI": get("http://127.0.0.1:8188/system_stats") is not None,
    }


def mem():
    free = None
    try:
        out = subprocess.run(["memory_pressure"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"free percentage:\s*(\d+)%", out)
        free = int(m.group(1)) if m else None
    except Exception:
        pass
    swap = None
    try:
        out = subprocess.run(["sysctl", "vm.swapusage"], capture_output=True, text=True).stdout
        m = re.search(r"used = ([\d.]+)M", out)
        swap = float(m.group(1)) / 1024 if m else None
    except Exception:
        pass
    return free, swap


def recent_errors(path, minutes=30):
    if not os.path.exists(path):
        return []
    lines = [re.sub(r"\x1b\[[0-9;]*m", "", l) for l in open(path, errors="ignore").read().splitlines()[-3000:]]
    # ComfyUI пише без часу: рахуємо лише помилки після останнього успішного виконання
    if path.endswith("comfyui.log"):
        idx = max((i for i, l in enumerate(lines) if "Prompt executed" in l), default=-1)
        lines = lines[idx + 1:]
    errs = [l for l in lines if re.search(r"\b(ERROR|Traceback|panic|out of memory|OutOfMemory)\b", l)]
    cutoff = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - minutes * 60))
    recent = []
    for l in errs:
        m = re.search(r"(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2})", l)
        if not m or m.group(1).replace("T", " ") >= cutoff:
            recent.append(l[:220])
    return recent[-5:]


def main(fix):
    checks, actions = [], []  # (ok: True/False/None, name, detail)

    sv = services()
    if fix and not all(sv.values()):
        subprocess.run(["/bin/zsh", os.path.join(LAI, "app", "start.sh")], timeout=60)
        for _ in range(45):
            time.sleep(2)
            sv = services()
            if all(sv.values()):
                break
        actions.append(T("Запущено сервіси, які не працювали", "Started services that were down"))
    for name, ok in sv.items():
        checks.append((ok, name, T("працює", "running") if ok else T("не відповідає", "not responding")))

    # моделі
    tags = get("http://127.0.0.1:11434/api/tags")
    have = [m["name"] for m in json.loads(tags)["models"]] if tags else []
    for m in ("gemma4:12b-mlx", "qwen3.5:9b", "bge-m3:latest"):
        checks.append((m in have if tags else None, T("Модель ", "Model ") + m,
                       T("на місці", "present") if m in have else T("не знайдено", "missing")))
    files = {
        "FLUX.2 klein": "comfyui/models/diffusion_models/flux-2-klein-4b-Q8_0.gguf",
        "FLUX.3 klein": "comfyui/models/diffusion_models/flux-3-image-klein-Q6_K.gguf",
        T("Енкодер FLUX.2", "FLUX.2 encoder"): "comfyui/models/text_encoders/qwen_3_4b.safetensors",
        T("Енкодер FLUX.3", "FLUX.3 encoder"): "comfyui/models/text_encoders/qwen3vl_4b.safetensors",
        "BiRefNet": "comfyui/models/birefnet/model.safetensors",
        "Real-ESRGAN": "comfyui/models/upscale_models/RealESRGAN_x4plus.pth",
    }
    for name, rel in files.items():
        ok = os.path.exists(os.path.join(LAI, rel))
        checks.append((ok, name, T("на місці", "present") if ok else T("файл відсутній", "file missing")))
    wh = glob.glob(os.path.join(LAI, "data/webui/cache/whisper/models/*large-v3-turbo*"))
    checks.append((bool(wh), "Whisper large-v3-turbo", T("на місці", "present") if wh else T("не знайдено", "missing")))

    # пам'ять
    free, swap = mem()
    if fix and free is not None and free < 15:
        ps = get("http://127.0.0.1:11434/api/ps")
        for m in (json.loads(ps)["models"] if ps else []):
            get("http://127.0.0.1:11434/api/generate", 10, {"model": m["name"], "keep_alive": 0})
        get("http://127.0.0.1:8188/free", 5, {"unload_models": True, "free_memory": True})
        time.sleep(3)
        actions.append(T("Звільнено пам'ять (вивантажено моделі)", "Freed memory (unloaded models)"))
        free, swap = mem()
    if free is not None:
        checks.append((free >= 15, T("Вільна пам'ять", "Free memory"), f"{free}%" + (T(" — мало, закрийте важкі програми", " — low, close heavy apps") if free < 15 else "")))
    if swap is not None:
        sw_ok = True if swap < 4 else (None if (free or 0) >= 25 else False)  # своп страшний лише коли пам'яті бракує
        checks.append((sw_ok, T("Своп (пам'ять на диску)", "Swap (memory on disk)"), f"{swap:.1f} GB" +
                       (T(" — після важких задач, не страшно", " — left from heavy tasks, harmless") if sw_ok is None else "")))
    disk = shutil.disk_usage(os.path.expanduser("~")).free / 1e9
    checks.append((disk > 15, T("Вільне місце на диску", "Free disk space"), f"{disk:.0f} GB"))

    # приватність
    cfg = ""
    logp = os.path.join(LAI, "data", "ollama.log")
    if os.path.exists(logp):
        for l in open(logp, errors="ignore").read().splitlines()[::-1]:
            if "server config" in l:
                cfg = l
                break
    locked = "HTTPS_PROXY:http://127.0.0.1:9" in cfg and "OLLAMA_NO_CLOUD:true" in cfg
    checks.append((locked if cfg else None, T("Замок мережі Ollama", "Ollama network lock"),
                   T("увімкнено — нічого не йде в інтернет", "on — nothing goes online") if locked else T("вимкнено", "off")))

    # копії
    bks = sorted(glob.glob(os.path.join(LAI, "data/backups/webui-*.db")))
    last = os.path.basename(bks[-1])[6:16] if bks else None
    checks.append((bool(bks), T("Резервні копії чатів", "Chat backups"),
                   (T("остання: ", "latest: ") + last + f" ({len(bks)})") if bks else T("ще немає", "none yet")))

    # помилки
    errs = []
    for f in ("webui.log", "comfyui.log", "ollama.log"):
        errs += [f"{f}: {e}" for e in recent_errors(os.path.join(LAI, "data", f))]
    checks.append((not errs, T("Помилки за 30 хв", "Errors in last 30 min"), T("немає", "none") if not errs else str(len(errs))))

    bad = sum(1 for c in checks if c[0] is False)
    write(checks, actions, errs, bad)
    print(f"bad={bad}")


def write(checks, actions, errs, bad):
    icon = {True: "✅", False: "❌", None: "⚪"}
    rows = "".join(f"<tr><td>{icon[ok]}</td><td>{html.escape(n)}</td><td>{html.escape(d)}</td></tr>" for ok, n, d in checks)
    act = "".join(f"<li>🔧 {html.escape(a)}</li>" for a in actions)
    er = "".join(f"<li><code>{html.escape(e)}</code></li>" for e in errs)
    head = (T("Усе працює ✅", "Everything works ✅") if bad == 0 else
            T(f"Знайдено проблем: {bad}", f"Problems found: {bad}"))
    hint = T("Якщо проблема лишилась — закрийте Local AI і відкрийте знову, потім ще раз натисніть «Діагностика».",
             "If a problem remains, quit and reopen Local AI, then press “Diagnostics” again.")
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>Local AI — {T('Діагностика','Diagnostics')}</title><style>
:root{{--bg:#f7f7f8;--card:#fff;--text:#1d1d1f;--muted:#6e6e73;--line:#e5e5ea}}
@media (prefers-color-scheme:dark){{:root{{--bg:#161618;--card:#1f1f22;--text:#ededef;--muted:#9b9ba1;--line:#2e2e33}}}}
body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 -apple-system,sans-serif}}.w{{max-width:760px;margin:0 auto;padding:24px 16px}}
h1{{font-size:24px;margin:0 0 4px}}.m{{color:var(--muted);margin-bottom:16px}}
.c{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:6px 0;margin-bottom:16px}}
table{{width:100%;border-collapse:collapse}}td{{padding:8px 14px;border-bottom:1px solid var(--line)}}tr:last-child td{{border:0}}
td:first-child{{width:28px}}td:last-child{{color:var(--muted)}}code{{font-size:12px;word-break:break-all}}ul{{margin:8px 0}}
</style></head><body><div class="w"><h1>{head}</h1><div class="m">{time.strftime('%Y-%m-%d %H:%M:%S')}</div>
{f'<div class="c"><ul>{act}</ul></div>' if act else ''}
<div class="c"><table>{rows}</table></div>
{f'<h3>{T("Останні помилки","Recent errors")}</h3><div class="c"><ul>{er}</ul></div>' if er else ''}
<p class="m">{hint}</p></div></body></html>"""
    open(OUT, "w").write(page)


if __name__ == "__main__":
    main("--fix" in sys.argv)
