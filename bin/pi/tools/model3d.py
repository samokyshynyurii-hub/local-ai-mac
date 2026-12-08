"""Робить 3D-МОДЕЛЬ (.glb) для гри: опис → FLUX малює предмет → прибирається фон → Hunyuan3D будує 3D-форму.
Використання (з папки проєкту):
  model3d "low poly treasure chest, wooden, front view" base_game/models/chest.glb
  model3d --image base_game/sprites/enemy1.png base_game/models/enemy1.glb      (з готової картинки)
Опис — АНГЛІЙСЬКОЮ, ОДИН предмет/персонаж повністю в кадрі. ~3–6 хв. Модель — лише ФОРМА (сіра, без текстури):
в Ursina задай колір або текстуру сам: Entity(model=load_model(...)...).
"""
import json, os, random, subprocess, sys, time, urllib.parse, urllib.request, uuid

LAI = os.path.expanduser("~/Local AI")
sys.path.insert(0, os.path.join(LAI, "router"))
import comfy_client as cc  # noqa: E402

PY = os.path.join(LAI, "comfyui", "venv", "bin", "python")
CACHE = os.path.join(LAI, "bin", "pi", "cache")
SUFFIX = (", single object, whole object visible, centered, isolated on plain white background, "
          "3/4 front view, simple clear shapes, no shadow, no text")


def post(url, data, timeout=30):
    r = urllib.request.Request(url, json.dumps(data).encode(), {"Content-Type": "application/json"})
    return urllib.request.urlopen(r, timeout=timeout).read()


def free_ollama():
    try:  # FLUX/Hunyuan і мовна модель разом не влазять у 16 ГБ — мовна завантажиться знову сама
        ps = json.loads(urllib.request.urlopen("http://127.0.0.1:11434/api/ps", timeout=5).read())
        for m in ps.get("models", []):
            post("http://127.0.0.1:11434/api/generate", {"model": m["name"], "keep_alive": 0})
        time.sleep(3)
    except Exception:
        pass


def free_comfy():
    try:
        post(cc.COMFY + "/free", {"unload_models": True, "free_memory": True})
    except Exception:
        pass


def main():
    args = sys.argv[1:]
    image = None
    if "--image" in args:
        i = args.index("--image"); image = args[i + 1]; del args[i:i + 2]
    if (image and len(args) < 1) or (not image and len(args) < 2):
        print(__doc__); sys.exit(2)
    out = args[-1]
    prompt = None if image else args[0]
    if not out.lower().endswith(".glb"):
        out += ".glb"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    if not cc.is_up():
        print("ПОМИЛКА: ComfyUI не запущений — відкрийте програму Local AI"); sys.exit(1)
    free_ollama()
    t0 = time.time()
    base = out[:-4]
    if not image:
        png = cc.generate(prompt.strip() + SUFFIX, shape="square", model="flux2")
        image = base + "_ref.png"
        open(image, "wb").write(png)
        free_comfy()
    # прибрати фон (Hunyuan3D краще працює з предметом на чистому тлі)
    env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HOME=os.path.join(CACHE, "hf"),
               TORCH_HOME=os.path.join(CACHE, "torch"), XDG_CACHE_HOME=CACHE, PYTHONPYCACHEPREFIX=os.path.join(CACHE, "pycache"))
    nobg = base + "_nobg.png"
    r = subprocess.run([PY, os.path.join(LAI, "router", "rmbg.py"), image, nobg], capture_output=True, text=True, timeout=300, env=env)
    src = nobg if r.returncode == 0 and os.path.exists(nobg) else image
    # білий фон замість прозорого
    subprocess.run([PY, "-c", "import sys\nfrom PIL import Image\nim=Image.open(sys.argv[1]).convert('RGBA')\n"
                    "bg=Image.new('RGBA',im.size,(255,255,255,255)); bg.alpha_composite(im); bg.convert('RGB').save(sys.argv[2])",
                    src, base + "_in.png"], check=True, env=env, timeout=60)
    wf = json.load(open(os.path.join(LAI, "router", "hunyuan3d_workflow.json")))
    wf["2"]["inputs"]["image"] = cc._upload(open(base + "_in.png", "rb").read())
    wf["7"]["inputs"]["seed"] = random.randint(0, 2**31)
    wf["10"]["inputs"]["filename_prefix"] = "localai3d/" + uuid.uuid4().hex[:8]
    pid = json.loads(post(cc.COMFY + "/prompt", {"prompt": wf}))["prompt_id"]
    glb = None
    try:
        while time.time() - t0 < 1500:
            h = json.loads(urllib.request.urlopen(f"{cc.COMFY}/history/{pid}", timeout=30).read())
            if pid in h:
                stt = h[pid].get("status", {})
                if stt.get("status_str") == "error":
                    msgs = [m for m in stt.get("messages", []) if m[0] == "execution_error"]
                    raise RuntimeError(msgs[-1][1].get("exception_message", "ComfyUI error") if msgs else "ComfyUI error")
                for node in h[pid].get("outputs", {}).values():
                    for lst in node.values():
                        for it in (lst if isinstance(lst, list) else []):
                            if isinstance(it, dict) and str(it.get("filename", "")).endswith(".glb"):
                                glb = it
                if glb or stt.get("completed"):
                    break
            time.sleep(2)
    finally:
        free_comfy()
    if not glb:
        print("ПОМИЛКА: Hunyuan3D не повернув модель"); sys.exit(1)
    q = urllib.parse.urlencode({"filename": glb["filename"], "subfolder": glb.get("subfolder", ""), "type": glb.get("type", "output")})
    data = urllib.request.urlopen(f"{cc.COMFY}/view?{q}", timeout=120).read()
    open(out, "wb").write(data)
    for f in (nobg, base + "_in.png"):
        try: os.remove(f)
        except Exception: pass
    sec = time.time() - t0
    print(f"OK: {out} ({len(data) // 1024} КБ), картинка-основа: {image}, {sec:.0f} с")
    try:
        import bg_chat
        root = os.path.join(LAI, "File", "Projects") + os.sep
        absout = os.path.abspath(out)
        project = absout[len(root):].split(os.sep)[0] if absout.startswith(root) else os.path.basename(os.getcwd())
        bg_chat.log(f"🧊 3D-моделі: {project}", "Зроби 3D-модель: " + (prompt or os.path.basename(image)),
                    f"Готово за {sec:.0f} с (FLUX → Hunyuan3D) → `{os.path.relpath(absout, root) if absout.startswith(root) else out}`",
                    images=[image], model="🧊 Hunyuan3D", stats=("image_gen", "model3d/hunyuan3d", round(sec), 1))
    except Exception as e:
        print(f"(не вдалося показати в чатах Local AI: {e})")


if __name__ == "__main__":
    main()
