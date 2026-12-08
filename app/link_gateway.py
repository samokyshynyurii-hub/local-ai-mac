"""🔗 Local AI Link — доступ до цього Mac з інших пристроїв (телефон, інший комп'ютер) у Wi-Fi або через Tailscale.

Два входи, обидва лише з ключем доступу (data/link.json), вмикаються у вікні «Моделі» → «З'єднання»:
  :8765 — чат Local AI у браузері (Open WebUI). Вхід за QR-кодом / ключем → cookie.
  :8766 — моделі для інших програм (OpenAI / Anthropic / Ollama API). Ключ у заголовку Authorization: Bearer
          або x-api-key. Завантажувати, видаляти й створювати моделі ззовні не можна.
Без ключа — нічого, крім сторінки входу. Невдалі спроби обмежено (20 за 10 хв з однієї адреси).
"""

import asyncio
import hashlib
import hmac
import json
import os
import time

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

LAI = os.path.expanduser("~/Local AI")
CFG = os.path.join(LAI, "data", "link.json")
CHAT_PORT, API_PORT = 8765, 8766
WEBUI, OLLAMA = "http://127.0.0.1:8080", "http://127.0.0.1:11434"
COOKIE = "lai_link"
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding",
       "upgrade", "host", "content-length"}
API_ALLOWED = [("GET", "/api/tags"), ("GET", "/api/ps"), ("GET", "/api/version"), ("POST", "/api/show"),
               ("POST", "/api/chat"), ("POST", "/api/generate"), ("POST", "/api/embed"), ("POST", "/api/embeddings"),
               ("GET", "/v1/models"), ("POST", "/v1/chat/completions"), ("POST", "/v1/completions"),
               ("POST", "/v1/embeddings"), ("POST", "/v1/messages"), ("POST", "/v1/messages/count_tokens"),
               ("GET", "/v1/models/"), ("POST", "/v1/responses")]

_fails = {}   # ip -> [час невдалих спроб]


def cfg():
    try:
        return json.load(open(CFG))
    except Exception:
        return {}


def key():
    return cfg().get("key", "")


def chat_token():
    k = key()
    return hmac.new(k.encode(), b"chat-cookie", hashlib.sha256).hexdigest() if k else ""


def limited(ip):
    now = time.time()
    _fails[ip] = [t for t in _fails.get(ip, []) if now - t < 600]
    return len(_fails[ip]) >= 20


def fail(ip):
    _fails.setdefault(ip, []).append(time.time())


def ok_key(given):
    k = key()
    return bool(k) and bool(given) and hmac.compare_digest(given.strip(), k)


def headers_out(req):
    return {k: v for k, v in req.headers.items() if k.lower() not in HOP and k.lower() not in ("authorization", "x-api-key", "cookie")}


async def proxy(req, upstream, session, keep_cookie=False):
    url = upstream + req.rel_url.path_qs
    h = headers_out(req)
    if keep_cookie and req.headers.get("Cookie"):  # Open WebUI має власні cookie — передаємо їх, без нашої
        rest = "; ".join(c for c in req.headers["Cookie"].split("; ") if not c.startswith(COOKIE + "="))
        if rest:
            h["Cookie"] = rest
    if req.headers.get("Upgrade", "").lower() == "websocket":
        return await ws_proxy(req, url.replace("http", "ws", 1), session, h)
    body = await req.read()
    async with session.request(req.method, url, headers=h, data=body or None, allow_redirects=False) as up:
        resp = web.StreamResponse(status=up.status, headers={k: v for k, v in up.headers.items() if k.lower() not in HOP})
        await resp.prepare(req)
        async for chunk in up.content.iter_any():
            await resp.write(chunk)
        await resp.write_eof()
        return resp


async def ws_proxy(req, url, session, h):
    ws = web.WebSocketResponse()
    await ws.prepare(req)
    h = {k: v for k, v in h.items() if not k.lower().startswith("sec-websocket")}
    async with session.ws_connect(url, headers=h) as up:
        async def a2b():
            async for m in ws:
                if m.type == WSMsgType.TEXT:
                    await up.send_str(m.data)
                elif m.type == WSMsgType.BINARY:
                    await up.send_bytes(m.data)
                else:
                    break

        async def b2a():
            async for m in up:
                if m.type == WSMsgType.TEXT:
                    await ws.send_str(m.data)
                elif m.type == WSMsgType.BINARY:
                    await ws.send_bytes(m.data)
                else:
                    break
        await asyncio.gather(a2b(), b2a(), return_exceptions=True)
    return ws


