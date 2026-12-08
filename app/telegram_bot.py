"""Telegram-бот Local AI: друзі пишуть боту, відповідає локальна Gemma 4 на цьому Mac.

Доступ: власник (той, хто першим написав боту /start) + учасники груп, куди бота додав власник.
Друзям доступні чат, опис фото і малювання (FLUX.2, «сімейний» фільтр, ліміт на годину; картинки
зберігаються у File/Telegram, не більше 2 ГБ). Керування ПК і Pi (файли) — недоступні.
Токен: data/telegram/token. Стан (власник, групи): data/telegram/state.json.
Запуск: webui/venv/bin/python -I app/telegram_bot.py (робить app/start.sh).
"""

import base64
import html
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time

import requests

LAI = os.path.expanduser("~/Local AI")
# кожен бот — окремий процес зі своєю папкою: головний у data/telegram, додаткові в data/telegram/bots/<ім'я>
DIR = os.environ.get("TG_DIR") or os.path.join(LAI, "data", "telegram")
STATE = os.path.join(DIR, "state.json")
OLLAMA = "http://127.0.0.1:11434"
MODEL = "gemma4:12b-mlx"
HISTORY_TURNS = 8          # скільки останніх реплік пам'ятає бот у кожній розмові
MAX_QUEUE = 10             # більше — «зайнято, спробуйте пізніше»
IMG_DIR = os.path.join(LAI, "File", "Telegram")   # картинки, намальовані для друзів
IMG_LIMIT = 2 * 1024 ** 3  # не більше 2 ГБ — найстаріші видаляються
DRAW_PER_HOUR = 10         # скільки малюнків на годину може замовити одна людина (власник — без ліміту)

GEN_WORDS = ["намалюй", "намалюйте", "нарисуй", "згенеруй", "сгенерируй", "draw ", "draw me", "paint ", "/draw"]
GEN_RE = re.compile(
    r"(створ|згенер|генеру|намал|нарис|сгенер|зроб|сдела|созда|draw|generat|create|make|paint|design)\w*"
    r"(?:\W+\w+){0,5}?\W+(фото|фотк|картин|зображ|малюн|портрет|логотип|лого|постер|плакат|ілюстрац|аватар|"
    r"аватарк|іконк|банер|листівк|обкладинк|шпалер|image|picture|photo|drawing|logo|portrait|poster|illustration|"
    r"avatar|icon|banner|wallpaper)", re.I)
HOWTO_RE = re.compile(r"(як (мені )?(намалю|створ|зроб|згенер)|how (do|can|to) (i )?(draw|make|create))", re.I)
# для друзів малювання «сімейне»: жодного 18+, насильства з кров'ю чи образ реальних людей
BLOCK_RE = re.compile(r"(оголен|\bгол(а|ий|і|у|ої|ого)\b|без одяг|роздяг|еротик|еротич|сексуальн|секс|nsfw|nude|naked|"
                      r"topless|erotic|sexy|lingerie|білизн|голая|голый|обнажен|раздет|порн|porn|hentai|bikini|бікіні|"
                      r"труп|розчлен|кров(ав|і\b)|gore|blood|corpse|свастик|swastika)", re.I)
EDIT_RE = re.compile(r"(\bдода|\bдодай|прибер|забер|видали|змін|заміни|перефарб|постав|намалюй (на ній|на ньому|тут|ще)|"
                     r"зроби (її|його|фон|небо|кольор|колір|більш|менш|темн|світл|яскрав)|хай буде|нехай буде|переробі|"
                     r"\badd\b|\bremove\b|\bchange\b|\breplace\b|make it|turn (it|the)|\bдобавь|\bубери|\bизмени|\bсделай (её|его))", re.I)
REF_RE = re.compile(r"(фото|фотк|картин|малюн|зображ|на ньому|на ній|там\b|бачиш|що це|опиши|image|picture|photo|drawing|"
                    r"what is (it|this)|describe)", re.I)
SHOW_RE = re.compile(r"((покаж|надішли|надішліть|скинь|скиньте|відправ|перешли|дай|покажите|пришли|show|send)\w*"
                     r"(?:\W+\w+){0,6}?\W+(фото|фотк|картин|малюн|зображ|роботи|намалював|створив|створила|зробив|"
                     r"згенерував|нарисовал|picture|image|photo|drawing|drew|made|created))|^/photos", re.I)
IMPERATIVE_GEN_RE = re.compile(r"\b(намалюй|нарисуй|згенеруй|сгенерируй|створи|зроби|draw me|draw a|generate|create a)\b", re.I)
SHOW_ALL_RE = re.compile(r"\b(всі|усі|все|всех|all)\b", re.I)
GALLERY_MAX = 10           # скільки останніх малюнків надсилати за раз (ліміт альбому Telegram)
FOLLOW_RE = re.compile(r"(\bна ній\b|\bна ньому\b|\bце\b.*\?|що (там|це|за)|хто це|який|яка|яке|скільки|якого кольору|"
                       r"подобає|гарн|красив|what|who|which|how many)", re.I)
