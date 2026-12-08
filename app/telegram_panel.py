"""Панель Telegram-бота: журнал розмов + жива сторінка на http://127.0.0.1:8099 (лише з цього Mac).

Бот викликає record() після кожної відповіді / малюнка / відмови, set_current() — коли береться за запит.
Сторінку показує кнопка «✈️ Telegram» у вікні Local AI (app/dictate.js) і сповіщення macOS про нові розмови.
"""

import json
import re
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LAI = os.path.expanduser("~/Local AI")
MAIN_DIR = os.path.join(LAI, "data", "telegram")
DIR = os.environ.get("TG_DIR") or MAIN_DIR        # папка ЦЬОГО бота (кілька ботів — кілька процесів)
BOTS_DIR = os.path.join(MAIN_DIR, "bots")
EVENTS = os.path.join(DIR, "events.jsonl")
STATUS = os.path.join(DIR, "status.json")       # стан бота для спільної панелі (її показує один із процесів)
SEEN = os.path.join(MAIN_DIR, "seen.txt")
IMG_DIR = os.path.join(LAI, "File", "Telegram")
PORT = 8099
ALLOWED_ORIGINS = {"http://127.0.0.1:8080", "http://localhost:8080", f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"}
KEEP = 300                       # скільки останніх подій тримати в пам'яті / показувати
NEW_CONVO_GAP = 30 * 60          # сповіщення, якщо людина не писала 30 хв

_lock = threading.Lock()
_events = []
_status = {"started": time.time(), "last_poll": 0, "queue": 0, "current": "", "bot": ""}
_last_from = {}                  # user_id -> час останнього повідомлення (для сповіщень)


def _load():
    try:
        with open(EVENTS, encoding="utf-8") as f:
            lines = f.readlines()[-KEEP:]
        for ln in lines:
            try:
                _events.append(json.loads(ln))
            except Exception:
                pass
        if len(lines) >= KEEP:  # підрізати файл, щоб не ріс безкінечно
            tmp = EVENTS + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.writelines(lines)
            os.replace(tmp, EVENTS)
    except FileNotFoundError:
        pass
    for e in _events:
        _last_from[e.get("user_id")] = e.get("ts", 0)


def _seen_ts():
    try:
        return float(open(SEEN).read().strip())
    except Exception:
        return 0.0


def T(uk, en):
    """Текст мовою програми (app/lang.txt читається щоразу — кнопка мови діє одразу)."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "lang.txt")) as f:
            return en if f.read().strip() == "en" else uk
    except OSError:
        return uk


def notify(title, text):
    """Сповіщення macOS (текст передаємо аргументом — без підстановки в скрипт)."""
    try:
        subprocess.Popen(["osascript", "-e", "on run argv\ndisplay notification (item 2 of argv) with title (item 1 of argv) "
                          "sound name \"Pop\"\nend run", title, text[:180]],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def incoming(user_id, name, text, chat_title):
    """Нове повідомлення до бота: сповіщення, якщо людина починає розмову."""
    now = time.time()
    with _lock:
        prev = _last_from.get(user_id, 0)
        _last_from[user_id] = now
    if now - prev > NEW_CONVO_GAP:
        where = f" · {chat_title}" if chat_title else ""
        notify(f"✈️ Telegram: {name}{where}", text or T("📷 фото", "📷 photo"))


# ── Дзеркало у звичайні чати Local AI: папка «✈️ Telegram», один чат на людину (у групі — людина · група) ──
MIRROR_FOLDER = "✈️ Telegram"
_mirror_q = None
def _labels():
    return {"draw": T("🎨 Намалював", "🎨 Drew"), "edit": T("✏️ Змінив малюнок", "✏️ Edited the picture"),
            "refused": T("🙅 Відмовив (заборонена тема)", "🙅 Refused (forbidden topic)"),
            "limit": T("⏳ Ліміт малюнків на годину", "⏳ Hourly drawing limit"), "error": T("⚠️ Помилка", "⚠️ Error"),
            "gallery": T("🖼 Показав малюнки", "🖼 Showed pictures"),
            "denied": T("🔒 Не дозволено: людини немає серед дозволених (дозволити — у панелі Telegram)",
                        "🔒 Not allowed: this person is not on the allowed list (allow in the Telegram panel)")}


def _mirror_one(e, photo_b64):
    import base64
    import tempfile
    import bg_chat
    who = e.get("name") or "?"
    if e.get("username"):
        who += f" (@{e['username']})"
    # група/канал — один спільний чат (кожне повідомлення підписане автором); особисто — чат на людину
    title = f"✈️ 👥 {e['chat']}" if e.get("chat") else f"✈️ {who}"
    if DIR != MAIN_DIR and _status.get("bot"):   # додатковий бот — його ім'я в назві чату
        title += f" · 🤖 {_status['bot']}"
    kind = e.get("kind", "chat")
    LABEL = _labels()
    user = e.get("text") or (T("📷 фото", "📷 photo") if kind == "photo" else "…")
    if e.get("chat"):
        user = f"**{who}:** {user}"
    ans = e.get("answer") or ""
    imgs = []
    if e.get("image") and os.path.isfile(os.path.join(IMG_DIR, e["image"])):
        imgs.append(os.path.join(IMG_DIR, e["image"]))
    if kind in ("draw", "edit"):
        ans = (f"{LABEL[kind]} " + T(f"за {e.get('seconds', '?')} с.", f"in {e.get('seconds', '?')} s.")
               + f"\n\n<details><summary>{T('Опис для FLUX', 'Prompt for FLUX')}</summary>\n\n{ans}\n</details>")
    elif kind in LABEL:
        ans = f"{LABEL[kind]}" + (f": {ans}" if ans else "")
    elif e.get("seconds"):
        ans += f"\n\n*⏱ {e['seconds']} {T('с', 's')}*"
    uimgs, tmp = [], None
    if photo_b64:
        tmp = tempfile.NamedTemporaryFile(prefix="tg_photo_", suffix=".jpg", delete=False)
        tmp.write(base64.b64decode(photo_b64))
        tmp.close()
        uimgs.append(tmp.name)
    try:
        bg_chat.log(title, user, ans, images=imgs, user_images=uimgs, model=T("✈️ Telegram-бот", "✈️ Telegram bot"),
                    ts=e.get("ts"), folder=MIRROR_FOLDER)
    finally:
        if tmp:
            os.unlink(tmp.name)


def _mirror_loop():
    while True:
        e, photo = _mirror_q.get()
        for attempt in range(3):  # Open WebUI може ще стартувати
            try:
                _mirror_one(e, photo)
                break
            except Exception as ex:
                print("panel mirror:", repr(ex), flush=True)
                time.sleep(10)


def _mirror(e, photo_b64=None):
    global _mirror_q
    if _mirror_q is None:
        import queue
        _mirror_q = queue.Queue()
        threading.Thread(target=_mirror_loop, daemon=True).start()
    _mirror_q.put((dict(e), photo_b64))


def record(_photo=None, **e):
    e.setdefault("ts", time.time())
    e.setdefault("bot", _status.get("bot", ""))
    _mirror(e, _photo)
    with _lock:
        _events.append(e)
        del _events[:-KEEP]
        os.makedirs(DIR, exist_ok=True)
        with open(EVENTS, "a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")


def _save_status():
    try:
        os.makedirs(DIR, exist_ok=True)
        tmp = STATUS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_status, f, ensure_ascii=False)
        os.replace(tmp, STATUS)
    except Exception:
        pass


def set_current(text):
    _status["current"] = text
    _save_status()


def set_status(**kw):
    _status.update(kw)
    _save_status()


def _bot_dirs():
    out = [MAIN_DIR] if os.path.exists(os.path.join(MAIN_DIR, "token")) else []
    try:
        out += sorted(os.path.join(BOTS_DIR, d) for d in os.listdir(BOTS_DIR)
                      if os.path.exists(os.path.join(BOTS_DIR, d, "token")))
    except FileNotFoundError:
        pass
    return out


def _read_bot(d):
    """Стан і останні події одного бота — з його файлів (так панель бачить і інші процеси)."""
    try:
        st = json.load(open(os.path.join(d, "status.json"), encoding="utf-8"))
    except Exception:
        st = {}
    ev = []
    try:
        with open(os.path.join(d, "events.jsonl"), encoding="utf-8") as f:
            for ln in f.readlines()[-KEEP:]:
                try:
                    e = json.loads(ln)
                    e.setdefault("bot", st.get("bot", ""))
                    ev.append(e)
                except Exception:
                    pass
    except FileNotFoundError:
        pass
    return st, ev


def state():
    seen = _seen_ts()
    day0 = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    now = time.time()
    bots, ev = [], []
    for d in _bot_dirs():
        st, e = _read_bot(d)
        bots.append({"bot": st.get("bot") or os.path.basename(d), "online": now - st.get("last_poll", 0) < 120,
                     "current": st.get("current", ""), "queue": st.get("queue", 0), "main": d == MAIN_DIR})
        ev += e
    ev.sort(key=lambda e: e.get("ts", 0))
    ev = ev[-KEEP:]
    today = [e for e in ev if e.get("ts", 0) >= day0]
    busy = [b for b in bots if b["current"]]
    many = len(bots) > 1
    status = {"bot": bots[0]["bot"] if len(bots) == 1 else (T(f"ботів: {len(bots)}", f"bots: {len(bots)}") if bots else ""),
              "current": " · ".join((f"🤖{b['bot']}: " if many else "") + b["current"] for b in busy),
              "queue": sum(b["queue"] for b in bots)}
    return {
        "online": any(b["online"] for b in bots), "bots": bots,
        "status": status, "seen": seen,
        "unseen": sum(1 for e in ev if e.get("ts", 0) > seen),
        "today": {"messages": len(today), "people": len({e.get("user_id") for e in today}),
                  "drawings": sum(1 for e in today if e.get("kind") in ("draw", "edit"))},
        "events": ev[-150:][::-1],
    }


# ── Налаштування ботів із програми: перевірка токенів, додати / прибрати бота, власник, дозволені ID ──
_checks = {}   # dir -> {"ok": bool, "why": str, "ts": float} — результат getMe


def _tg_get_me(token):
    import urllib.request
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        r = json.load(op.open(f"https://api.telegram.org/bot{token}/getMe", timeout=15))
        return (r["result"]["username"], "") if r.get("ok") else (None, "token")
    except urllib.error.HTTPError as e:
        return None, "token" if e.code in (401, 404) else "net"
    except Exception:
        return None, "net"


def check_bots():
    """Перевіряє кожен токен (при запуску і раз на 10 хв): чи бот підключений, чи токен ще дійсний."""
    for d in _bot_dirs():
        try:
            tok = open(os.path.join(d, "token")).read().strip()
        except Exception:
            continue
        name, why = _tg_get_me(tok)
        _checks[d] = {"ok": bool(name), "why": why, "ts": time.time(), "bot": name}


def _state_of(d):
    try:
        return json.load(open(os.path.join(d, "state.json"), encoding="utf-8"))
    except Exception:
        return {"owner": None, "groups": {}}


def _write_state(d, st):
    tmp = os.path.join(d, "state.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(d, "state.json"))


def _bot_procs():
    """pid -> назва бота ('' = головний) для запущених процесів telegram_bot.py."""
    out = {}
    try:
        ps = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True).stdout
    except Exception:
        return out
    for ln in ps.splitlines():
        pid, _, cmd = ln.strip().partition(" ")
        if "app/telegram_bot.py" in cmd and "caffeinate" not in cmd:
            tag = cmd.split("TG_BOT=")[1].strip() if "TG_BOT=" in cmd else ""
            out[int(pid)] = tag
    return out


def _start_bot(d):
    main = d == MAIN_DIR
    args = ["caffeinate", "-i", os.path.join(LAI, "webui/venv/bin/python"), "-I", "app/telegram_bot.py"]
    if not main:
        args.append(f"TG_BOT={os.path.basename(d)} ")
    log = open(os.path.join(d, "bot.log"), "a")
    subprocess.Popen(args, cwd=LAI, env=dict(os.environ, TG_DIR=d), stdout=log, stderr=log,
                     stdin=subprocess.DEVNULL, start_new_session=True)


def _stop_bot(d):
    tag = "" if d == MAIN_DIR else os.path.basename(d)
    for pid, t in _bot_procs().items():
        if t == tag:
            try:
                os.kill(pid, 15)
            except Exception:
                pass


def bots_setup():
    running = set(_bot_procs().values())
    out = []
    for d in _bot_dirs():
        st, ch = _state_of(d), _checks.get(d, {})
        try:
            stat = json.load(open(os.path.join(d, "status.json"), encoding="utf-8"))
        except Exception:
            stat = {}
        tag = "" if d == MAIN_DIR else os.path.basename(d)
        out.append({"id": tag or "main", "bot": ch.get("bot") or stat.get("bot") or os.path.basename(d),
                    "main": d == MAIN_DIR, "token_ok": ch.get("ok"), "why": ch.get("why", ""),
                    "running": tag in running, "online": time.time() - stat.get("last_poll", 0) < 120,
                    "owner": st.get("owner"), "groups": st.get("groups", {}), "allowed": st.get("allowed", {})})
    return out


def bots_removed():
    """Відключені боти, яких можна повернути одним натисканням (токен збережено як token.removed)."""
    out = []
    dirs = [MAIN_DIR]
    try:
        dirs += [os.path.join(BOTS_DIR, x) for x in sorted(os.listdir(BOTS_DIR))]
    except FileNotFoundError:
        pass
    for d in dirs:
        if os.path.exists(os.path.join(d, "token.removed")) and not os.path.exists(os.path.join(d, "token")):
            try:
                name = json.load(open(os.path.join(d, "status.json"), encoding="utf-8")).get("bot")
            except Exception:
                name = None
            out.append({"id": "main" if d == MAIN_DIR else os.path.basename(d), "bot": name or os.path.basename(d)})
    return out


def _dir_by_id(bid):
    for d in _bot_dirs():
        if (bid == "main" and d == MAIN_DIR) or (d != MAIN_DIR and os.path.basename(d) == bid):
            return d
    return None


def setup_action(path, data):
    if path == "/api/bots/add":
        tok = re.sub(r"\s", "", str(data.get("token", "")))
        if not re.fullmatch(r"\d{5,}:[\w-]{30,}", tok):
            return {"ok": False, "error": T("Це не схоже на токен. Він виглядає так: 123456789:AAH…(довгий рядок)", "This does not look like a token. It looks like 123456789:AAH…(a long string)")}
        name, why = _tg_get_me(tok)
        if not name:
            return {"ok": False, "error": T("Telegram не прийняв токен.", "Telegram rejected the token.") if why == "token" else T("Немає зв'язку з Telegram (інтернет?).", "No connection to Telegram (internet?).")}
        for d in _bot_dirs():
            if open(os.path.join(d, "token")).read().strip() == tok:
                return {"ok": False, "error": T(f"@{name} уже підключений.", f"@{name} is already connected.")}
        d = MAIN_DIR if not os.path.exists(os.path.join(MAIN_DIR, "token")) else os.path.join(BOTS_DIR, name)
        os.makedirs(d, exist_ok=True)
        os.chmod(d, 0o700)
        fd = os.open(os.path.join(d, "token"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, tok.encode())
        os.close(fd)
        st = _state_of(d)
        owner = str(data.get("owner", "")).strip()
        if owner.isdigit():
            st["owner"] = int(owner)
        _write_state(d, st)
        _checks[d] = {"ok": True, "why": "", "ts": time.time(), "bot": name}
        _start_bot(d)
        return {"ok": True, "bot": name}
    if path == "/api/bots/restore":
        bid = str(data.get("bot", ""))
        d = MAIN_DIR if bid == "main" else os.path.join(BOTS_DIR, os.path.basename(bid))
        src = os.path.join(d, "token.removed")
        if not os.path.exists(src):
            return {"ok": False, "error": T("Збереженого токена не знайдено", "No saved token found")}
        os.replace(src, os.path.join(d, "token"))
        _checks.pop(d, None)
        _start_bot(d)
        return {"ok": True}
    d = _dir_by_id(str(data.get("bot", "")))
    if not d:
        return {"ok": False, "error": T("Бота не знайдено", "Bot not found")}
    if path == "/api/bots/remove":
        _stop_bot(d)
        time.sleep(1)
        # токен не стираємо, а відкладаємо — бота можна «Повернути» одним натисканням
        os.replace(os.path.join(d, "token"), os.path.join(d, "token.removed"))
        _checks.pop(d, None)
        return {"ok": True}
    if path == "/api/bots/restart":
        _stop_bot(d)
        time.sleep(1.5)
        _start_bot(d)
        return {"ok": True}
    st = _state_of(d)
    uid = str(data.get("id", "")).strip()
    if path in ("/api/bots/allow", "/api/bots/disallow", "/api/bots/owner") and not uid.lstrip("-").isdigit():
        return {"ok": False, "error": T("Telegram ID — це число, напр. 123456789", "Telegram ID is a number, e.g. 123456789")}
    if path == "/api/bots/allow":
        st.setdefault("allowed", {})[uid] = str(data.get("name", ""))[:60]
    elif path == "/api/bots/disallow":
        st.setdefault("allowed", {}).pop(uid, None)
    elif path == "/api/bots/owner":
        st["owner"] = int(uid)
    else:
        return {"ok": False, "error": T("невідома дія", "unknown action")}
    _write_state(d, st)
    return {"ok": True}


def _checker():
    while True:
        try:
            check_bots()
        except Exception:
            pass
        time.sleep(600)


class _H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok_host(self):
        # захист від DNS-rebinding: відповідаємо лише на запити до localhost
        return (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost")

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin")
        if origin in ALLOWED_ORIGINS:  # лише сторінка Local AI може читати розмови, не будь-який сайт
            self.send_header("Access-Control-Allow-Origin", origin)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._ok_host():
            return self._send(403, b"{}")
        p = self.path.split("?")[0]
        if p == "/":
            return self._send(200, open(os.path.join(LAI, "app", "telegram.html"), "rb").read(), "text/html; charset=utf-8")
        if p == "/api/state":
            st = state()
            st["setup"] = bots_setup()
            st["removed"] = bots_removed()
            return self._send(200, json.dumps(st, ensure_ascii=False).encode())
        if p.startswith("/img/"):
            name = os.path.basename(p[5:])
            from urllib.parse import unquote
            path = os.path.join(IMG_DIR, unquote(name))
            if os.path.isfile(path):
                return self._send(200, open(path, "rb").read(), "image/png")
        return self._send(404, b"{}")

    def do_POST(self):
        if not self._ok_host():
            return self._send(403, b"{}")
        # захист від чужих сайтів: лише сторінки Local AI (Origin) і лише з нашим заголовком (вимагає CORS-preflight,
        # якого ми не дозволяємо для чужих)
        origin = self.headers.get("Origin")
        if origin and origin not in ALLOWED_ORIGINS:
            return self._send(403, b"{}")
        if self.path == "/api/seen":
            with open(SEEN, "w") as f:
                f.write(str(time.time()))
            return self._send(200, b'{"ok":true}')
        if self.path.startswith("/api/bots/"):
            if self.headers.get("X-LAI") != "1":
                return self._send(403, b"{}")
            try:
                n = int(self.headers.get("Content-Length") or 0)
                data = json.loads(self.rfile.read(min(n, 10000)) or b"{}")
                res = setup_action(self.path, data)
            except Exception as e:
                res = {"ok": False, "error": repr(e)[:200]}
            return self._send(200, json.dumps(res, ensure_ascii=False).encode())
        return self._send(404, b"{}")


def start():
    _load()

    def serve():
        # спільну сторінку показує той бот, що першим зайняв порт; якщо він зупиниться — підхопить інший
        while True:
            try:
                srv = ThreadingHTTPServer(("127.0.0.1", PORT), _H)
            except OSError:
                time.sleep(30)
                continue
            srv.serve_forever()

    threading.Thread(target=serve, daemon=True).start()


def serve_main():
    """Окремий процес панелі (start.sh): працює й без жодного бота — щоб у програмі можна було підключити першого."""
    threading.Thread(target=_checker, daemon=True).start()
    while True:
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", PORT), _H)
            break
        except OSError:
            time.sleep(5)
    srv.serve_forever()


if __name__ == "__main__":
    serve_main()
