"""Ретро-звуки, створені КОДОМ (без файлів з інтернету): sfx ТИП файл.wav [--seed N]
Типи: shot laser hit explosion pickup powerup coin step hurt death door blip select win lose alarm
Приклад: sfx shot base_game/sounds/shot.wav     ·    sfx all base_game/sounds/   (усі типи в папку)
Звук ~0.1–1.5 с, 22050 Гц, моно. Тільки стандартна бібліотека Python."""
import math, os, random, struct, sys, wave

SR = 22050


def env(i, n, a=0.005, r=0.6):
    t = i / SR; dur = n / SR
    att = min(1.0, t / a) if a else 1.0
    rel = max(0.0, 1 - max(0.0, t - dur * (1 - r)) / (dur * r)) if r else 1.0
    return att * rel


def tone(freq_fn, dur, wave_="square", vol=0.5, noise=0.0, a=0.005, r=0.6):
    n = int(SR * dur); out = []; ph = 0.0
    for i in range(n):
        f = freq_fn(i / n); ph += 2 * math.pi * f / SR
        if wave_ == "square": s = 1.0 if math.sin(ph) >= 0 else -1.0
        elif wave_ == "saw": s = 2 * ((ph / (2 * math.pi)) % 1) - 1
        elif wave_ == "tri": s = 2 * abs(2 * ((ph / (2 * math.pi)) % 1) - 1) - 1
        else: s = math.sin(ph)
        if noise: s = s * (1 - noise) + random.uniform(-1, 1) * noise
        out.append(s * vol * env(i, n, a, r))
    return out


def seq(*parts): return [x for p in parts for x in p]


def make(kind):
    if kind == "shot": return tone(lambda p: 900 * (1 - p) + 120, .18, "square", .45, noise=.55, r=.9)
    if kind == "laser": return tone(lambda p: 1600 * (1 - p) ** 2 + 200, .25, "saw", .4, r=.8)
    if kind == "hit": return tone(lambda p: 180 - 120 * p, .12, "square", .55, noise=.35, r=.9)
    if kind == "explosion": return tone(lambda p: 90 - 60 * p, 1.0, "sine", .6, noise=.85, a=.002, r=.95)
    if kind == "pickup": return seq(tone(lambda p: 660, .07, "square", .35, r=.2), tone(lambda p: 990, .12, "square", .35, r=.7))
    if kind == "powerup": return seq(*[tone(lambda p, f=f: f, .07, "tri", .45, r=.3) for f in (392, 523, 659, 784, 1046)])
    if kind == "coin": return seq(tone(lambda p: 988, .06, "square", .3, r=.1), tone(lambda p: 1319, .25, "square", .3, r=.9))
    if kind == "step": return tone(lambda p: 70, .07, "sine", .6, noise=.6, a=.001, r=.95)
    if kind == "hurt": return tone(lambda p: 300 - 200 * p, .25, "saw", .45, noise=.2, r=.8)
    if kind == "death": return tone(lambda p: 400 * (1 - p) + 40, 1.2, "saw", .45, noise=.15, r=.7)
    if kind == "door": return seq(tone(lambda p: 110 + 30 * math.sin(p * 40), .5, "saw", .3, noise=.25, r=.4), tone(lambda p: 60, .15, "sine", .6, noise=.7, a=.001, r=.9))
    if kind == "blip": return tone(lambda p: 880, .05, "square", .3, r=.5)
    if kind == "select": return seq(tone(lambda p: 660, .05, "square", .3, r=.3), tone(lambda p: 880, .08, "square", .3, r=.7))
    if kind == "win": return seq(*[tone(lambda p, f=f: f, d, "square", .35, r=.4) for f, d in ((523, .12), (659, .12), (784, .12), (1046, .4))])
    if kind == "lose": return seq(*[tone(lambda p, f=f: f, d, "tri", .45, r=.5) for f, d in ((392, .2), (330, .2), (262, .6))])
    if kind == "alarm": return seq(*[tone(lambda p, f=f: f, .18, "square", .3, r=.1) for f in (880, 660) * 3])
    raise SystemExit(f"Невідомий тип: {kind}. " + __doc__)


TYPES = "shot laser hit explosion pickup powerup coin step hurt death door blip select win lose alarm".split()


def save(kind, path):
    data = make(kind)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, s)) * 32000)) for s in data))
    print(f"OK: {path} ({len(data) / SR:.2f} с)")


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    if "--seed" in sys.argv: random.seed(int(sys.argv[sys.argv.index("--seed") + 1]))
    else: random.seed(1)
    if len(a) < 2: print(__doc__); sys.exit(2)
    if a[0] == "all":
        for k in TYPES: save(k, os.path.join(a[1], k + ".wav"))
    else:
        save(a[0], a[1])