GROUPS_RE = re.compile(r"(скільки|хто).{0,30}(груп|учасник|людей у|людей в)", re.I)
VOICE_MAX_SEC = 300
TTS_MAX_CHARS = 1200       # довші відповіді (інструкції, списки) — лише текстом
VOICE_MODES = {"auto": "🎤 голосом — коли ви пишете голосом", "on": "🔊 голосом — завжди", "off": "🔇 лише текстом"}        # довші голосові не розпізнаємо
WEBUI = "http://127.0.0.1:8080"
EDIT_SYSTEM = (
    "You turn a user's request into an English editing instruction for an image-editing AI (FLUX). You SEE the image. "
    "Write one clear instruction describing exactly what to change and what to keep (subject, style, composition). "
    "20-60 words. Set \"safe\": false if the edit asks for nudity, sexual or suggestive content, gore, graphic violence "
    "or hate symbols; otherwise true. Answer ONLY JSON: {\"safe\": true, \"prompt\": \"...\"}")
DRAW_SYSTEM = (
    "You write prompts for a text-to-image AI (FLUX) in a family-friendly Telegram bot. Turn the user's request "
    "(any language) into one detailed English description of the image: subject, setting, composition, lighting, "
    "style (photo / illustration / etc.), colours. 40-100 words. If text must appear in the image, quote it verbatim. "
    "Decide the shape. Set \"safe\": false if the request asks for nudity, sexual or suggestive content, gore, "
    "graphic violence, hate symbols, or a realistic image of a real, named person; otherwise true. "
    'Answer ONLY JSON: {"safe": true, "prompt": "...", "shape": "square|portrait|landscape"}')

sys.path.insert(0, os.path.join(LAI, "router"))
sys.path.insert(0, os.path.join(LAI, "app"))
import telegram_panel as panel  # журнал розмов + сторінка http://127.0.0.1:8099 + сповіщення macOS
try:
    import stats as _stats
except Exception:
    _stats = None

TOKEN = open(os.path.join(DIR, "token")).read().strip()
API = f"https://api.telegram.org/bot{TOKEN}/"
http = requests.Session()
http.trust_env = False     # ігноруємо проксі-змінні (у Local AI для Ollama стоїть «замок» на інтернет)

SYSTEM = """Ти — Local AI, дружній помічник у Telegram. Працюєш локально на комп'ютері свого власника, без хмари. Сьогодні {date}.
- Відповідай мовою співрозмовника (зазвичай українською), просто й по суті. Telegram — тож коротко: зазвичай до 10–15 речень, якщо не просять більше.
- Не вигадуй фактів. Якщо не знаєш або не впевнений — так і скажи. Свіжих новин ти не знаєш (немає інтернету).
- Ти вмієш: відповідати на питання, писати й редагувати тексти, перекладати, пояснювати, допомагати з кодом, описувати фото.
- Ти розумієш голосові повідомлення (їх перетворюють на текст перед тобою; такі позначені «[голосом]»). На голосові відповідай коротко й розмовно (2–5 речень, без списків і таблиць) — твою відповідь озвучать.
- Якщо в повідомленні є картинка — це або фото від співрозмовника, або малюнок, який ти намалював. Відповідай на питання про неї; не описуй картинку, якщо про неї не питали.
- Усі твої малюнки зберігаються. Якщо просять показати попередні малюнки — хай напишуть «покажи мої малюнки» або /photos (ніколи не кажи, що не маєш доступу).
- Щоб змінити намальоване, хай напишуть, що змінити (наприклад, «додай капелюх»).
- Малювати вмієш, але малюнок робить окрема програма: якщо просять картинку — порадь написати «намалюй …» (наприклад, «намалюй кота-космонавта»). Сам у відповіді не описуй, що «намалював».
- Ти НЕ вмієш тут: шукати в інтернеті, керувати комп'ютером, створювати файли. Не обіцяй цього.
- Не допомагай з тим, що може зашкодити людям (зброя, наркотики, злам, шахрайство, переслідування), і не створюй відвертого 18+ контенту.
- Співрозмовника звати {name}."""

MONTHS = ["січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня", "вересня", "жовтня", "листопада", "грудня"]

lock = threading.Lock()
state = {"owner": None, "groups": {}}   # groups: chat_id -> назва
history = {}                            # (chat_id, user_id) -> [{"role","content"}]
jobs = queue.Queue()
pending = [0]                           # скільки запитів у черзі (разом з поточним)
drawn = {}                              # user_id -> [час малюнків] для ліміту на годину
last_img = {}                           # (chat_id, user_id) -> {"b64", "generated", "turn", "ts"} — остання картинка в розмові
_webui_token = [None]


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


_state_mtime = [0.0]


def load_state():
    global state
    try:
        state = json.load(open(STATE))
        state.setdefault("groups", {})
        state.setdefault("allowed", {})
        _state_mtime[0] = os.path.getmtime(STATE)
    except Exception:
        pass


def reload_state_if_changed():
    """Панель Telegram у програмі може змінити власника / дозволені ID — підхоплюємо без перезапуску."""
    try:
        if os.path.getmtime(STATE) != _state_mtime[0]:
            load_state()
    except Exception:
        pass


def save_state():
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)
    _state_mtime[0] = os.path.getmtime(STATE)


def tg(method, **params):
    try:
        r = http.post(API + method, json=params, timeout=70)
        d = r.json()
        if not d.get("ok"):
            log("TG error", method, d.get("description"))
        return d
    except Exception as e:
        log("TG exception", method, e)
        return {"ok": False}


