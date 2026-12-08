"""Вікно «Моделі» Local AI: що встановлено й що зараз у пам'яті, пошук і завантаження нових моделей,
сервер моделей для інших програм (Claude Code, Pi…), останні чати для стартової сторінки.

Працює на http://127.0.0.1:8098 (лише з цього Mac). Запускається з app/start.sh.
Ollama працює із «замком» (без інтернету), тому нові моделі завантажує ТИМЧАСОВА Ollama на порту 11437
без замка — у ту саму папку models; після завантаження вона зупиняється.
"""

import html as _html
import json
import os
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LAI = os.path.expanduser("~/Local AI")
PORT = 8098
OLLAMA = "http://127.0.0.1:11434"
PULL_PORT = 11437
WEBUI = "http://127.0.0.1:8080"
ALLOWED_ORIGINS = {f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}", "http://127.0.0.1:8080", "http://localhost:8080"}
_op = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # локальні запити — без проксі
_net = urllib.request.build_opener()                                   # ollama.com — звичайний інтернет

# моделі, на яких працюють режими Local AI: їх не можна видалити випадково
ROLES = {
    "gemma4:12b-mlx": ("💬 Чат, фото, документи; планує для Агента; Telegram-бот", "💬 Chat, photos, documents; Agent planner; Telegram bot"),
    "qwen3.5:9b": ("👨‍💻 Код", "👨‍💻 Code"),
    "qwen3.5:9b-pi": ("🛠 Агент Pi (та сама Qwen, пам'ять 32K)", "🛠 Pi agent (same Qwen, 32K context)"),
    "bge-m3:latest": ("📚 Бази знань (пошук по документах)", "📚 Knowledge bases (document search)"),
    "ui-tars:7b": ("🖥 Керування ПК", "🖥 Computer control"),
}


def lang():
    try:
        return "en" if open(os.path.join(LAI, "app", "lang.txt")).read().strip() == "en" else "uk"
    except Exception:
        return "uk"


def T(uk, en):
    return en if lang() == "en" else uk


def jget(url, data=None, timeout=10, opener=_op, method=None):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json"}, method=method)
    with opener.open(req, timeout=timeout) as r:
        b = r.read()
    return json.loads(b) if b else {}


# ── пам'ять Mac ─────────────────────────────────────────────────────────────────
def ram_gb():
    try:
        return int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 1024 ** 3
    except Exception:
        return 16.0


