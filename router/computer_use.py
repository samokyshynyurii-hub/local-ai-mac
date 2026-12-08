"""Керування комп'ютером: UI-TARS-1.5 7B (Ollama) бачить скріншот і керує мишкою/клавіатурою (pyautogui).

Цикл: скріншот -> модель повертає Thought + Action -> виконуємо -> новий скріншот ... до finished().
Зупинка: кнопка Stop у чаті або різко відвести мишку в лівий верхній кут екрана (pyautogui FAILSAFE).
"""

import base64
import ctypes
import io
import json
import math
import os
import re
import subprocess
import tempfile
import time
import urllib.request

MODEL = "ui-tars:7b"
OLLAMA = "http://127.0.0.1:11434"
MAX_PIXELS = 28 * 28 * 1280  # межа Ollama для qwen2.5-vl: так картинка не буде перемасштабована вдруге
KEEP_IMAGES = 3              # скільки останніх скріншотів тримати в контексті (16 ГБ RAM)
APP_PATH = os.path.expanduser("~/Local AI/Local AI.app")

PROMPT = r"""You are a GUI agent. You are given a task and your action history, with screenshots. You need to perform the next action to complete the task. The computer is a Mac (macOS): use "cmd" instead of "ctrl" for shortcuts, Spotlight is "cmd space".

## Output Format
```
Thought: ...
Action: ...
```

## Action Space

click(start_box='<|box_start|>(x1,y1)<|box_end|>')
left_double(start_box='<|box_start|>(x1,y1)<|box_end|>')
right_single(start_box='<|box_start|>(x1,y1)<|box_end|>')
drag(start_box='<|box_start|>(x1,y1)<|box_end|>', end_box='<|box_start|>(x3,y3)<|box_end|>')
hotkey(key='')
type(content='') #If you want to submit your input, use "\n" at the end of `content`.
scroll(start_box='<|box_start|>(x1,y1)<|box_end|>', direction='down or up or right or left')
wait() #Sleep for 5s and take a screenshot to check for any changes.
finished(content='xxx') # Use escape characters \\', \\", and \\n in content part to ensure we can parse the content in normal python string format.


## Note
- Use English in `Thought` part.
- Write a small plan and finally summarize your next action (with its target element) in one sentence in `Thought` part.
- When the task is done, use finished() and put the answer or a short report in content.

## User Instruction
"""

KEYMAP = {"ctrl": "command", "control": "command", "cmd": "command", "command": "command", "win": "command",
          "meta": "command", "super": "command", "alt": "option", "option": "option", "opt": "option",
          "shift": "shift", "enter": "enter", "return": "enter", "esc": "esc", "escape": "esc", "space": "space",
          "tab": "tab", "backspace": "backspace", "delete": "delete", "del": "delete", "up": "up", "down": "down",
          "left": "left", "right": "right", "arrowup": "up", "arrowdown": "down", "arrowleft": "left",
          "arrowright": "right", "pageup": "pageup", "pagedown": "pagedown", "home": "home", "end": "end"}


# ---------- дозволи macOS ----------

def permissions():
    """(accessibility_ok, screen_ok) для процесу, що запустив Local AI."""
    try:
        ax = bool(ctypes.cdll.LoadLibrary(
            "/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices").AXIsProcessTrusted())
    except Exception:
        ax = True
    try:
        cg = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        scr = bool(cg.CGPreflightScreenCaptureAccess())
        if not scr:
            cg.CGRequestScreenCaptureAccess()  # показує системний запит
    except Exception:
        scr = True
    return ax, scr


def open_privacy(pane):
    subprocess.run(["open", f"x-apple.systempreferences:com.apple.preference.security?{pane}"])


# ---------- екран ----------

def smart_resize(h, w, factor=28, max_pixels=MAX_PIXELS, min_pixels=56 * 56):
    hb, wb = max(factor, round(h / factor) * factor), max(factor, round(w / factor) * factor)
    if hb * wb > max_pixels:
        beta = math.sqrt(h * w / max_pixels)
        hb, wb = math.floor(h / beta / factor) * factor, math.floor(w / beta / factor) * factor
    elif hb * wb < min_pixels:
        beta = math.sqrt(min_pixels / (h * w))
        hb, wb = math.ceil(h * beta / factor) * factor, math.ceil(w * beta / factor) * factor
    return hb, wb