def to_html(md):
    """Мінімальний Markdown → Telegram HTML (жирний, курсив, код)."""
    parts = re.split(r"(```.*?```)", md, flags=re.S)
    out = []
    for p in parts:
        if p.startswith("```") and p.endswith("```"):
            body = re.sub(r"^```[\w+-]*\n?", "", p[:-3])
            out.append("<pre>" + html.escape(body.strip("\n")) + "</pre>")
            continue
        t = html.escape(p)
        t = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", t)
        t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
        t = re.sub(r"(?m)^#{1,6}\s*(.+)$", r"<b>\1</b>", t)
        t = re.sub(r"(?m)^(\s*)[*-]\s+", r"\1• ", t)
        out.append(t)
    return "".join(out)


def send(chat_id, text, reply_to=None):
    chunks, buf = [], ""
    for para in text.split("\n"):
        if len(buf) + len(para) + 1 > 3500:
            chunks.append(buf)
            buf = ""
        buf += para + "\n"
    if buf.strip():
        chunks.append(buf)
    for i, c in enumerate(chunks or ["…"]):
        extra = {"reply_parameters": {"message_id": reply_to, "allow_sending_without_reply": True}} if reply_to and i == 0 else {}
        d = tg("sendMessage", chat_id=chat_id, text=to_html(c), parse_mode="HTML", **extra)
        if not d.get("ok"):  # HTML не пройшов — шлемо простим текстом
            tg("sendMessage", chat_id=chat_id, text=c, **extra)


def is_member(group_id, user_id):
    d = tg("getChatMember", chat_id=group_id, user_id=user_id)
    return d.get("ok") and d["result"].get("status") in ("creator", "administrator", "member", "restricted")


def allowed(chat, user_id):
    if user_id == state.get("owner"):
        return True
    # люди, яких власник дозволив у програмі (панель Telegram → «Дозволені люди»): особисті повідомлення
    if chat["type"] == "private" and str(user_id) in state.get("allowed", {}):
        return True
    if chat["type"] in ("group", "supergroup"):
        return str(chat["id"]) in state["groups"]
    return any(is_member(int(g), user_id) for g in state["groups"])


def ask_ollama(messages):
    try:  # поки FLUX малює, Gemma поруч не влізе в пам'ять (своп, зависання) — чекаємо
        import gpu_guard
        gpu_guard.wait_until(gpu_guard.comfy_busy, max_wait=900)
    except Exception:
        pass
    r = http.post(f"{OLLAMA}/api/chat", json={"model": MODEL, "messages": messages, "stream": False, "think": False,
                                              "keep_alive": "10m", "options": {"num_predict": 1500}}, timeout=900)
    r.raise_for_status()
    return r.json()


def worker():
    while True:
        job = jobs.get()
        try:
            handle(job)
        except Exception as e:
            log("worker error", repr(e))
            panel.record(kind="error", user_id=job["user_id"], name=job["name"], chat=job.get("chat_title", ""),
                         text=job["text"], answer=repr(e)[:300])
            send(job["chat_id"], "😔 Щось пішло не так на боці Local AI. Спробуйте ще раз трохи згодом.", job["msg_id"])
        finally:
            with lock:
                pending[0] -= 1
            panel.set_status(queue=pending[0])
            panel.set_current("")
            jobs.task_done()


