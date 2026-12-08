"""Мінімальний клієнт ComfyUI для редагування фото FLUX.2 klein (без зовнішніх залежностей, крім Pillow)."""

import io
import json
import os
import random
import time
import urllib.parse
import urllib.request
import uuid

COMFY = os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188")
HERE = os.path.dirname(os.path.abspath(__file__))
# вузли, які заповнюємо в кожному workflow: (image, text, megapixels, steps, seed)
MODELS = {
    "flux2": {"file": "flux2_edit_workflow.json", "image": ("4", "image"), "text": ("7", "text"),
              "mp": ("5", "megapixels"), "steps": ("14", "steps"), "seed": ("16", "noise_seed"), "default_steps": 4},
    "flux3": {"file": "flux3_edit_workflow.json", "image": ("4", "image"), "text": ("7", "text"),
              "mp": ("9", "resolution.megapixels"), "steps": ("10", "steps"), "seed": ("10", "seed"), "default_steps": 8},
}


def _req(path, data=None, headers=None, timeout=30):
    r = urllib.request.Request(COMFY + path, data=data, headers=headers or {})
    with urllib.request.urlopen(r, timeout=timeout) as resp:
        return resp.read()


def is_up():
    try:
        _req("/system_stats", timeout=3)
        return True
    except Exception:
        return False


def _upload(png_bytes):
    name = f"localai_{uuid.uuid4().hex}.png"
    b = uuid.uuid4().hex
    body = (
        f'--{b}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\n'
        "Content-Type: image/png\r\n\r\n"
    ).encode() + png_bytes + f"\r\n--{b}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue\r\n--{b}--\r\n".encode()
    res = json.loads(_req("/upload/image", body, {"Content-Type": f"multipart/form-data; boundary={b}"}))
    return res["name"]


def edit(image_bytes, prompt, megapixels=0.7, steps=None, timeout=1200, model="flux2"):
    """Повертає PNG-байти відредагованого зображення."""
    from PIL import Image

    im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    buf = io.BytesIO()
    im.save(buf, "PNG")
    name = _upload(buf.getvalue())

    m = MODELS[model]
    wf = json.load(open(os.path.join(HERE, m["file"])))
    for key, val in (("image", name), ("text", prompt), ("mp", megapixels),
                     ("steps", steps or m["default_steps"]), ("seed", random.randint(0, 2**48))):
        node, field = m[key]
        wf[node]["inputs"][field] = val

    return _run(wf, timeout)


SIZES = {"square": (832, 832), "portrait": (704, 1024), "landscape": (1024, 704)}


def generate(prompt, shape="square", steps=None, timeout=1500, model="flux2"):
    """Нове зображення з тексту: flux2 (швидко, ~1 хв) або flux3 (якісно, ~5 хв). Повертає PNG-байти."""
    w, h = SIZES.get(shape, SIZES["square"])
    if model == "flux3":
        wf = json.load(open(os.path.join(HERE, "flux3_t2i_workflow.json")))
        wf["4"]["inputs"]["text"] = prompt
        wf["6"]["inputs"]["width"], wf["6"]["inputs"]["height"] = w, h
        wf["7"]["inputs"]["steps"] = steps or 8
        wf["7"]["inputs"]["seed"] = random.randint(0, 2**48)
        return _run(wf, timeout)
    wf = json.load(open(os.path.join(HERE, "flux2_t2i_workflow.json")))
    wf["7"]["inputs"]["text"] = prompt
    for n in ("14", "15"):
        wf[n]["inputs"]["width"], wf[n]["inputs"]["height"] = w, h
    wf["14"]["inputs"]["steps"] = steps or 4
    wf["16"]["inputs"]["noise_seed"] = random.randint(0, 2**48)
    return _run(wf, timeout)


def upscale(image_bytes, factor=2, timeout=900):
    """Збільшення фото Real-ESRGAN (4x, потім зменшення до потрібного множника)."""
    from PIL import Image
    im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    # обмеження, щоб не з'їсти всю пам'ять: результат не більше ~16 Мп
    max_in = (16_000_000 / (factor * factor)) ** 0.5
    if im.width * im.height > max_in * max_in:
        im.thumbnail((int(max_in * im.width / (im.width * im.height) ** 0.5), int(max_in * im.height / (im.width * im.height) ** 0.5)))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    wf = json.load(open(os.path.join(HERE, "upscale_workflow.json")))
    wf["1"]["inputs"]["image"] = _upload(buf.getvalue())
    wf["4"]["inputs"]["scale_by"] = factor / 4.0
    return _run(wf, timeout)


def _run(wf, timeout):
    pid = json.loads(_req("/prompt", json.dumps({"prompt": wf}).encode(), {"Content-Type": "application/json"}))["prompt_id"]

    t0 = time.time()
    while time.time() - t0 < timeout:
        h = json.loads(_req(f"/history/{pid}"))
        if pid in h:
            st = h[pid].get("status", {})
            if st.get("status_str") == "error":
                msgs = [m for m in st.get("messages", []) if m[0] == "execution_error"]
                raise RuntimeError(msgs[-1][1].get("exception_message", "ComfyUI error") if msgs else "ComfyUI error")
            for out in h[pid].get("outputs", {}).values():
                for img in out.get("images", []):
                    q = urllib.parse.urlencode({"filename": img["filename"], "subfolder": img["subfolder"], "type": img["type"]})
                    return _req(f"/view?{q}", timeout=60)
        time.sleep(1.5)
    raise TimeoutError("ComfyUI не встиг згенерувати зображення")


if __name__ == "__main__":
    import sys

    src, prompt, dst = sys.argv[1], sys.argv[2], sys.argv[3]
    model = sys.argv[4] if len(sys.argv) > 4 else "flux2"
    steps = int(sys.argv[5]) if len(sys.argv) > 5 else None
    t = time.time()
    out = edit(open(src, "rb").read(), prompt, model=model, steps=steps)
    open(dst, "wb").write(out)
    print(f"OK {dst} {time.time() - t:.0f}s")
