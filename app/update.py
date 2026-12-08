"""Оновлення Local AI з відкатом.
   update.py --check   — лише показати, що можна оновити (нічого не змінює)
   update.py           — оновити Ollama, Open WebUI, ComfyUI і моделі; при збої — повернути як було
Під час оновлення «замок» мережі Ollama знято (щоб завантажити нове), після — повертається."""

import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request

LAI = os.path.expanduser("~/Local AI")
os.chdir(LAI)
LANG = "en" if os.path.exists("app/lang.txt") and open("app/lang.txt").read().strip() == "en" else "uk"
UV = os.path.join(LAI, "bin/uv/uv")
RB = os.path.join(LAI, "cache/rollback")
MODELS = ["gemma4:12b-mlx", "qwen3.5:9b", "bge-m3:latest"]


def T(uk, en):
    return en if LANG == "en" else uk


def say(msg):
    print(msg, flush=True)


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "LocalAI-updater", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def up(port, path):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3)
        return True
    except Exception:
        return False


# ---------- версії ----------

def ollama_versions():
    cur = re.findall(r"\d+\.\d+\.\d+", run(["bin/ollama/ollama", "-v"]).stdout + run(["bin/ollama/ollama", "-v"]).stderr)
    cur = cur[-1] if cur else "?"
    rel = http_json("https://api.github.com/repos/ollama/ollama/releases/latest")
    latest = rel["tag_name"].lstrip("v")
    asset = next((a["browser_download_url"] for a in rel.get("assets", []) if a["name"] == "ollama-darwin.tgz"), None)
    return cur, latest, asset


def webui_versions():
    cur = run(["webui/venv/bin/python", "-c", "import importlib.metadata as m;print(m.version('open-webui'))"]).stdout.strip()
    latest = http_json("https://pypi.org/pypi/open-webui/json")["info"]["version"]
    return cur, latest


def has_git(repo):
    """ComfyUI з інсталятора (.dmg) лежить без git, а без Xcode CLT /usr/bin/git лише показує вікно встановлення."""
    if not os.path.isdir(os.path.join(repo, ".git")):
        return False
    return subprocess.run(["xcode-select", "-p"], capture_output=True).returncode == 0


def comfy_behind(repo):
    if not has_git(repo):
        return 0
    run(["git", "-C", repo, "fetch", "--depth", "50", "origin"], timeout=120)
    out = run(["git", "-C", repo, "rev-list", "--count", "HEAD..origin/HEAD"]).stdout.strip()
    return int(out) if out.isdigit() else 0


def newer(a, b):
    try:
        return tuple(map(int, b.split("."))) > tuple(map(int, a.split(".")))
    except Exception:
        return a != b


def check():
    say(T("🔎 Перевіряю наявні оновлення…", "🔎 Checking for updates…"))
    res = {}
    try:
        c, l, _ = ollama_versions(); res["Ollama"] = (c, l, newer(c, l))
    except Exception as e:
        res["Ollama"] = ("?", f"error: {e}", False)
    try:
        c, l = webui_versions(); res["Open WebUI"] = (c, l, newer(c, l))
    except Exception as e:
        res["Open WebUI"] = ("?", f"error: {e}", False)
    try:
        n = comfy_behind("comfyui"); res["ComfyUI"] = ("git", T(f"+{n} змін", f"+{n} commits"), n > 0)
    except Exception as e:
        res["ComfyUI"] = ("?", f"error: {e}", False)
    for k, (c, l, n) in res.items():
        say(f"  {'⬆️ ' if n else '✅'} {k}: {c} → {l}" if n else f"  ✅ {k}: {c} " + T("(актуальна)", "(up to date)"))
    return res


# ---------- оновлення з відкатом ----------

def stop_all():
    run(["/bin/zsh", "app/stop.sh"], timeout=60)
    time.sleep(2)


def snapshot():
    say(T("💾 Резервна копія (для відкату)…", "💾 Backup for rollback…"))
    shutil.rmtree(RB, ignore_errors=True)
    os.makedirs(RB)
    run(["sqlite3", "data/webui/webui.db", f".backup '{RB}/webui.db'"])
    shutil.copytree("bin/ollama", f"{RB}/ollama", symlinks=True)
    shutil.copytree("webui/venv", f"{RB}/webui-venv", symlinks=True)
    shutil.copytree("comfyui/venv", f"{RB}/comfyui-venv", symlinks=True)
    for repo, name in (("comfyui", "comfyui"), ("comfyui/custom_nodes/ComfyUI-GGUF", "gguf")):
        open(f"{RB}/{name}.rev", "w").write(run(["git", "-C", repo, "rev-parse", "HEAD"]).stdout.strip() if has_git(repo) else "")


def rollback():
    say(T("↩️ Повертаю попередню версію…", "↩️ Rolling back…"))
    stop_all()
    for src, dst in ((f"{RB}/ollama", "bin/ollama"), (f"{RB}/webui-venv", "webui/venv"), (f"{RB}/comfyui-venv", "comfyui/venv")):
        if os.path.isdir(src):
            shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst, symlinks=True)
    shutil.copy(f"{RB}/webui.db", "data/webui/webui.db")
    for repo, name in (("comfyui", "comfyui"), ("comfyui/custom_nodes/ComfyUI-GGUF", "gguf")):
        rev = open(f"{RB}/{name}.rev").read().strip()
        if rev:
            run(["git", "-C", repo, "checkout", "-q", rev])
    say(T("✅ Відкат завершено — Local AI як був до оновлення.", "✅ Rolled back — Local AI is as before the update."))


