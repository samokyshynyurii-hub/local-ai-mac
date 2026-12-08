"""Малює текстуру для гри через локальний FLUX (ComfyUI) і кладе PNG у вказаний файл.
Використання (з папки проєкту):  texture "brick wall, red bricks, grey mortar" textures/brick.png [--size 128] [--quality]
Опис — АНГЛІЙСЬКОЮ. ~1–2 хв (перший раз довше), з --quality (FLUX.3) ~3–5 хв.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request

LAI = os.path.expanduser("~/Local AI")
sys.path.insert(0, os.path.join(LAI, "router"))
import comfy_client as cc  # noqa: E402

SUFFIX = (", seamless tileable texture, flat orthographic front view, fills the whole frame edge to edge, "
          "even flat lighting, no shadows, no perspective, no objects in front, no text, no border, video game texture")


def post(url, data, timeout=30):
    r = urllib.request.Request(url, json.dumps(data).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(r, timeout=timeout).read()


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if len(a) < 2:
        print(__doc__)
        sys.exit(2)
    prompt, out = a[0], a[1]
    size = 128
    if "--size" in sys.argv:
        size = int(sys.argv[sys.argv.index("--size") + 1])
        a = [x for x in a if x != str(size)]
    model = "flux3" if "--quality" in sys.argv else "flux2"
    if not out.lower().endswith(".png"):
        out += ".png"
    if os.path.dirname(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
    if not cc.is_up():
        print("ПОМИЛКА: ComfyUI (FLUX) не запущений — відкрийте програму Local AI")
        sys.exit(1)
    # звільняємо пам'ять від мовних моделей: FLUX і Qwen разом у 16 ГБ не вміщаються (Qwen завантажиться знову сам)
    try:
        ps = json.loads(urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=5).read())
        for m in ps.get("models", []):
            post("http://127.0.0.1:11434/api/generate", {"model": m["name"], "keep_alive": 0})
        time.sleep(3)
    except Exception:
        pass
    t0 = time.time()
    png = cc.generate(prompt.strip() + SUFFIX, shape="square", model=model)
    full = out[:-4] + "_full.png"
    open(full, "wb").write(png)
    subprocess.run(["/usr/bin/sips", "-z", str(size), str(size), full, "--out", out],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:  # прибираємо FLUX з пам'яті, щоб мовна модель знову влізла
        post(cc.COMFY + "/free", {"unload_models": True, "free_memory": True})
    except Exception:
        pass
    sec = time.time() - t0
    print(f"OK: {out} ({size}x{size}), оригінал 832x832: {full}, {sec:.0f} с")
    try:  # показати в Local AI: чат «🎨 Текстури: <проєкт>» у папці «🛠 Фонова робота» + рядок у статистиці
        import bg_chat
        absout = os.path.abspath(out)
        proj_root = os.path.join(LAI, "File", "Projects") + os.sep
        project = absout[len(proj_root):].split(os.sep)[0] if absout.startswith(proj_root) else os.path.basename(os.getcwd())
        rel = os.path.relpath(absout, proj_root) if absout.startswith(proj_root) else out
        bg_chat.log(f"🎨 Текстури: {project}", "Намалюй текстуру: " + prompt.strip(),
                    f"Готово за {sec:.0f} с ({'FLUX.3' if model == 'flux3' else 'FLUX.2'}) → `{rel}` ({size}×{size})",
                    images=[full], model="🎨 FLUX (текстури)",
                    stats=("image_gen", f"texture/{model}", round(sec), 1))
    except Exception as e:
        print(f"(не вдалося показати в чатах Local AI: {e})")


if __name__ == "__main__":
    main()