def handle(job):
    chat_id, key = job["chat_id"], (job["chat_id"], job["user_id"])
    stop = threading.Event()

    def typing():
        while not stop.is_set():
            tg("sendChatAction", chat_id=chat_id, action="typing")
            stop.wait(4.5)
    threading.Thread(target=typing, daemon=True).start()

    if job.get("voice"):
        panel.set_current(panel.T("🎤 слухає голосове від ", "🎤 listening to a voice message from ") + job["name"])
        heard = transcribe(job["voice"])
        if not heard:
            stop.set()
            send(chat_id, "🎤 Не вдалося розібрати голосове. Спробуйте ще раз або напишіть текстом.", job["msg_id"])
            panel.record(kind="error", user_id=job["user_id"], name=job["name"], chat=job.get("chat_title", ""),
                         text="🎤 голосове", answer="не розпізнано")
            return
        job["text"], job["heard"] = heard, heard
    if job["user_id"] == state.get("owner") and GROUPS_RE.search(job["text"] or "") and state["groups"]:
        stop.set()
        lines = []
        for gid, title in state["groups"].items():
            n = tg("getChatMemberCount", chat_id=int(gid)).get("result")
            lines.append(f"👥 {title}: {n - 1 if isinstance(n, int) else '?'} учасн. (без бота)")
        ans = "Групи з ботом:\n" + "\n".join(lines)
        if job.get("heard"):
            ans = f"🎤 «{job['heard']}»\n\n" + ans
        send(chat_id, ans, job["msg_id"])
        panel.record(kind="chat", user_id=job["user_id"], name=job["name"], chat=job.get("chat_title", ""),
                     text=job["text"], answer=ans)
        return
    li = last_img.get(key)
    if not job.get("image") and job["text"] and SHOW_RE.search(job["text"]) and not IMPERATIVE_GEN_RE.search(job["text"]) \
            or (job["text"] or "").lower().startswith("/photos"):
        stop.set()
        return send_gallery(job)
    if not job.get("image") and job["text"]:
        if is_draw(job["text"]):
            job["draw"] = "gen"
        elif li and li["generated"] and time.time() - li["ts"] < 3600 and EDIT_RE.search(job["text"]):
            job["draw"] = "edit"
    panel.set_current((panel.T("🎨 малює для ", "🎨 drawing for ") if job.get("draw") else panel.T("💬 відповідає ", "💬 answering ")) + job["name"])
    if job.get("draw"):
        try:
            return draw(job, stop)
        finally:
            stop.set()

    def busy_note():
        # попереджаємо ЛИШЕ коли справді чекати довго: зараз малюється картинка (FLUX). Звичайне
        # завантаження моделі (10–30 с) покриває індикатор «друкує…»
        if not stop.wait(3) and busy_reason():
            tg("sendMessage", chat_id=chat_id, text=f"⏳ Local AI зараз {busy_reason()}. Відповім, щойно звільниться.",
               reply_parameters={"message_id": job["msg_id"], "allow_sending_without_reply": True})
    threading.Thread(target=busy_note, daemon=True).start()
    try:
        t = time.localtime()
        sysmsg = SYSTEM.format(date=f"{t.tm_mday} {MONTHS[t.tm_mon - 1]} {t.tm_year} року", name=job["name"])
        user = {"role": "user", "content": ("[голосом] " if job.get("heard") else "") + (job["text"] or "Що на цьому фото?")}
        hist = history.get(key, [])
        li = last_img.get(key)
        if job.get("image"):
            user["images"] = [job["image"]]
            last_img[key] = {"b64": job["image"], "generated": False, "turn": len(hist), "ts": time.time()}
        elif li and time.time() - li["ts"] < 3600 and (REF_RE.search(job["text"]) or (
                len(hist) - li["turn"] <= 0 and FOLLOW_RE.search(job["text"]))):
            # питають про щойно надіслане / намальоване — показуємо Gemma цю картинку ще раз
            user["images"] = [li["b64"]]
        t0 = time.time()
        d = ask_ollama([{"role": "system", "content": sysmsg}] + hist + [user])
        answer = (d.get("message") or {}).get("content", "").strip() or "…"
        if _stats:
            try:
                _stats.log_ollama("telegram", d, time.time() - t0)
            except Exception:
                pass
        hist = hist + [{"role": "user", "content": user["content"] + (" [фото]" if job.get("image") else "")},
                       {"role": "assistant", "content": answer}]
        history[key] = hist[-HISTORY_TURNS * 2:]
    finally:
        stop.set()
    mode = voice_mode(job["user_id"])
    voiced = False
    if mode == "on" or (mode == "auto" and job.get("heard")):
        voiced = send_voice(chat_id, answer, job["msg_id"])  # спершу голосове, під ним — той самий текст
    if job.get("heard"):
        answer = f"🎤 «{job['heard']}»\n\n" + answer
    send(chat_id, answer, None if voiced else job["msg_id"])
    panel.record(kind="photo" if job.get("image") else "chat", user_id=job["user_id"], name=job["name"],
                 username=job.get("username", ""), chat=job.get("chat_title", ""), text=job["text"],
                 _photo=job.get("image") if isinstance(job.get("image"), str) else None,
                 answer=answer[:3000], seconds=round(time.time() - t0))
    log(f"answered {job['name']} in {time.time() - t0:.0f}s")


def _webui_auth(force=False):
    if force or not _webui_token[0]:
        _webui_token[0] = http.post(f"{WEBUI}/api/v1/auths/signin", json={"email": "", "password": ""}, timeout=20).json()["token"]
    return _webui_token[0]


def transcribe(file_id):
    """Голосове з Telegram → текст через Whisper Open WebUI (OGG/Opus підтримується напряму)."""
    try:
        f = tg("getFile", file_id=file_id)
        if not f.get("ok"):
            return ""
        raw = http.get(f"https://api.telegram.org/file/bot{TOKEN}/{f['result']['file_path']}", timeout=60).content
        try:
            import gpu_guard
            gpu_guard.wait_until(gpu_guard.comfy_busy, max_wait=900)  # Whisper поруч із FLUX — своп
        except Exception:
            pass
        for attempt in (0, 1):
            r = http.post(f"{WEBUI}/api/v1/audio/transcriptions", headers={"Authorization": "Bearer " + _webui_auth(attempt == 1)},
                          files={"file": ("voice.ogg", raw, "audio/ogg")}, timeout=300)
            if r.status_code != 401:
                break
        d = r.json()
        # Open WebUI зберігає копію аудіо в кеші — прибираємо (приватність)
        fn = os.path.basename(str(d.get("filename") or ""))
        if fn:
            base = os.path.join(LAI, "data", "webui", "cache", "audio", "transcriptions", os.path.splitext(fn)[0])
            for ext in (os.path.splitext(fn)[1], ".json"):
                try:
                    os.remove(base + ext)
                except Exception:
                    pass
        return (d.get("text") or "").strip()
    except Exception as e:
        log("transcribe error", repr(e))
        return ""


def busy_reason():
    try:
        import gpu_guard
        if gpu_guard.comfy_busy():
            return "малює картинку (1–3 хв)"
    except Exception:
        pass
    return ""


