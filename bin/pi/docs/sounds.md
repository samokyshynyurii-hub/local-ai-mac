# Звуки для ігор — шпаргалка для Pi

Два джерела (обидва безкоштовні й без інтернету):

## 1. Ретро-звуки кодом — команда `sfx`
`sfx ТИП папка/sounds/назва.wav` або `sfx all папка/sounds/` (усі типи одразу).
Типи: shot laser hit explosion pickup powerup coin step hurt death door blip select win lose alarm.

## 2. Готові звуки (CC0, можна вільно використовувати) — у `~/Local AI/bin/pi/assets/sounds/`
КОПІЮЙ потрібні файли в папку гри (`cp ... папка/sounds/`), не посилайся на них напряму.
- `kenney_digital/` (космос/аркада): laser1–9, phaserUp1–7, phaserDown1–3, powerUp1–12, zap1–2, phaseJump1–5, pepSound1–5, spaceTrash1–5, highUp, highDown, lowDown, threeTone1–2, twoTone1–2, tone1
- `kenney_rpg/OGG/` (світ): footstep00–09, doorOpen_1–2, doorClose_1–4, creak1–3, metalClick, metalLatch, metalPot1–3, handleCoins, handleCoins2, drawKnife1–3, knifeSlice, knifeSlice2, chop, cloth1–4, bookOpen, bookClose, bookFlip1–3
- `cc0_100sfx/` (різне): shot_01–02, explosion, hit_01–04, slam_01–07, metal_01–12, door_open, door_close_01–04, key_open_01–02, switch_01–02, gong_01–02, bell_01–03, glass_01–05, spring_01–09, weird_01–05, machine_01–03
Подивитися точні назви: `ls ~/Local\ AI/bin/pi/assets/sounds/<папка>`

## pygame
```python
pygame.mixer.init()   # ПІСЛЯ pygame.init(); якщо звуку немає (перевірка без вікна) — гра не має падати:
def load_snd(name):
    p = os.path.join(HERE, "sounds", name)
    try:
        return pygame.mixer.Sound(p) if os.path.exists(p) else None
    except Exception:
        return None
SND = {"shot": load_snd("shot.wav"), "step": load_snd("footstep00.ogg")}
if SND["shot"]: SND["shot"].play()
```
Музика фоном: `pygame.mixer.music.load(шлях); pygame.mixer.music.play(-1)`; гучність `.set_volume(0.0–1.0)` — додай її в налаштування.

## Ursina (3D)
`Audio("повний/шлях")` НЕ працює. Так:
```python
from panda3d.core import Filename
def sfx(name):
    p = os.path.join(HERE, "sounds", name)
    return Audio(loader.loadSfx(Filename.fromOsSpecific(p)), autoplay=False) if os.path.exists(p) else None
```
Відтворення: `snd.play()`.

## Поради
- Не грай той самий звук щокадру: кроки — раз на 0.4 с під час руху; «біль» — не частіше ніж раз на 0.8 с.
- Тихіше фонові (0.3–0.5), гучніше важливі (постріл, влучання).
