# Шаблон 3D-гри в стилі PS1 на Ursina: рівень із карти, текстури FLUX, вороги-спрайти, стрільба, HUD.
import os
from pathlib import Path
from ursina import *
from ursina.prefabs.first_person_controller import FirstPersonController
from ursina.shaders.screenspace_shaders.pixelation_shader import pixelation_shader

HERE = os.path.dirname(os.path.abspath(__file__))
TEST = bool(os.environ.get("GAMECHECK"))          # перевірка без вікна: одразу гра, без меню
Texture.default_filtering = None                   # PS1: пікселі текстур без згладжування

app = Ursina(title="PS1 test", borderless=False, development_mode=False)
window.color = color.rgb32(10, 10, 18)
camera.shader = pixelation_shader                  # PS1: низька роздільність усього кадру
scene.fog_density = 0.035; scene.fog_color = color.rgb32(10, 10, 18)   # PS1: туман ховає далечінь


def tex(name, fallback=None):
    """Текстура з textures/<name>.png (намальована FLUX) або запасний варіант."""
    p = os.path.join(HERE, "textures", name + ".png")
    return Texture(Path(p)) if os.path.exists(p) else fallback     # load_texture() не приймає повний шлях


def sprite(name):
    p = os.path.join(HERE, "sprites", name + ".png")
    return Texture(Path(p)) if os.path.exists(p) else None


# Рівень: 1 — стіна, 0 — прохід, E — ворог, P — гравець. MAP[рядок][стовпець] = MAP[z][x]
MAP = [
    "1111111111",
    "1P00001001",
    "1011001001",
    "1000000E01",
    "1001110001",
    "1E00000001",
    "1111111111",
]
wall_tex, floor_tex = tex("brick", "brick"), tex("stone", "white_cube")
Entity(model="plane", scale=(len(MAP[0]), 1, len(MAP)), position=(len(MAP[0]) / 2 - .5, 0, len(MAP) / 2 - .5),
       texture=floor_tex, texture_scale=(len(MAP[0]), len(MAP)), collider="box")
Entity(model="plane", scale=(len(MAP[0]), 1, len(MAP)), position=(len(MAP[0]) / 2 - .5, 2, len(MAP) / 2 - .5),
       rotation_x=180, color=color.rgb32(40, 40, 50))  # стеля
enemies, start = [], (1, 1)
for z, row in enumerate(MAP):
    for x, ch in enumerate(row):
        if ch == "1":
            Entity(model="cube", position=(x, 1, z), scale=(1, 2, 1), texture=wall_tex, collider="box")
        elif ch == "E":
            img = sprite("enemy")
            e = Entity(model="quad", position=(x, .7, z), scale=1.2, billboard=True, collider="box",
                       texture=img, color=color.white if img else color.red,
                       double_sided=True)   # billboard повертає до камери ЗВОРОТНИЙ бік — без цього ворога не видно
            e.hp = 3
            enemies.append(e)
        elif ch == "P":
            start = (x, z)

player = FirstPersonController(position=(start[0], 0, start[1]), speed=3)
player.camera_pivot.y = 1.1      # очі на висоті 1.1 (стіни — 2, стеля — 2)
camera.clip_plane_near = 0.02    # впритул до стіни вона не «зникає»
player.cursor.visible = False
hp, ammo = 100, 30
hud = Text(text="", position=(-.85, -.42), scale=1.2, color=color.yellow)
Text(text="+", origin=(0, 0), scale=2)   # приціл
if TEST:
    mouse.locked = False


def shoot():
    global ammo
    if ammo <= 0:
        return
    ammo -= 1
    hit = raycast(camera.world_position, camera.forward, distance=30, ignore=[player])
    if hit.hit and getattr(hit.entity, "hp", None) is not None:
        hit.entity.hp -= 1
        hit.entity.blink(color.red, duration=.15)
        if hit.entity.hp <= 0:
            enemies.remove(hit.entity)
            destroy(hit.entity)


def input(key):
    if key in ("left mouse down", "space"):
        shoot()
    if key == "escape" and not TEST:
        application.quit()


def is_wall(x, z):
    cx, cz = int(round(x)), int(round(z))
    return not (0 <= cz < len(MAP) and 0 <= cx < len(MAP[0])) or MAP[cz][cx] == "1"


def blocked(x, z, r=0.3):
    """Чи впирається ворог «товщиною» r у стіну (перевіряємо 4 краї, а не лише центр)."""
    return any(is_wall(x + dx, z + dz) for dx, dz in ((r, 0), (-r, 0), (0, r), (0, -r)))


def next_cell(fx, fz, tx, tz):
    """Пошук шляху лабіринтом (BFS): наступна клітинка на шляху від (fx, fz) до (tx, tz)."""
    from collections import deque
    start, goal = (fx, fz), (tx, tz)
    prev, q = {start: None}, deque([start])
    while q:
        c = q.popleft()
        if c == goal:
            break
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (c[0] + dx, c[1] + dz)
            if n not in prev and not is_wall(*n):
                prev[n] = c
                q.append(n)
    if goal not in prev:
        return None
    c = goal
    while prev[c] and prev[c] != start:
        c = prev[c]
    return c


def update():
    global hp
    dt = min(time.dt, 0.05)   # перший кадр «довгий» (завантаження) — без обмеження вороги телепортуються до гравця
    pc = (int(round(player.x)), int(round(player.z)))
    for e in enemies:
        d = distance_xz(e, player)
        if 1.2 < d < 8:   # чує гравця — іде до нього ЛАБІРИНТОМ, обходячи стіни
            ec = (int(round(e.x)), int(round(e.z)))
            nc = pc if ec == pc else next_cell(ec[0], ec[1], pc[0], pc[1])
            if nc is None:
                continue
            target = Vec3(nc[0], e.y, nc[1]) if nc != pc else Vec3(player.x, e.y, player.z)
            step = (target - e.position).normalized() * dt * 1.2
            if not blocked(e.x + step.x, e.z):
                e.x += step.x
            if not blocked(e.x, e.z + step.z):
                e.z += step.z
        elif d <= 1.2:
            hp -= 10 * dt
    hud.text = f"HP {int(hp)}   Набої {ammo}   Ворогів {len(enemies)}"


app.run()