def my_images(uid, name, everyone=False):
    """Малюнки людини (з журналу панелі) — найновіші першими. Власник може попросити «всі»."""
    out = []
    for e in reversed(list(panel._events)):
        if e.get("kind") in ("draw", "edit") and e.get("image") and (everyone or e.get("user_id") == uid):
            path = os.path.join(IMG_DIR, e["image"])
            if os.path.isfile(path) and path not in out:
                out.append(path)
    if uid == state.get("owner"):  # малюнки власника, зроблені до появи журналу
        safe = re.sub(r"[^\w-]", "", name)[:30] or "user"
        try:
            old = sorted((os.path.join(IMG_DIR, f) for f in os.listdir(IMG_DIR) if everyone or f.endswith(f"_{safe}.png")),
                         key=os.path.getmtime, reverse=True)
            out += [p for p in old if p not in out]
        except FileNotFoundError:
            pass
    return sorted(out, key=os.path.getmtime, reverse=True)


def send_gallery(job):
    chat_id, uid = job["chat_id"], job["user_id"]
    everyone = uid == state.get("owner") and bool(SHOW_ALL_RE.search(job["text"]))
    imgs = my_images(uid, job["name"], everyone)
    if not imgs:
        return send(chat_id, "У вас ще немає малюнків. Напишіть, наприклад, «намалюй кота-космонавта» 🎨", job["msg_id"])
    pick = imgs[:GALLERY_MAX]
    if len(pick) == 1:
        send_photo(chat_id, open(pick[0], "rb").read(), "🖼 Ваш малюнок", job["msg_id"])
    else:
        media, files = [], {}
        for i, pth in enumerate(pick):
            media.append({"type": "photo", "media": f"attach://p{i}"})
            files[f"p{i}"] = (f"p{i}.png", open(pth, "rb").read(), "image/png")
        media[0]["caption"] = (f"🖼 Останні {len(pick)} з {len(imgs)}" if len(imgs) > len(pick) else f"🖼 Ваші малюнки ({len(pick)})")
        try:
            r = http.post(API + "sendMediaGroup", data={"chat_id": str(chat_id), "media": json.dumps(media),
                          "reply_parameters": json.dumps({"message_id": job["msg_id"], "allow_sending_without_reply": True})},
                          files=files, timeout=180).json()
            if not r.get("ok"):
                log("TG error sendMediaGroup", r.get("description"))
        except Exception as e:
            log("TG exception sendMediaGroup", e)
    # остання картинка знову «в руках» бота: про неї можна спитати або змінити
    last_img[(chat_id, uid)] = {"b64": base64.b64encode(open(pick[0], "rb").read()).decode(), "generated": True,
                                "turn": len(history.get((chat_id, uid), [])), "ts": time.time()}
    panel.record(kind="gallery", user_id=uid, name=job["name"], username=job.get("username", ""), chat=job.get("chat_title", ""),
                 text=job["text"], answer=f"надіслано {len(pick)} з {len(imgs)}")


def is_draw(text):
    t = text.lower()
    if not t or HOWTO_RE.search(t):
        return False
    return t.startswith("/draw") or any(w in t for w in GEN_WORDS) or bool(GEN_RE.search(t))


def _tts_voice(lang):
    """Найкращий установлений голос macOS для мови: покращений/преміум, якщо є (Леся / Samantha)."""
    try:
        out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return "Lesya" if lang == "uk" else "Samantha"
    want = "uk_UA" if lang == "uk" else "en_US"
    names = [ln.split(want)[0].strip() for ln in out.splitlines() if f" {want} " in ln or f" {want}\t" in ln]
    pref = "Lesya" if lang == "uk" else "Samantha"
    names.sort(key=lambda n: (pref not in n, not re.search(r"premium|enhanced|покращ|преміум", n, re.I)))
    return names[0] if names else pref


def speakable(text):
    """Текст для озвучення: без Markdown, емодзі й посилань. None — якщо голосом незручно (код, задовго)."""
    if "```" in text or len(text) > TTS_MAX_CHARS:
        return None
    t = re.sub(r"https?://\S+", "", text)
    t = re.sub(r"[`*_#>|~]", "", t)
    t = re.sub(r"(?m)^\s*[-•]\s+", "", t)
    t = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", t)
    t = re.sub(r"\s+\n", "\n", t).strip()
    return t or None


def tts_ogg(text):
    """macOS say → OGG/Opus (формат голосових Telegram). Повертає (байти, секунди) або (None, 0)."""
    import tempfile
    import av
    latin = len(re.findall(r"[A-Za-z]", text))
    lang = "en" if latin > len(re.findall(r"[А-Яа-яІіЇїЄєҐґ]", text)) else "uk"
    d = tempfile.mkdtemp(prefix="lai_tts_")
    aiff, ogg = os.path.join(d, "a.aiff"), os.path.join(d, "a.ogg")
    try:
        txt = os.path.join(d, "t.txt")
        with open(txt, "w", encoding="utf-8") as f:
            f.write(text)
        subprocess.run(["say", "-v", _tts_voice(lang), "-f", txt, "-o", aiff], check=True, timeout=120)
        inp = av.open(aiff)
        out = av.open(ogg, "w", format="ogg")
        st = out.add_stream("libopus", rate=48000)
        st.layout = "mono"
        rs = av.AudioResampler(format="s16", layout="mono", rate=48000)
        dur = 0.0
        for fr in inp.decode(audio=0):
            dur += fr.samples / fr.sample_rate
            for r in rs.resample(fr):
                for pk in st.encode(r):
                    out.mux(pk)
        for pk in st.encode(None):
            out.mux(pk)
        out.close()
        inp.close()
        return open(ogg, "rb").read(), int(dur + 0.5)
    except Exception as e:
        log("tts error", repr(e))
        return None, 0
    finally:
        for f_ in os.listdir(d):
            os.remove(os.path.join(d, f_))
        os.rmdir(d)