def memory():
    total = ram_gb()
    free_pct = None
    try:
        out = subprocess.run(["memory_pressure"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"free percentage:\s*(\d+)%", out)
        free_pct = int(m.group(1)) if m else None
    except Exception:
        pass
    swap = 0.0
    try:
        out = subprocess.run(["sysctl", "vm.swapusage"], capture_output=True, text=True).stdout
        m = re.search(r"used = ([\d.]+)M", out)
        swap = float(m.group(1)) / 1024 if m else 0.0
    except Exception:
        pass
    return {"total_gb": round(total, 1), "free_pct": free_pct, "swap_gb": round(swap, 1)}


def fit(size_gb):
    """Чи поміститься модель цього розміру в пам'ять Mac. ~5 ГБ лишаємо macOS і програмам, +15% на контекст."""
    budget = ram_gb() - 5
    need = size_gb * 1.15 + 0.5
    if need <= budget:
        return "ok"
    if need <= budget + 2:
        return "tight"
    return "no"


# ── встановлені моделі ─────────────────────────────────────────────────────────
def local():
    tags = jget(OLLAMA + "/api/tags").get("models", [])
    ps = {m["name"]: m for m in jget(OLLAMA + "/api/ps").get("models", [])}
    out = []
    for m in tags:
        d = m.get("details") or {}
        name = m["name"]
        role = ROLES.get(name)
        lp = ps.get(name)
        out.append({"name": name, "size_gb": round(m.get("size", 0) / 1e9, 1), "family": d.get("family", ""),
                    "params": d.get("parameter_size", ""), "quant": d.get("quantization_level", ""),
                    "modified": m.get("modified_at", ""), "role": role[0] if role else "", "role_en": role[1] if role else "",
                    "core": bool(role), "loaded": bool(lp), "vram_gb": round((lp or {}).get("size_vram", 0) / 1e9, 1),
                    "expires": (lp or {}).get("expires_at", ""), "fit": fit(m.get("size", 0) / 1e9)})
    out.sort(key=lambda x: (not x["loaded"], not x["core"], x["name"]))
    comfy = None
    try:
        q = jget("http://127.0.0.1:8188/queue", timeout=2)
        comfy = {"busy": bool(q.get("queue_running") or q.get("queue_pending"))}
    except Exception:
        pass
    return {"models": out, "memory": memory(), "comfy": comfy}


def eject(name):
    jget(OLLAMA + "/api/generate", {"model": name, "keep_alive": 0}, timeout=30)
    return {"ok": True}


def delete(name, force=False):
    if name in ROLES and not force:
        return {"ok": False, "error": T("На цій моделі працює режим Local AI. Видалити все одно?", "A Local AI mode uses this model. Delete anyway?"),
                "confirm": True}
    try:
        eject(name)
    except Exception:
        pass
    jget(OLLAMA + "/api/delete", {"model": name}, method="DELETE", timeout=60)
    return {"ok": True}


# ── пошук на ollama.com ────────────────────────────────────────────────────────
def _text(s):
    return _html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def search(q):
    url = "https://ollama.com/search?" + urllib.parse.urlencode({"q": q} if q else {"o": "popular"})
    page = _net.open(urllib.request.Request(url, headers={"User-Agent": "LocalAI"}), timeout=20).read().decode("utf-8", "ignore")
    out = []
    for li in re.findall(r"<li[^>]*>\s*<a href=\"/library/([^\"]+)\"(.*?)</a>", page, re.S)[:30]:
        name, body = li
        body = re.sub(r"<svg.*?</svg>", "", body, flags=re.S)
        desc = re.search(r"<p[^>]*>(.*?)</p>", body, re.S)
        caps = re.findall(r"text-indigo-600[^>]*>([^<]+)<", body)
        sizes = re.findall(r"text-blue-600[^>]*>([^<]+)<", body)
        cloud = "text-cyan-500" in body
        pulls = re.search(r'title="([\d,]+) downloads"', body)
        upd = re.search(r'title="Updated ([^"]+)"', body)
        out.append({"name": name, "desc": _text(desc.group(1)) if desc else "", "caps": caps, "sizes": sizes,
                    "cloud_only": cloud and not sizes, "pulls": int(pulls.group(1).replace(",", "")) if pulls else 0,
                    "updated": upd.group(1) if upd else ""})
    return {"results": out}


def _gb(s):
    m = re.match(r"([\d.]+)\s*(GB|MB|KB|TB)", s)
    if not m:
        return None
    v = float(m.group(1))
    return v * {"GB": 1, "MB": 1 / 1024, "KB": 1 / 1024 ** 2, "TB": 1024}[m.group(2)]


def tags(name):
    page = _net.open(urllib.request.Request(f"https://ollama.com/library/{urllib.parse.quote(name)}/tags",
                                            headers={"User-Agent": "LocalAI"}), timeout=20).read().decode("utf-8", "ignore")
    out, seen = [], set()
    for tag, body in re.findall(r'<a href="/library/([^"]+)" class="md:hidden[^"]*"[^>]*>(.*?)</a>', page, re.S):
        if tag in seen:
            continue
        seen.add(tag)
        txt = re.sub(r"\s+", " ", _text(body))
        if "cloud" in tag:
            continue
        sz = re.findall(r"([\d.]+\s*(?:GB|MB|TB))", txt)
        lo = _gb(sz[0]) if sz else None
        hi = _gb(sz[1]) if len(sz) > 1 else lo
        ctx = re.search(r"(\d+[KM]) context", txt)
        inp = re.search(r"((?:Text|Image|Audio|Video)(?:, (?:Text|Image|Audio|Video))*) input", txt)
        out.append({"tag": tag, "size": " – ".join(sz[:2]), "size_gb": hi, "ctx": ctx.group(1) if ctx else "",
                    "input": inp.group(1) if inp else "", "fit": fit(hi) if hi else "?"})
    out.sort(key=lambda x: (x["size_gb"] is None, x["size_gb"] or 0))
    return {"tags": out[:60]}


# ── завантаження (тимчасова Ollama без «замка») ─────────────────────────────────
_pulls = {}           # name -> {"status", "completed", "total", "error", "done"}
_pull_lock = threading.Lock()
_pull_srv = [None]


def _pull_server():
    if _pull_srv[0] and _pull_srv[0].poll() is None:
        return
    env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
    env.update(OLLAMA_HOST=f"127.0.0.1:{PULL_PORT}", OLLAMA_MODELS=os.path.join(LAI, "models"), OLLAMA_NO_CLOUD="1")
    log = open(os.path.join(LAI, "data", "ollama_pull.log"), "a")
    _pull_srv[0] = subprocess.Popen([os.path.join(LAI, "bin/ollama/ollama"), "serve"], env=env, stdout=log, stderr=log,
                                    stdin=subprocess.DEVNULL, start_new_session=True)
    for _ in range(40):
        try:
            jget(f"http://127.0.0.1:{PULL_PORT}/api/version", timeout=1)
            return
        except Exception:
            time.sleep(0.5)


def _do_pull(name):
    st = _pulls[name]
    try:
        with _pull_lock:
            _pull_server()
        req = urllib.request.Request(f"http://127.0.0.1:{PULL_PORT}/api/pull", data=json.dumps({"model": name}).encode(),
                                     headers={"Content-Type": "application/json"})
        with _op.open(req, timeout=7200) as r:
            for ln in r:
                try:
                    ev = json.loads(ln)
                except Exception:
                    continue
                if ev.get("error"):
                    st["error"] = ev["error"]
                    break
                st["status"] = ev.get("status", st["status"])
                if ev.get("total"):
                    st["total"], st["completed"] = ev["total"], ev.get("completed", 0)
        if not st.get("error"):
            st["status"] = "success"
    except Exception as e:
        st["error"] = repr(e)[:200]
    st["done"] = True
    with _pull_lock:  # остання — зупинити тимчасову Ollama
        if not any(not p["done"] for p in _pulls.values()) and _pull_srv[0]:
            _pull_srv[0].terminate()
            _pull_srv[0] = None


def pull(name):
    if not re.fullmatch(r"[\w.\-/]+(:[\w.\-]+)?", name or ""):
        return {"ok": False, "error": T("Неправильна назва моделі", "Invalid model name")}
    if name in _pulls and not _pulls[name]["done"]:
        return {"ok": True}
    _pulls[name] = {"status": T("починаю…", "starting…"), "completed": 0, "total": 0, "error": "", "done": False, "ts": time.time()}
    threading.Thread(target=_do_pull, args=(name,), daemon=True).start()
    return {"ok": True}


# ── сервер для інших програм ────────────────────────────────────────────────────
def claude_local(model):
    """Відкриває Термінал із Claude Code, який думає локальною моделлю (звичайний Claude не змінюється)."""
    if not re.fullmatch(r"[\w.\-/:]+", model or ""):
        return {"ok": False, "error": "model"}
    claude = os.path.expanduser("~/.local/bin/claude")
    if not os.path.exists(claude):
        return {"ok": False, "error": T("Claude Code не встановлено (~/.local/bin/claude).", "Claude Code is not installed (~/.local/bin/claude).")}
    work = os.path.join(LAI, "File", "Projects")
    os.makedirs(work, exist_ok=True)
    cmd = os.path.join(LAI, "cache", "claude_local.command")
    with open(cmd, "w") as f:
        f.write("#!/bin/zsh\n"
                "# Claude Code на локальній моделі Local AI (через сумісний з Anthropic API Ollama)\n"
                f"cd {json.dumps(work)}\n"
                "export ANTHROPIC_BASE_URL=http://127.0.0.1:11434\n"
                "export ANTHROPIC_AUTH_TOKEN=ollama\n"
                "export ANTHROPIC_API_KEY=''\n"
                "export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1\n"
                f"echo '🖥  Claude Code · " + T(f"локальна модель {model} · папка File/Projects", f"local model {model} · folder File/Projects") + "'\n"
                f"exec {json.dumps(claude)} --model {json.dumps(model)}\n")
    os.chmod(cmd, 0o755)
    subprocess.Popen(["open", "-a", "Terminal", cmd])
    return {"ok": True}


def server_info():
    ms = [m["name"] for m in jget(OLLAMA + "/api/tags").get("models", []) if "bge" not in m["name"]]
    return {"openai": OLLAMA + "/v1", "anthropic": OLLAMA, "ollama": OLLAMA, "models": ms,
            "claude_installed": os.path.exists(os.path.expanduser("~/.local/bin/claude"))}


# ── останні чати (для стартової сторінки) ───────────────────────────────────────
_tok = [None, 0]


def _webui(path):
    if not _tok[0] or time.time() - _tok[1] > 3000:
        _tok[0] = jget(WEBUI + "/api/v1/auths/signin", {"email": "", "password": ""})["token"]
        _tok[1] = time.time()
    req = urllib.request.Request(WEBUI + path, headers={"Authorization": "Bearer " + _tok[0]})
    with _op.open(req, timeout=10) as r:
        return json.loads(r.read())


_recent_cache = {}   # chat_id -> (updated_at, tokens, exact)


def recent(n=6):
    chats = _webui("/api/v1/chats/?page=1")[:n]
    out = []
    for c in chats:
        cid, upd = c["id"], c.get("updated_at", 0)
        cached = _recent_cache.get(cid)
        if not cached or cached[0] != upd:
            tok, exact = 0, True
            try:
                msgs = (_webui(f"/api/v1/chats/{cid}").get("chat") or {}).get("messages") or []
                for m in msgs:
                    u = m.get("usage") or (m.get("info") or {}).get("usage") or {}
                    t = u.get("total_tokens") or ((u.get("prompt_tokens") or 0) + (u.get("completion_tokens") or 0))
                    if m.get("role") == "assistant" and t:
                        tok += t
                    elif m.get("role") == "assistant":
                        exact = False
                        tok += len(str(m.get("content", ""))) // 3
                    if m.get("role") == "user" and not exact:
                        tok += len(str(m.get("content", ""))) // 3
            except Exception:
                exact = False
            cached = (upd, tok, exact)
            _recent_cache[cid] = cached
        out.append({"id": cid, "title": c.get("title", ""), "updated": upd, "tokens": cached[1], "exact": cached[2]})
    return {"chats": out}


# ── 🔗 З'єднання (Local AI Link): телефон, інший Mac, моделі для інших, Tailscale ───
LINK_CFG = os.path.join(LAI, "data", "link.json")
_gw = [None]


def link_cfg():
    try:
        c = json.load(open(LINK_CFG))
    except Exception:
        c = {}
    if not c.get("key"):
        import secrets
        c["key"] = secrets.token_urlsafe(18)
        save_link(c)
    return c


def save_link(c):
    os.makedirs(os.path.dirname(LINK_CFG), exist_ok=True)
    fd = os.open(LINK_CFG + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.write(fd, json.dumps(c, ensure_ascii=False, indent=1).encode())
    os.close(fd)
    os.replace(LINK_CFG + ".tmp", LINK_CFG)


def gateway_restart():
    """Перезапускає шлюз (app/link_gateway.py), якщо хоч щось увімкнено; інакше зупиняє."""
    if _gw[0] and _gw[0].poll() is None:
        _gw[0].terminate()
        try:
            _gw[0].wait(5)
        except Exception:
            _gw[0].kill()
    _gw[0] = None
    # шлюз, запущений попереднім процесом панелі
    for port in (8765, 8766):
        out = subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout.split()
        for pid in out:
            try:
                os.kill(int(pid), 15)
            except Exception:
                pass
    c = link_cfg()
    if c.get("chat") or c.get("api"):
        time.sleep(0.5)
        log = open(os.path.join(LAI, "data", "link.log"), "a")
        _gw[0] = subprocess.Popen([os.path.join(LAI, "webui/venv/bin/python"), "-I", os.path.join(LAI, "app", "link_gateway.py")],
                                  cwd=LAI, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)


def addresses():
    """IP цього Mac: домашня мережа і Tailscale (100.64.0.0/10)."""
    lan, ts = [], []
    try:
        out = subprocess.run(["ifconfig"], capture_output=True, text=True).stdout
        for ip in re.findall(r"inet (\d+\.\d+\.\d+\.\d+)", out):
            a, b = map(int, ip.split(".")[:2])
            if ip.startswith("127."):
                continue
            if a == 100 and 64 <= b <= 127:
                ts.append(ip)
            elif a in (10, 192, 172):
                lan.append(ip)
    except Exception:
        pass
    host = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True).stdout.strip()
    return {"lan": lan, "tailscale": ts, "host": (host + ".local") if host else "",
            "tailscale_app": os.path.exists("/Applications/Tailscale.app")}


def _webui_admin(path, data):
    if not _tok[0] or time.time() - _tok[1] > 3000:
        _webui("/api/v1/chats/?page=1")
    req = urllib.request.Request(WEBUI + path, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Authorization": "Bearer " + _tok[0], "Content-Type": "application/json"})
    with _op.open(req, timeout=20) as r:
        return json.loads(r.read() or b"{}")


def remotes():
    c = _webui("/ollama/config")
    urls, confs = c.get("OLLAMA_BASE_URLS", []), c.get("OLLAMA_API_CONFIGS", {})
    out = []
    for i, u in enumerate(urls):
        if u.startswith("http://127.0.0.1") or u.startswith("http://localhost"):
            continue
        cf = confs.get(str(i), {})
        ok = False
        try:
            req = urllib.request.Request(u.rstrip("/") + "/api/tags", headers={"Authorization": "Bearer " + cf.get("key", "")})
            n = len(json.loads(_op.open(req, timeout=4).read()).get("models", []))
            ok = True
        except Exception:
            n = 0
        out.append({"url": u, "name": cf.get("prefix_id", ""), "online": ok, "models": n})
    return out, c


def remote_add(url, k, name):
    url = url.strip().rstrip("/")
    if not re.match(r"^https?://[\w.\-:\[\]]+$", url):
        if re.match(r"^[\w.\-]+$", url):
            url = f"http://{url}:8766"
        else:
            return {"ok": False, "error": T("Адреса має виглядати так: 192.168.1.20 або http://192.168.1.20:8766", "Address like 192.168.1.20 or http://192.168.1.20:8766")}
    name = re.sub(r"[^\w\-]", "", name or "") or "mac2"
    try:
        req = urllib.request.Request(url + "/api/tags", headers={"Authorization": "Bearer " + k.strip()})
        n = len(json.loads(_op.open(req, timeout=6).read()).get("models", []))
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": T("Неправильний ключ доступу.", "Wrong access key.") if e.code == 401 else f"HTTP {e.code}"}
    except Exception:
        return {"ok": False, "error": T("Не вдалося з'єднатися. На тому Mac у «Моделі → З'єднання» має бути ввімкнено «Мої моделі для інших».",
                                        "Cannot connect. On that Mac enable «My models for others» in Models → Connections.")}
    _, c = remotes()
    urls = [u for u in c.get("OLLAMA_BASE_URLS", [])]
    confs = c.get("OLLAMA_API_CONFIGS", {})
    newc = {str(i): confs.get(str(i), {}) for i in range(len(urls)) if urls[i] != url}
    urls = [u for u in urls if u != url]
    newc = {str(i): v for i, v in enumerate(newc.values())}
    newc[str(len(urls))] = {"enable": True, "key": k.strip(), "prefix_id": name, "tags": [], "model_ids": []}
    urls.append(url)
    _webui_admin("/ollama/config/update", {"ENABLE_OLLAMA_API": True, "OLLAMA_BASE_URLS": urls, "OLLAMA_API_CONFIGS": newc})
    return {"ok": True, "models": n}


def remote_remove(url):
    _, c = remotes()
    urls = c.get("OLLAMA_BASE_URLS", [])
    confs = c.get("OLLAMA_API_CONFIGS", {})
    keep = [(u, confs.get(str(i), {})) for i, u in enumerate(urls) if u != url]
    _webui_admin("/ollama/config/update", {"ENABLE_OLLAMA_API": True, "OLLAMA_BASE_URLS": [u for u, _ in keep],
                                           "OLLAMA_API_CONFIGS": {str(i): v for i, (_, v) in enumerate(keep)}})
    return {"ok": True}


def link_state():
    c = link_cfg()
    running = bool(_gw[0] and _gw[0].poll() is None)
    try:
        rem, _ = remotes()
    except Exception:
        rem = []
    return {"chat": bool(c.get("chat")), "api": bool(c.get("api")), "key": c["key"], "running": running,
            "addr": addresses(), "remotes": rem}


def qr_png(text):
    import io
    import qrcode
    img = qrcode.make(text, box_size=8, border=2)
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


DIAG_WAIT = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{height:100%;margin:0;background:#171717;color:#e5e5e5;font:15px -apple-system,sans-serif}
body{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px}
.s{width:42px;height:42px;border:4px solid #333;border-top-color:#8b8bff;border-radius:50%;animation:r 1s linear infinite}
@keyframes r{to{transform:rotate(360deg)}}</style></head><body><div class="s"></div><div>__MSG__</div>
<script>fetch('/api/diag',{method:'POST',headers:{'X-LAI':'1'}}).finally(()=>{location.replace('/page/diag_result');
try{parent.postMessage('lai-reload-after-diag','*')}catch(e){}});</script></body></html>"""


# ── HTTP ───────────────────────────────────────────────────────────────────────
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok_host(self):
        return (self.headers.get("Host") or "").split(":")[0] in ("127.0.0.1", "localhost")

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        origin = self.headers.get("Origin")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._ok_host():
            return self._send(403, {})
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        try:
            if u.path == "/":
                return self._send(200, open(os.path.join(LAI, "app", "models.html"), "rb").read(), "text/html; charset=utf-8")
            # сторінки для бокової панелі у вікні Local AI (раніше — окремі вікна)
            if u.path == "/page/help":
                return self._send(200, open(os.path.join(LAI, "app", "help.html"), "rb").read(), "text/html; charset=utf-8")
            if u.path == "/page/stats":
                subprocess.run([os.path.join(LAI, "webui/venv/bin/python"), "-I", os.path.join(LAI, "app", "stats_page.py")],
                               cwd=LAI, timeout=120, capture_output=True)
                return self._send(200, open(os.path.join(LAI, "app", "stats.html"), "rb").read(), "text/html; charset=utf-8")
            if u.path == "/page/diag":
                return self._send(200, DIAG_WAIT.replace("__MSG__", T("Перевіряю й виправляю…", "Checking and fixing…")).encode(),
                                  "text/html; charset=utf-8")
            if u.path == "/page/diag_result":
                return self._send(200, open(os.path.join(LAI, "app", "diagnose.html"), "rb").read(), "text/html; charset=utf-8")
            if u.path == "/api/local":
                return self._send(200, local())
            if u.path == "/api/search":
                return self._send(200, search(q.get("q", "")[:80]))
            if u.path == "/api/tags":
                return self._send(200, tags(q.get("name", "")[:80]))
            if u.path == "/api/pulls":
                return self._send(200, {"pulls": _pulls})
            if u.path == "/api/server":
                return self._send(200, server_info())
            if u.path == "/api/recent":
                return self._send(200, recent())
            if u.path == "/api/link":
                return self._send(200, link_state())
            if u.path == "/api/link/qr":
                return self._send(200, qr_png(q.get("t", "")[:500]), "image/png")
        except Exception as e:
            return self._send(200, {"error": repr(e)[:300]})
        return self._send(404, {})

    def do_POST(self):
        if not self._ok_host():
            return self._send(403, {})
        origin = self.headers.get("Origin")
        if (origin and origin not in ALLOWED_ORIGINS) or self.headers.get("X-LAI") != "1":
            return self._send(403, {})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            d = json.loads(self.rfile.read(min(n, 10000)) or b"{}")
            name = str(d.get("name", ""))
            if self.path == "/api/diag":
                subprocess.run([os.path.join(LAI, "webui/venv/bin/python"), "-I", os.path.join(LAI, "app", "diagnose.py"), "--fix"],
                               cwd=LAI, timeout=600, capture_output=True)
                return self._send(200, {"ok": True})
            if self.path == "/api/eject":
                return self._send(200, eject(name))
            if self.path == "/api/delete":
                return self._send(200, delete(name, bool(d.get("force"))))
            if self.path == "/api/pull":
                return self._send(200, pull(name))
            if self.path == "/api/claude_local":
                return self._send(200, claude_local(name))
            if self.path == "/api/link/set":
                c = link_cfg()
                for k in ("chat", "api"):
                    if k in d:
                        c[k] = bool(d[k])
                save_link(c)
                gateway_restart()
                return self._send(200, {"ok": True})
            if self.path == "/api/link/newkey":
                import secrets
                c = link_cfg()
                c["key"] = secrets.token_urlsafe(18)
                save_link(c)
                gateway_restart()
                return self._send(200, {"ok": True})
            if self.path == "/api/link/remote_add":
                return self._send(200, remote_add(str(d.get("url", "")), str(d.get("key", "")), str(d.get("name", ""))))
            if self.path == "/api/link/remote_remove":
                return self._send(200, remote_remove(str(d.get("url", ""))))
        except Exception as e:
            return self._send(200, {"ok": False, "error": repr(e)[:300]})
        return self._send(404, {})


if __name__ == "__main__":
    try:
        if link_cfg().get("chat") or link_cfg().get("api"):
            gateway_restart()   # з'єднання, увімкнені минулого разу
    except Exception:
        pass
    while True:
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
            break
        except OSError:
            time.sleep(5)
    srv.serve_forever()
