"""game3dcheck ГРА.py [секунд] — перевірка 3D-гри на Ursina БЕЗ вікна.
Запускає гру (змінна GAMECHECK=1 — гра має пропустити меню), сама «тримає» W/A/S/D і «стріляє» (ліва кнопка/пробіл),
рахує кадри, дивиться, чи щось видно, і ловить помилки. Друкує OK або ПРОБЛЕМА. Знімок — _check3d.png поруч із грою."""
import os, sys, time, runpy, traceback
os.environ["GAMECHECK"] = "1"
if len(sys.argv) < 2:
    print(__doc__); sys.exit(2)
path = os.path.abspath(sys.argv[1]); secs = float(sys.argv[2]) if len(sys.argv) > 2 else 6.0
from panda3d.core import loadPrcFileData
loadPrcFileData("", "window-type offscreen\nwin-size 640 480\naudio-library-name null\nsync-video 0")
st = {"frames": 0, "err": None, "t0": None, "shots": []}

def report():
    f = st["frames"]; dt = time.time() - (st["t0"] or time.time())
    fps = f / dt if dt > 0 else 0
    probs = []
    if st["err"]: probs.append("помилка: " + st["err"])
    if f == 0 and not st["err"]: probs.append("ЖОДНОГО кадру — гра зависає до першого кадру")
    elif fps < 15 and not st["err"]: probs.append(f"дуже повільно ({fps:.0f} FPS)")
    cov = [c for c, _ in st["shots"]]
    if cov and max(cov) < 3: probs.append("екран майже весь одного кольору — нічого не видно (камера? світло? моделі?)")
    if len({h for _, h in st["shots"]}) == 1 and len(st["shots"]) > 2: probs.append("картинка не змінюється, хоча «гравець» рухався")
    print(f"Кадрів: {f} за {dt:.1f} с (≈{fps:.0f} FPS)")
    if cov: print(f"Заповнення: {min(cov)}–{max(cov)}% пікселів відрізняються від фону; знімок: _check3d.png")
    print("ПРОБЛЕМА: " + "; ".join(probs) if probs else "OK: 3D-гра малює кадри, щось видно, реагує на клавіші")
    sys.stdout.flush(); os._exit(1 if probs else 0)

APP = {}

def sample():
    base = APP["app"]
    from panda3d.core import PNMImage
    img = PNMImage()
    if not base.win.getScreenshot(img): return
    w, h = img.getXSize(), img.getYSize()
    bg = img.getXel(0, 0); diff = 0; px = []
    for x in range(0, w, 16):
        for y in range(0, h, 16):
            c = img.getXel(x, y); px.append((round(c[0], 2), round(c[1], 2), round(c[2], 2)))
            if abs(c[0] - bg[0]) + abs(c[1] - bg[1]) + abs(c[2] - bg[2]) > 0.08: diff += 1
    st["shots"].append((diff * 100 // max(1, len(px)), hash(tuple(px))))
    img.write(os.path.join(os.path.dirname(path), "_check3d.png"))

def install(base):
    APP["app"] = base
    import ursina
    from ursina import held_keys
    keys = ["w", "d", "w", "a", "s", "space", "left mouse"]
    def tick(task):
        if st["t0"] is None: st["t0"] = time.time()
        st["frames"] += 1
        k = keys[int(time.time() - st["t0"]) % len(keys)]
        for kk in ("w", "a", "s", "d", "space", "left mouse"): held_keys[kk] = 1 if kk == k else 0
        if st["frames"] % 20 == 0:
            sample()
            try:
                for e in list(ursina.scene.entities):
                    if hasattr(e, "input"): e.input(k)
            except Exception: pass
        if time.time() - st["t0"] > secs: report()
        return task.cont
    base.taskMgr.add(tick, "game3dcheck")

# підміняємо app.run(): спершу ставимо «сторожа», потім запускаємо звичайний цикл гри
from direct.showbase.ShowBase import ShowBase   # Ursina.run() наприкінці викликає ShowBase.run()
_orig_run = ShowBase.run
def run(self, *a, **k):
    install(self); return _orig_run(self, *a, **k)
ShowBase.run = run
sys.argv = [path]
try:
    os.chdir(os.path.dirname(path))
    runpy.run_path(path, run_name="__main__")
except SystemExit:
    pass
except Exception:
    st["err"] = traceback.format_exc().strip().splitlines()[-1]
    print(traceback.format_exc()[-1500:])
report()