def voice_mode(uid):
    return state.get("voice", {}).get(str(uid), "auto")


def send_voice(chat_id, text, reply_to=None):
    """Озвучити відповідь і надіслати голосовим. True — якщо надіслано."""
    t = speakable(text)
    if not t:
        return False
    tg("sendChatAction", chat_id=chat_id, action="record_voice")
    ogg, dur = tts_ogg(t)
    if not ogg:
        return False
    data = {"chat_id": str(chat_id), "duration": str(dur)}
    if reply_to:
        data["reply_parameters"] = json.dumps({"message_id": reply_to, "allow_sending_without_reply": True})
    try:
        r = http.post(API + "sendVoice", data=data, files={"voice": ("answer.ogg", ogg, "audio/ogg")}, timeout=120).json()
        if not r.get("ok"):
            log("TG error sendVoice", r.get("description"))
        return bool(r.get("ok"))
    except Exception as e:
        log("TG exception sendVoice", e)
        return False


def send_photo(chat_id, png, caption, reply_to=None):
    data = {"chat_id": str(chat_id), "caption": caption[:1000]}
    if reply_to:
        data["reply_parameters"] = json.dumps({"message_id": reply_to, "allow_sending_without_reply": True})
    try:
        r = http.post(API + "sendPhoto", data=data, files={"photo": ("image.png", png, "image/png")}, timeout=120).json()
        if not r.get("ok"):
            log("TG error sendPhoto", r.get("description"))
        return r.get("ok")
    except Exception as e:
        log("TG exception sendPhoto", e)
        return False


def save_image(png, name):
    """Зберегти в File/Telegram і тримати папку в межах IMG_LIMIT (видаляємо найстаріші)."""
    os.makedirs(IMG_DIR, exist_ok=True)
    safe = re.sub(r"[^\w-]", "", name)[:30] or "user"
    path = os.path.join(IMG_DIR, time.strftime("%Y-%m-%d_%H-%M-%S") + f"_{safe}.png")
    with open(path, "wb") as f:
        f.write(png)
    files = sorted((os.path.join(IMG_DIR, x) for x in os.listdir(IMG_DIR) if x.lower().endswith((".png", ".jpg"))),
                   key=os.path.getmtime)
    total = sum(os.path.getsize(x) for x in files)
    while total > IMG_LIMIT and len(files) > 1:
        old = files.pop(0)
        total -= os.path.getsize(old)
        os.remove(old)
    return path