def smoke_test():
    say(T("🧪 Перевіряю, що все працює…", "🧪 Testing that everything works…"))
    run(["/bin/zsh", "app/start.sh"], timeout=90)
    for _ in range(90):
        if up(8080, "/health") and up(11434, "/api/version") and up(8188, "/system_stats"):
            break
        time.sleep(2)
    else:
        return False, T("сервіси не запустилися", "services did not start")
    try:
        tok = json.loads(urllib.request.urlopen(urllib.request.Request(
            "http://127.0.0.1:8080/api/v1/auths/signin", json.dumps({"email": "admin@localhost", "password": ""}).encode(),
            {"Content-Type": "application/json"}), timeout=30).read())["token"]
        body = json.dumps({"model": "auto_router.auto", "stream": False,
                           "messages": [{"role": "user", "content": "Скажи одне слово: працює"}]}).encode()
        r = json.loads(urllib.request.urlopen(urllib.request.Request(
            "http://127.0.0.1:8080/api/chat/completions", body,
            {"Content-Type": "application/json", "Authorization": "Bearer " + tok}), timeout=300).read())
        ans = r["choices"][0]["message"]["content"]
        if not ans.strip() or ans.startswith("⚠️"):
            return False, ans[:200]
    except Exception as e:
        return False, f"chat: {e}"
    return True, ans[:80]


def update():
    if up(8080, "/health"):
        say(T("⚠️ Спершу закрийте програму Local AI, потім запустіть оновлення ще раз.",
              "⚠️ Quit Local AI first, then run the update again."))
        return
    res = check()
    if not any(n for _, _, n in res.values()):
        say(T("\nУсе вже актуальне — оновлювати нічого. Перевірю ще моделі…", "\nEverything is up to date. Checking models too…"))
    snapshot()
    env = dict(os.environ, UV_CACHE_DIR=os.path.join(LAI, "cache/uv"))
    try:
        if res["Ollama"][2] and res["Ollama"][1]:
            _, latest, asset = ollama_versions()
            say(T(f"⬇️ Ollama {latest}…", f"⬇️ Ollama {latest}…"))
            tgz = os.path.join(LAI, "cache/ollama-new.tgz")
            urllib.request.urlretrieve(asset, tgz)
            new = os.path.join(LAI, "cache/ollama-new")
            shutil.rmtree(new, ignore_errors=True); os.makedirs(new)
            with tarfile.open(tgz) as t:
                t.extractall(new, filter="data")
            shutil.rmtree("bin/ollama"); shutil.move(new, "bin/ollama"); os.remove(tgz)
        if res["Open WebUI"][2]:
            say(T("⬇️ Open WebUI…", "⬇️ Open WebUI…"))
            r = run([UV, "pip", "install", "--python", "webui/venv/bin/python", "--upgrade", "open-webui"], env=env, timeout=1800)
            if r.returncode:
                raise RuntimeError(r.stderr[-500:])
        if res["ComfyUI"][2]:
            say(T("⬇️ ComfyUI…", "⬇️ ComfyUI…"))
            for repo in ("comfyui", "comfyui/custom_nodes/ComfyUI-GGUF"):
                run(["git", "-C", repo, "pull", "-q", "--ff-only"], timeout=300)
            r = run([UV, "pip", "install", "--python", "comfyui/venv/bin/python", "-r", "comfyui/requirements.txt",
                     "-r", "comfyui/custom_nodes/ComfyUI-GGUF/requirements.txt"], env=env, timeout=1800)
            if r.returncode:
                raise RuntimeError(r.stderr[-500:])
        # моделі Ollama (без «замка», щоб завантажити)
        say(T("⬇️ Перевіряю оновлення моделей…", "⬇️ Checking model updates…"))
        srv = subprocess.Popen(["bin/ollama/ollama", "serve"], env=dict(os.environ, OLLAMA_MODELS=os.path.join(LAI, "models"),
                               OLLAMA_NO_CLOUD="1"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(4)
        for m in MODELS:
            run(["bin/ollama/ollama", "pull", m], timeout=3600)
        srv.terminate(); srv.wait(timeout=30)
        shutil.rmtree(os.path.join(LAI, "cache/uv"), ignore_errors=True)
    except Exception as e:
        say(T(f"❌ Помилка оновлення: {e}", f"❌ Update error: {e}"))
        rollback(); return
    ok, info = smoke_test()
    if not ok:
        say(T(f"❌ Після оновлення щось не працює ({info}).", f"❌ Something broke after the update ({info})."))
        rollback()
    else:
        say(T(f"✅ Оновлення успішне. Тест: «{info}»", f"✅ Update successful. Test: “{info}”"))
        shutil.rmtree(RB, ignore_errors=True)
    stop_all()
    say(T("\nГотово. Можна відкривати Local AI.", "\nDone. You can open Local AI now."))


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        update()