def T(uk, en):
    """Текст мовою програми (app/lang.txt читається щоразу)."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "lang.txt")) as f:
            return en if f.read().strip() == "en" else uk
    except OSError:
        return uk


LOGIN = """<!doctype html><html lang="__LANG__"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Local AI</title><style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#171717;
color:#eee;font:16px -apple-system,system-ui,sans-serif}form{background:#222;padding:26px;border-radius:16px;width:min(360px,90vw)}
h1{margin:0 0 6px;font-size:22px}p{color:#aaa;font-size:14px}input{width:100%;box-sizing:border-box;padding:12px;border-radius:10px;
border:1px solid #444;background:#111;color:#eee;font-size:16px}button{margin-top:12px;width:100%;padding:12px;border:0;border-radius:10px;
background:#5b5bd6;color:#fff;font-size:16px;font-weight:600}.e{color:#f77}</style></head><body><form method="post" action="/__link/login">
<h1>🔒 Local AI</h1><p>__HINT__</p>__ERR__
<input name="k" type="password" placeholder="__KEY__" autocomplete="current-password" autofocus><button>__GO__</button></form></body></html>"""


def login_page(err):
    return (LOGIN.replace("__LANG__", T("uk", "en"))
            .replace("__HINT__", T("Відскануйте QR-код у вікні «Моделі → З'єднання» на Mac або введіть ключ доступу.",
                                   "Scan the QR code in «Models → Connection» on the Mac or enter the access key."))
            .replace("__KEY__", T("Ключ доступу", "Access key")).replace("__GO__", T("Увійти", "Sign in"))
            .replace("__ERR__", f'<p class="e">{T("Неправильний ключ", "Wrong key")}</p>' if err else ""))


def chat_app(session):
    async def handler(req):
        ip = req.remote or "?"
        if not cfg().get("chat"):
            return web.Response(status=503, text=T("Local AI: доступ із мережі вимкнено", "Local AI: network access is off"))
        if req.path == "/__link/login":
            if limited(ip):
                return web.Response(status=429, text=T("Забагато спроб. Спробуйте за 10 хв.", "Too many attempts. Try again in 10 min."))
            k = req.query.get("k", "")
            if req.method == "POST":
                k = (await req.post()).get("k", "")
            if ok_key(k):
                r = web.HTTPFound("/")
                r.set_cookie(COOKIE, chat_token(), max_age=90 * 24 * 3600, httponly=True, samesite="Lax")
                return r
            fail(ip)
            return web.Response(text=login_page(bool(k)),
                                content_type="text/html")
        tok = req.cookies.get(COOKIE, "")
        if not tok or not hmac.compare_digest(tok, chat_token()):
            if req.path.startswith(("/api", "/ws", "/ollama", "/openai")):
                return web.Response(status=401, text="unauthorized")
            return web.Response(text=login_page(False), content_type="text/html")
        return await proxy(req, WEBUI, session, keep_cookie=True)
    app = web.Application(client_max_size=200 * 1024 ** 2)
    app.router.add_route("*", "/{tail:.*}", handler)
    return app


def api_app(session):
    async def handler(req):
        ip = req.remote or "?"
        if not cfg().get("api"):
            return web.json_response({"error": T("Local AI: моделі для мережі вимкнено", "Local AI: models for the network are off")}, status=503)
        if limited(ip):
            return web.json_response({"error": "too many attempts"}, status=429)
        given = req.headers.get("x-api-key") or req.headers.get("Authorization", "").removeprefix("Bearer ").strip()
        if not ok_key(given):
            fail(ip)
            return web.json_response({"error": "unauthorized: " + T("потрібен ключ доступу Local AI", "Local AI access key required")}, status=401)
        p = req.path.rstrip("/") or "/"
        if p == "/":
            return web.Response(text="Local AI models: OK")
        if not any(req.method == m and (p == a.rstrip("/") or (a.endswith("/") and p.startswith(a))) for m, a in API_ALLOWED):
            return web.json_response({"error": "not allowed from network"}, status=403)
        return await proxy(req, OLLAMA, session)
    app = web.Application(client_max_size=200 * 1024 ** 2)
    app.router.add_route("*", "/{tail:.*}", handler)
    return app


async def main():
    session = ClientSession(timeout=ClientTimeout(total=None, sock_connect=10), auto_decompress=False)
    c = cfg()
    runners = []
    for on, app, port in ((c.get("chat"), chat_app(session), CHAT_PORT), (c.get("api"), api_app(session), API_PORT)):
        if not on:
            continue
        r = web.AppRunner(app, access_log=None)
        await r.setup()
        await web.TCPSite(r, "0.0.0.0", port).start()
        runners.append(r)
        print(time.strftime("%H:%M:%S"), "listening on", port, flush=True)
    if not runners:
        return
    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    asyncio.run(main())