def draw(job, stop):
    chat_id, uid, text = job["chat_id"], job["user_id"], job["text"]
    reply = job["msg_id"]
    text = re.sub(r"^/draw\S*\s*", "", text).strip()
    key = (chat_id, uid)
    edit = job.get("draw") == "edit" and key in last_img
    src = base64.b64decode(last_img[key]["b64"]) if edit else None
    if not text:
        return send(chat_id, "Напишіть, що намалювати: наприклад, «намалюй кота-космонавта на Місяці».", reply)
    now = time.time()
    if uid != state.get("owner"):
        recent = [t for t in drawn.get(uid, []) if now - t < 3600]
        if len(recent) >= DRAW_PER_HOUR:
            panel.record(kind="limit", user_id=uid, name=job["name"], username=job.get("username", ""), chat=job.get("chat_title", ""), text=text)
            return send(chat_id, f"⏳ Ліміт — {DRAW_PER_HOUR} малюнків на годину. Спробуйте трохи згодом.", reply)
    if BLOCK_RE.search(text):
        panel.record(kind="refused", user_id=uid, name=job["name"], username=job.get("username", ""), chat=job.get("chat_title", ""), text=text)
        return send(chat_id, "🙅 Такого я не малюю. Спробуйте щось інше 🙂", reply)
    import gpu_guard
    import comfy_client
    if not comfy_client.is_up():
        return send(chat_id, "😔 Малювання зараз недоступне (генератор вимкнений). Спробуйте пізніше.", reply)

    def upload_action():
        while not stop.is_set():
            tg("sendChatAction", chat_id=chat_id, action="upload_photo")
            stop.wait(4.5)
    threading.Thread(target=upload_action, daemon=True).start()
    if gpu_guard.comfy_busy() or gpu_guard.pi_running():
        send(chat_id, "⏳ Local AI зараз зайнятий іншим завданням — почну малювати, щойно звільниться.", reply)
    gpu_guard.wait_until(lambda: gpu_guard.comfy_busy() or gpu_guard.pi_running(), max_wait=1800)
    t0 = time.time()
    # 1) Gemma пише англійський опис для FLUX і перевіряє, чи запит безпечний (для зміни — дивиться на картинку)
    try:
        umsg = {"role": "user", "content": text}
        if edit:
            umsg["images"] = [last_img[key]["b64"]]
        r = http.post(f"{OLLAMA}/api/chat", json={
            "model": MODEL, "stream": False, "think": False, "format": "json", "keep_alive": 0,
            "options": {"temperature": 0.4},
            "messages": [{"role": "system", "content": EDIT_SYSTEM if edit else DRAW_SYSTEM}, umsg]}, timeout=300)
        d = json.loads(r.json()["message"]["content"])
    except Exception as e:
        log("draw prompt error", repr(e))
        d = {"safe": True, "prompt": text, "shape": "square"}
    prompt = str(d.get("prompt") or text)
    if d.get("safe") is False or BLOCK_RE.search(prompt):
        log(f"draw refused for {job['name']}: {text[:80]}")
        panel.record(kind="refused", user_id=uid, name=job["name"], username=job.get("username", ""), chat=job.get("chat_title", ""), text=text)
        return send(chat_id, "🙅 Такого я не малюю. Спробуйте щось інше 🙂", reply)
    # 2) FLUX: спершу звільняємо пам'ять від Gemma (разом не влазять у 16 ГБ)
    gpu_guard.free_ollama()
    try:
        if edit:
            png = comfy_client.edit(src, prompt, 0.7, None, 900, "flux2")
        else:
            png = comfy_client.generate(prompt, d.get("shape") if d.get("shape") in ("square", "portrait", "landscape") else "square",
                                        None, 900, "flux2")
    finally:
        gpu_guard.free_comfy()
    sec = time.time() - t0
    drawn.setdefault(uid, []).append(now)
    drawn[uid] = [t for t in drawn[uid] if now - t < 3600]
    img = os.path.basename(save_image(png, job["name"]))
    # запам'ятовуємо малюнок: про нього можна спитати («що на ньому?») або змінити («додай капелюх»)
    hist = history.get(key, []) + [
        {"role": "user", "content": (f"[голосове] {text}" if job.get("heard") else text)},
        {"role": "assistant", "content": ("Я змінив картинку і надіслав її. " if edit else "Я намалював картинку і надіслав її. ")
                                         + "Що на ній (англ. опис для генератора): " + prompt}]
    history[key] = hist[-HISTORY_TURNS * 2:]
    last_img[key] = {"b64": base64.b64encode(png).decode(), "generated": True, "turn": len(history[key]), "ts": time.time()}
    panel.record(kind="edit" if edit else "draw", user_id=uid, name=job["name"], username=job.get("username", ""), chat=job.get("chat_title", ""),
                 text=text, answer=prompt, image=img, seconds=round(sec))
    if _stats:
        try:
            _stats.log("image_gen", "telegram/flux2", seconds=sec, images=1)
        except Exception:
            pass
    stop.set()
    cap = (f"🎤 «{job['heard']}»\n" if job.get("heard") else "") + ("✏️ Змінено" if edit else "🎨 Готово") + f" за {int(sec)} с"
    send_photo(chat_id, png, cap + "\nМожна спитати, що на ній, або попросити змінити (наприклад, «додай капелюх»).", reply)
    log(f"drew for {job['name']} in {sec:.0f}s: {text[:60]}")


def on_member_update(u):
    """Бота додали в групу / видалили з неї."""
    reload_state_if_changed()
    chat, who, new = u["chat"], u["from"]["id"], u["new_chat_member"]["status"]
    gid = str(chat["id"])
    if new in ("member", "administrator"):
        if who == state.get("owner"):
            state["groups"][gid] = chat.get("title", gid)
            save_state()
            tg("sendMessage", chat_id=chat["id"], text="👋 Привіт! Я Local AI — працюю на комп'ютері власника групи.\n"
               "Щоб спитати, згадайте мене (@" + BOT["username"] + " питання) або відповідайте на моє повідомлення. "
               "Можна надіслати фото з питанням. /new — почати розмову заново.")
            log("added to group", chat.get("title"))
        else:
            tg("sendMessage", chat_id=chat["id"], text="Мене може додавати в групи лише мій власник. До побачення 👋")
            tg("leaveChat", chat_id=chat["id"])
    elif new in ("left", "kicked") and gid in state["groups"]:
        state["groups"].pop(gid, None)
        save_state()


_denied_at = {}