def screenshot():
    """-> (jpeg_b64, (w_img, h_img), (w_screen, h_screen)) — у логічних точках екрана."""
    import pyautogui
    from PIL import Image
    sw, sh = pyautogui.size()
    fd, path = tempfile.mkstemp(suffix=".png")
    os.close(fd)
    try:
        subprocess.run(["screencapture", "-x", "-C", "-m", path], check=True, timeout=20)
        im = Image.open(path).convert("RGB")
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    h, w = smart_resize(sh, sw)
    im = im.resize((w, h), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode(), (w, h), (sw, sh)


def front_app():
    try:
        asn = subprocess.run(["lsappinfo", "front"], capture_output=True, text=True, timeout=5).stdout.strip()
        out = subprocess.run(["lsappinfo", "info", "-only", "name", asn], capture_output=True, text=True, timeout=5).stdout
        m = re.search(r'"LSDisplayName"="([^"]*)"', out) or re.search(r'^"([^"]*)"', out.strip())
        return m.group(1) if m else ""
    except Exception:
        return ""


def hide_local_ai():
    """Ховаємо вікно Local AI, щоб модель бачила робочий стіл, а не власний чат."""
    import pyautogui
    if "local ai" in front_app().lower():
        pyautogui.hotkey("command", "h")
        time.sleep(0.8)


def show_local_ai():
    subprocess.run(["open", APP_PATH])


# ---------- модель ----------

def ask_model(task, history):
    """history: [{'image': b64|None, 'response': str|None}] — останній елемент без response."""
    msgs = [{"role": "user", "content": PROMPT + task}]
    n = len(history)
    for i, h in enumerate(history):
        m = {"role": "user", "content": ""}
        if h.get("image") and i >= n - KEEP_IMAGES:
            m["images"] = [h["image"]]
        else:
            m["content"] = "(older screenshot omitted)"
        msgs.append(m)
        if h.get("response"):
            msgs.append({"role": "assistant", "content": h["response"]})
    data = {"model": MODEL, "stream": False, "keep_alive": "10m", "messages": msgs,
            "options": {"temperature": 0.0, "num_ctx": 8192, "num_predict": 400}}
    req = urllib.request.Request(OLLAMA + "/api/chat", json.dumps(data).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        res = json.loads(r.read())
    return res["message"]["content"].strip(), res


def unload():
    try:
        req = urllib.request.Request(OLLAMA + "/api/generate", json.dumps({"model": MODEL, "keep_alive": 0}).encode(),
                                     {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=30).read()
    except Exception:
        pass


# ---------- розбір і виконання дій ----------

def parse(resp):
    thought = ""
    m = re.search(r"Thought:(.*?)(?:\nAction:|$)", resp, re.S)
    if m:
        thought = m.group(1).strip()
    m = re.search(r"Action:\s*(.*)", resp, re.S)
    action = (m.group(1) if m else resp).strip().strip("`").strip()
    m = re.match(r"(\w+)\((.*)\)\s*$", action, re.S)
    if not m:
        return thought, None, {}, action
    name, argstr = m.group(1), m.group(2)
    args = {}
    for k, v in re.findall(r"(\w+)\s*=\s*'((?:[^'\\]|\\.)*)'", argstr, re.S):
        args[k] = v
    for k, v in re.findall(r'(\w+)\s*=\s*"((?:[^"\\]|\\.)*)"', argstr, re.S):
        args.setdefault(k, v)
    return thought, name, args, action


def point(box, img, scr):
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", box or "")]
    if len(nums) >= 4:
        x, y = (nums[0] + nums[2]) / 2, (nums[1] + nums[3]) / 2
    elif len(nums) >= 2:
        x, y = nums[0], nums[1]
    else:
        return None
    sx, sy = x * scr[0] / img[0], y * scr[1] / img[1]
    return max(1, min(scr[0] - 2, sx)), max(1, min(scr[1] - 2, sy))


def unescape(s):
    return s.replace("\\n", "\n").replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")


def paste_text(text):
    import pyautogui
    try:
        old = subprocess.run(["pbpaste"], capture_output=True, timeout=5).stdout
    except Exception:
        old = None
    subprocess.run(["pbcopy"], input=text.encode(), timeout=5)
    pyautogui.hotkey("command", "v")  # через буфер: не залежить від розкладки (укр/англ)
    time.sleep(0.4)
    if old is not None:
        subprocess.run(["pbcopy"], input=old, timeout=5)


def execute(name, args, img, scr):
    """Повертає None або рядок-результат для finished/call_user."""
    import pyautogui
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE = 0.15
    if name in ("click", "left_single", "left_double", "right_single", "hover", "move_to"):
        p = point(args.get("start_box") or args.get("point"), img, scr)
        if not p:
            return None
        if name == "left_double":
            pyautogui.doubleClick(*p)
        elif name == "right_single":
            pyautogui.rightClick(*p)
        elif name in ("hover", "move_to"):
            pyautogui.moveTo(*p, duration=0.2)
        else:
            pyautogui.click(*p)
    elif name in ("drag", "select"):
        a = point(args.get("start_box"), img, scr)
        b = point(args.get("end_box"), img, scr)
        if a and b:
            pyautogui.moveTo(*a)
            pyautogui.dragTo(*b, duration=0.5, button="left")
    elif name == "hotkey":
        keys = [KEYMAP.get(k.lower(), k.lower()) for k in re.split(r"[\s+]+", args.get("key", "").strip()) if k]
        if keys:
            pyautogui.hotkey(*keys)
    elif name == "press":
        k = args.get("key", "")
        pyautogui.press(KEYMAP.get(k.lower(), k.lower()))
    elif name == "type":
        content = unescape(args.get("content", ""))
        submit = content.endswith("\n")
        content = content.rstrip("\n")
        if content:
            paste_text(content)
        if submit:
            pyautogui.press("enter")
    elif name == "scroll":
        p = point(args.get("start_box"), img, scr)
        if p:
            pyautogui.moveTo(*p)
        d = args.get("direction", "down").lower()
        if d in ("up", "down"):
            pyautogui.scroll(8 if d == "up" else -8)
        else:
            pyautogui.hscroll(8 if d == "right" else -8)
    elif name == "wait":
        time.sleep(5)
    elif name in ("finished", "call_user"):
        return unescape(args.get("content", "")) or ("Готово." if name == "finished" else "Потрібна ваша допомога.")
    time.sleep(1.0)  # дати інтерфейсу оновитися перед наступним скріншотом
    return None
