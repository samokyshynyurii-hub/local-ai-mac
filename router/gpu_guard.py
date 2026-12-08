"""Черга для «важких» моделей: FLUX (ComfyUI, до 13 ГБ) і моделі Ollama (7–10 ГБ) разом не влазять у 16 ГБ.

Правила:
  • поки ComfyUI малює — ніхто не завантажує моделі Ollama (чекають, поки домалює);
  • поки працює Pi — FLUX чекає, поки Pi закінчить (прапорець cache/pi_running);
  • під час малювання «сторож» вивантажує все, що встигло завантажитись в Ollama в обхід черги.
Тільки стандартна бібліотека — модуль імпортують і роутер, і Telegram-бот.
"""

import json
import os
import time
import urllib.request

COMFY = os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188")
OLLAMA = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
PI_FLAG = os.path.expanduser("~/Local AI/cache/pi_running")
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # localhost — без проксі


def _get(url, data=None, timeout=5):
    r = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                               headers={"Content-Type": "application/json"})
    with _opener.open(r, timeout=timeout) as resp:
        return resp.read()


def comfy_busy():
    """True, якщо ComfyUI зараз щось малює або має чергу."""
    try:
        q = json.loads(_get(COMFY + "/queue", timeout=5))
        return bool(q.get("queue_running") or q.get("queue_pending"))
    except Exception:
        return False


def ollama_models():
    try:
        return [m["name"] for m in json.loads(_get(OLLAMA + "/api/ps", timeout=5)).get("models", [])]
    except Exception:
        return []


def unload_ollama():
    """Попросити Ollama вивантажити всі моделі (не чекаючи)."""
    names = ollama_models()
    for n in names:
        try:
            _get(OLLAMA + "/api/generate", {"model": n, "keep_alive": 0}, timeout=60)
        except Exception:
            pass
    return names


def free_ollama(max_wait=60):
    """Вивантажити всі моделі Ollama і дочекатися, поки пам'ять реально звільниться."""
    t0 = time.time()
    while time.time() - t0 < max_wait:
        if not unload_ollama():
            time.sleep(2)  # macOS ще кілька секунд повертає пам'ять
            return True
        time.sleep(2)
    return False


def pi_running():
    try:
        with open(PI_FLAG) as f:
            pid = int(f.read().split()[0])
        os.kill(pid, 0)  # процес ще живий?
        return True
    except Exception:
        return False


def set_pi_running(pid):
    os.makedirs(os.path.dirname(PI_FLAG), exist_ok=True)
    with open(PI_FLAG, "w") as f:
        f.write(f"{pid} {int(time.time())}")


def clear_pi_running():
    try:
        os.remove(PI_FLAG)
    except Exception:
        pass


def wait_until(cond_busy, max_wait=900, on_wait=None, step=3):
    """Чекати, поки cond_busy() не стане False. on_wait(сек) викликається під час очікування."""
    t0 = time.time()
    while cond_busy() and time.time() - t0 < max_wait:
        if on_wait:
            on_wait(time.time() - t0)
        time.sleep(step)
    return time.time() - t0


def free_comfy():
    """Вивантажити моделі FLUX з пам'яті ComfyUI."""
    try:
        _get(COMFY + "/free", {"unload_models": True, "free_memory": True}, timeout=15)
        time.sleep(3)
    except Exception:
        pass