def on_message(m):
    reload_state_if_changed()
    chat, frm = m["chat"], m.get("from") or {}
    uid, name = frm.get("id"), frm.get("first_name") or "друже"
    text = (m.get("text") or m.get("caption") or "").strip()
    private = chat["type"] == "private"
    if chat["type"] not in ("private", "group", "supergroup") or frm.get("is_bot"):
        return
    # в групі відповідаємо лише на згадку, відповідь на наше повідомлення або команду
    if not private:
        mention = "@" + BOT["username"].lower()
        replied = ((m.get("reply_to_message") or {}).get("from") or {}).get("id") == BOT["id"]
        if mention not in text.lower() and not replied and not text.startswith("/"):
            return
        text = re.sub(re.escape("@" + BOT["username"]), "", text, flags=re.I).strip()

    cmd = text.split()[0].lower() if text.startswith("/") else ""
    if cmd.startswith("/start") and private and not state.get("owner"):
        state["owner"] = uid
        save_state()
        send(chat["id"], f"✅ {name}, ви — власник цього бота.\n\nЩоб друзі теж могли ним користуватись: створіть групу, "
             "додайте туди мене й друзів. Учасники ваших груп можуть писати мені і в групі (через @згадку), і в особисті.\n\n"
             "/new — почати розмову заново\n/status — стан і черга")
        log("owner set", uid, name)
        return
    if not allowed(chat, uid):
        if private:
            send(chat["id"], "🔒 Це приватний бот. Попросіть його власника дозволити вам писати "
                 f"(ваш Telegram ID: {uid}) або додати вас у групу з ботом.")
            if time.time() - _denied_at.get(uid, 0) > 600:  # у панелі програми — з кнопкою «Дозволити»
                _denied_at[uid] = time.time()
                panel.record(kind="denied", user_id=uid, name=name, username=frm.get("username") or "", chat="", text=text[:300])
        return
    if cmd.startswith("/start") or cmd.startswith("/help"):
        send(chat["id"], f"Привіт, {name}! Я Local AI 🤖 — працюю на комп'ютері друга, без хмари.\n"
             "Пишіть питання, надсилайте голосові або фото з підписом. Відповідь займає 10–60 с.\n"
             "🎤 На голосові відповідаю голосом (/voice — змінити).\n"
             "🎨 Щоб намалювати картинку — напишіть «намалюй …» (≈1–2 хв).\n/new — почати розмову заново")
        return
    if cmd.startswith("/voice"):
        arg = text.split()[1].lower() if len(text.split()) > 1 else ""
        cur = voice_mode(uid)
        new = {"on": "on", "так": "on", "увімк": "on", "off": "off", "ні": "off", "вимк": "off", "auto": "auto", "авто": "auto"}.get(arg)
        if not new:  # без аргументу — по колу: auto → on → off → auto
            new = {"auto": "on", "on": "off", "off": "auto"}[cur]
        state.setdefault("voice", {})[str(uid)] = new
        save_state()
        send(chat["id"], f"Відповіді: {VOICE_MODES[new]}.\n\n/voice — перемкнути далі ("
             + " → ".join(VOICE_MODES[k].split(' — ')[0] + ' ' + k for k in ("auto", "on", "off")) + ")", m["message_id"])
        return
    if cmd.startswith("/new"):
        history.pop((chat["id"], uid), None)
        send(chat["id"], "🧹 Почали заново.", m["message_id"])
        return
    if cmd.startswith("/status"):
        send(chat["id"], f"🟢 Працюю. У черзі: {pending[0]}. Груп: {len(state['groups'])}.")
        return
    if cmd and not cmd.startswith(("/draw", "/photos")):
        return

    image = None
    if m.get("photo"):
        f = tg("getFile", file_id=m["photo"][-1]["file_id"])
        if f.get("ok"):
            raw = http.get(f"https://api.telegram.org/file/bot{TOKEN}/{f['result']['file_path']}", timeout=60).content
            image = base64.b64encode(raw).decode()
    voice = None
    v = m.get("voice") or m.get("audio") or m.get("video_note")
    if v:
        if (v.get("duration") or 0) > VOICE_MAX_SEC:
            send(chat["id"], f"🎤 Голосове задовге — до {VOICE_MAX_SEC // 60} хв, будь ласка.", m["message_id"])
            return
        voice = v["file_id"]
    if not text and not image and not voice:
        return
    title = "" if private else chat.get("title", "")
    panel.incoming(uid, name, text or ("🎤 голосове" if voice else ""), title)
    with lock:
        if pending[0] >= MAX_QUEUE:
            send(chat["id"], "⏳ Зараз забагато запитів. Спробуйте за кілька хвилин.", m["message_id"])
            return
        pending[0] += 1
        pos = pending[0]
    if pos > 1:
        send(chat["id"], f"⏳ Ви в черзі: {pos}-й. Відповім, щойно звільнюсь.", m["message_id"])
    panel.set_status(queue=pending[0])
    jobs.put({"chat_id": chat["id"], "user_id": uid, "name": name, "text": text, "image": image, "msg_id": m["message_id"],
              "voice": voice, "chat_title": title, "username": frm.get("username") or ""})


def main():
    global BOT
    load_state()
    me = tg("getMe")
    if not me.get("ok"):
        log("Невірний токен або немає інтернету — вихід")
        sys.exit(1)
    BOT = me["result"]
    tg("setMyCommands", commands=[{"command": "draw", "description": "Намалювати картинку: /draw кіт-космонавт"},
                                  {"command": "photos", "description": "Показати мої малюнки"},
                                  {"command": "voice", "description": "Відповіді голосом: авто / завжди / ні"},
                                  {"command": "new", "description": "Почати розмову заново"},
                                  {"command": "status", "description": "Стан і черга"},
                                  {"command": "help", "description": "Як користуватись"}])
    log("bot started as @" + BOT["username"], "owner:", state.get("owner"))
    panel.start()
    panel.set_status(bot=BOT["username"], last_poll=time.time())  # getMe щойно пройшов — зв'язок є
    threading.Thread(target=worker, daemon=True).start()
    offset = None
    while True:
        d = tg("getUpdates", offset=offset, timeout=50, allowed_updates=["message", "my_chat_member"])
        if not d.get("ok"):
            time.sleep(5)
            continue
        panel.set_status(last_poll=time.time())
        for u in d["result"]:
            offset = u["update_id"] + 1
            try:
                if "my_chat_member" in u:
                    on_member_update(u["my_chat_member"])
                elif "message" in u:
                    on_message(u["message"])
            except Exception as e:
                log("update error", repr(e))


if __name__ == "__main__":
    main()
