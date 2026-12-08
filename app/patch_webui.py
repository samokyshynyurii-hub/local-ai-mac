"""Невеликі правки Open WebUI для Local AI (повторно застосовуються при кожному запуску — переживають оновлення).
Голос (Whisper): мова й підказка беруться з app/lang.txt при кожному розпізнаванні —
кнопка мови перемикає диктування одразу, без перезапуску."""
import glob, os
LAI = os.path.expanduser("~/Local AI")
HELPER = '''# Local AI: мова голосу = поточна мова програми (app/lang.txt) — перемикається без перезапуску
_LAI_PROMPT = {
    'en': 'Hello. This is a conversation in English.',
    'uk': 'Привіт. Це розмова українською мовою: відкрий Chrome, знайди на YouTube, намалюй, напиши лист.',
}


def _lai_lang():
    try:
        with open(os.path.join(os.path.expanduser('~/Local AI'), 'app', 'lang.txt')) as f:
            return 'en' if f.read().strip() == 'en' else 'uk'
    except OSError:
        return None


async def _transcribe_whisper('''
for p in glob.glob(LAI + "/webui/venv/lib/python3*/site-packages/open_webui/routers/audio/__init__.py"):
    s = open(p).read()
    if "_lai_lang" in s:
        continue
    s0 = s
    # стара версія правки (лише підказка з env) → прибираємо
    s = s.replace("            # Local AI: підказка, щоб українська писалась кирилицею\n"
                  "            initial_prompt=(os.getenv('WHISPER_INITIAL_PROMPT') or None),\n", "")
    old_mw = "            language=languages[0],\n            multilingual=WHISPER_MULTILINGUAL,\n        )"
    if old_mw in s and s.count("async def _transcribe_whisper(") == 1:
        s = s.replace("async def _transcribe_whisper(", HELPER, 1)
        s = s.replace(old_mw,
                      "            language=(_lai_lang() or languages[0]),\n"
                      "            multilingual=WHISPER_MULTILINGUAL,\n"
                      "            initial_prompt=(_LAI_PROMPT.get(_lai_lang()) or os.getenv('WHISPER_INITIAL_PROMPT') or None),\n"
                      "        )", 1)
        open(p, "w").write(s)
        print("patched", p)
    elif s != s0:
        print("WARN: unexpected layout, not patched", p)
