#!/usr/bin/python3
"""Фонова робота → звичайні чати Local AI (папка «🛠 Фонова робота») + статистика.

Те, що робиться поза вікном чату (текстури для гри, перевірки, завдання від Claude Code),
з'являється в бічній панелі Open WebUI як чат з історією й картинками, і рахується в «Статистиці».

Використання з коду:
    import bg_chat
    bg_chat.log("🎨 Текстури: base_game", "brick wall…", "Готово за 60 с", images=["textures/brick.png"],
                stats=("image_gen", "texture/flux2", 60, 1))
З командного рядка:
    bg_chat.py --title "…" --user "…" --assistant "…" [--image шлях]… [--model назва]
               [--stats kind model seconds images]
Чат з тією самою назвою в папці доповнюється, а не створюється заново.
Лише стандартна бібліотека (працює і в пісочниці Pi, і з системного python3).
"""

import json
import mimetypes
import os
import sys
import time
import urllib.request
import uuid

WEBUI = os.environ.get("WEBUI_URL", "http://127.0.0.1:8080")
FOLDER = "🛠 Фонова робота"
_op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_tok = [None]


def _req(path, data=None, raw=None, ctype="application/json", method=None, timeout=60):
    if _tok[0] is None and not path.startswith("/api/v1/auths"):
        _tok[0] = _req("/api/v1/auths/signin", {"email": "", "password": ""})["token"]
    body = raw if raw is not None else (json.dumps(data).encode() if data is not None else None)
    h = {"Content-Type": ctype}
    if _tok[0]:
        h["Authorization"] = "Bearer " + _tok[0]
    r = urllib.request.Request(WEBUI + path, data=body, headers=h, method=method)
    with _op.open(r, timeout=timeout) as resp:
        out = resp.read()
    return json.loads(out) if out else None


def _folder_id(name=None):
    name = name or FOLDER
    for f in _req("/api/v1/folders/") or []:
        if f.get("name") == name and not f.get("parent_id"):
            return f["id"]
    return _req("/api/v1/folders/", {"name": name})["id"]


def _upload(path):
    """Файл → Open WebUI; повертає опис для поля files повідомлення."""
    b = uuid.uuid4().hex
    name = os.path.basename(path)
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            f"Content-Type: {mime}\r\n\r\n").encode() + open(path, "rb").read() + f"\r\n--{b}--\r\n".encode()
    f = _req("/api/v1/files/?process=false", raw=body, ctype=f"multipart/form-data; boundary={b}")
    return {"type": "image" if mime.startswith("image/") else "file", "id": f["id"], "name": name,
            "url": f"/api/v1/files/{f['id']}/content"}


def _msg(role, content, parent, model, files=None, ts=None):
    m = {"id": str(uuid.uuid4()), "parentId": parent, "childrenIds": [], "role": role, "content": content,
         "timestamp": int(ts or time.time()), "done": True}
    if role == "assistant":
        m["model"] = model
        m["modelName"] = model
    else:
        m["models"] = [model]
    if files:
        m["files"] = files
    return m


def _stats(kind, model, seconds=0, images=0, in_tok=0, out_tok=0, ts=None):
    """Рядок у data/stats.db (з пісочниці Pi запис може бути заборонений — тоді мовчки пропускаємо)."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import sqlite3
        import stats
        with stats._conn() as c:
            c.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)",
                      (ts or time.time(), kind, model, int(in_tok), int(out_tok), float(seconds), int(images), None))
    except Exception:
        pass


def log(title, user_text, assistant_text, images=(), model="🛠 фонова робота", stats=None, ts=None, folder=None, user_images=()):
    """Додати пару «запит → результат» у чат `title` (створюється в папці «🛠 Фонова робота»).
    stats = (kind, model, seconds, images[, in_tok, out_tok]) — і рядок у статистиці. Повертає id чату."""
    if stats:
        _stats(*stats, ts=ts)
    try:
        fid = _folder_id(folder)
        ufiles = []
        for p in user_images or ():
            try:
                ufiles.append(_upload(p))
            except Exception:
                pass
        files = []
        for p in images or ():
            try:
                files.append(_upload(p))
            except Exception:
                pass
        chat_id = None
        for c in _req(f"/api/v1/chats/folder/{fid}/list") or []:
            if c.get("title") == title:
                chat_id = c["id"]
                break
        if chat_id:
            chat = _req(f"/api/v1/chats/{chat_id}")["chat"]
        else:
            chat = {"title": title, "models": [model], "history": {"messages": {}, "currentId": None}, "messages": []}
        hist = chat.setdefault("history", {"messages": {}, "currentId": None})
        parent = hist.get("currentId")
        u = _msg("user", user_text, parent, model, ufiles, ts=ts)
        a = _msg("assistant", assistant_text, u["id"], model, files, ts=ts)
        u["childrenIds"] = [a["id"]]
        if parent and parent in hist["messages"]:
            hist["messages"][parent].setdefault("childrenIds", []).append(u["id"])
        hist["messages"][u["id"]] = u
        hist["messages"][a["id"]] = a
        hist["currentId"] = a["id"]
        # плаский список повідомлень — від кореня до поточного
        chain, cur = [], a["id"]
        while cur:
            chain.append(hist["messages"][cur])
            cur = hist["messages"][cur].get("parentId")
        chat["messages"] = chain[::-1]
        chat["title"] = title
        if chat_id:
            _req(f"/api/v1/chats/{chat_id}", {"chat": chat})
        else:
            chat_id = _req("/api/v1/chats/new", {"chat": chat, "folder_id": fid})["id"]
        return chat_id
    except Exception as e:
        print(f"bg_chat: не вдалося записати чат ({e})", file=sys.stderr)
        return None


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--title", required=True)
    ap.add_argument("--user", required=True)
    ap.add_argument("--assistant", required=True)
    ap.add_argument("--image", action="append", default=[])
    ap.add_argument("--model", default="🛠 фонова робота")
    ap.add_argument("--stats", nargs=4, metavar=("KIND", "MODEL", "SECONDS", "IMAGES"))
    a = ap.parse_args()
    st = (a.stats[0], a.stats[1], float(a.stats[2]), int(a.stats[3])) if a.stats else None
    print(log(a.title, a.user, a.assistant, a.image, a.model, st) or "")
