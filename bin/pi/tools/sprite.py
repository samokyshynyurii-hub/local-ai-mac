"""Малює СПРАЙТ для гри (персонаж, ворог, предмет, зброя) через локальний FLUX і прибирає фон → прозорий PNG.
Використання (з папки проєкту):  sprite "green alien soldier with a rifle" base_game/sprites/enemy1.png [--size 128] [--quality]
Опис — АНГЛІЙСЬКОЮ, один об'єкт. ~1,5–2 хв. Результат: квадратний PNG size×size з прозорим тлом, об'єкт по центру,
низ об'єкта — внизу картинки (зручно ставити на підлогу). Оригінал без обробки — поруч, *_full.png.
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

SUFFIX = (", single object, centered, full body visible, isolated on a plain flat light grey background, "
          "no shadow on the ground, no text, no frame, video game sprite, front view, clean edges")
PY = os.path.join(LAI, "comfyui", "venv", "bin", "python")
CACHE = os.path.join(LAI, "bin", "pi", "cache")


def post(url, data, timeout=30):
    r = urllib.request.Request(url, json.dumps(data).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(r, timeout=timeout).read()


POST = r'''
import sys
from PIL import Image
src, dst, size = sys.argv[1], sys.argv[2], int(sys.argv[3])
im = Image.open(src).convert("RGBA")
a = im.split()[3].point(lambda v: 0 if v < 40 else v)   # прибрати напівпрозорий «пил» навколо
im.putalpha(a)
box = a.getbbox() or (0, 0, im.width, im.height)
im = im.crop(box)
k = size / max(im.width, im.height)
im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
out.paste(im, ((size - im.width) // 2, size - im.height), im)
out.save(dst)
'''


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    size = 128
    if "--size" in sys.argv:
        size = int(sys.argv[sys.argv.index("--size") + 1])
        a = [x for x in a if x != str(size)]
    if len(a) < 2:
        print(__doc__)
        sys.exit(2)
    prompt, out = a[0], a[1]
    model = "flux3" if "--quality" in sys.argv else "flux2"
    if not out.lower().endswith(".png"):
        out += ".png"
    if os.path.dirname(out):
        os.makedirs(os.path.dirname(out), exist_ok=True)
    if not cc.is_up():
        print("ПОМИЛКА: ComfyUI (FLUX) не запущений — відкрийте програму Local AI")
        sys.exit(1)
    try:  # FLUX і мовна модель разом не влазять у 16 ГБ — мовна модель завантажиться знову сама
        ps = json.loads(urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=5).read())
        for m in ps.get("models", []):
            post("http://127.0.0.1:11434/api/generate", {"model": m["name"], "keep_alive": 0})
        time.sleep(3)
    except Exception:
        pass
    t0 = time.time()
    try:
        png = cc.generate(prompt.strip() + SUFFIX, shape="square", model=model)
    finally:
        try:
            post(cc.COMFY + "/free", {"unload_models": True, "free_memory": True})
        except Exception:
            pass
    full = out[:-4] + "_full.png"
    nobg = out[:-4] + "_nobg.png"
    open(full, "wb").write(png)
    env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HOME=os.path.join(CACHE, "hf"),
               TORCH_HOME=os.path.join(CACHE, "torch"), XDG_CACHE_HOME=CACHE, MPLCONFIGDIR=os.path.join(CACHE, "mpl"),
               PYTHONPYCACHEPREFIX=os.path.join(CACHE, "pycache"))
    r = subprocess.run([PY, os.path.join(LAI, "router", "rmbg.py"), full, nobg], capture_output=True, text=True,
                       timeout=300, env=env)
    if r.returncode != 0 or not os.path.exists(nobg):
        print("ПОМИЛКА видалення фону:", (r.stderr or r.stdout)[-600:])
        sys.exit(1)
    r = subprocess.run([PY, "-c", POST, nobg, out, str(size)], capture_output=True, text=True, timeout=60, env=env)
    os.remove(nobg)
    if r.returncode != 0:
        print("ПОМИЛКА обробки:", r.stderr[-400:])
        sys.exit(1)
    sec = time.time() - t0
    print(f"OK: {out} ({size}x{size}, прозоре тло), оригінал: {full}, {sec:.0f} с")
    try:  # показати в Local AI: чат «🎨 Спрайти: <проєкт>» у «🛠 Фонова робота» + статистика
        import bg_chat
        absout = os.path.abspath(out)
        root = os.path.join(LAI, "File", "Projects") + os.sep
        project = absout[len(root):].split(os.sep)[0] if absout.startswith(root) else os.path.basename(os.getcwd())
        rel = os.path.relpath(absout, root) if absout.startswith(root) else out
        bg_chat.log(f"🎨 Спрайти: {project}", "Намалюй спрайт: " + prompt.strip(),
                    f"Готово за {sec:.0f} с ({'FLUX.3' if model == 'flux3' else 'FLUX.2'} + прибрано фон) → `{rel}` ({size}×{size})",
                    images=[absout], model="🎨 FLUX (спрайти)", stats=("image_gen", f"sprite/{model}", round(sec), 1))
    except Exception as e:
        print(f"(не вдалося показати в чатах Local AI: {e})")


if __name__ == "__main__":
    main()
