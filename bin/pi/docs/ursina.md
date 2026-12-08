# 3D-ігри на Ursina (стиль PS1) — шпаргалка для Pi

Коли користувач просить 3D-гру (від першої особи, 3D-світ, «як на PS1»), роби її на **Ursina**, а не на pygame.

## Головне
- Готовий робочий приклад (ПЕРЕВІРЕНИЙ): `~/Local AI/bin/pi/docs/ursina_template.py` — скопіюй у папку проєкту як `game.py` і змінюй:
  `cp ~/Local\ AI/bin/pi/docs/ursina_template.py папка/game.py`
- Python для 3D — ОКРЕМИЙ: `~/Local AI/bin/pi/venv3d/bin/python` (системний python3 не має Ursina).
- Перевірка (ОБОВ'ЯЗКОВО після кожної зміни): `game3dcheck папка/game.py` → має бути «OK». Знімок кадру — `папка/_check3d.png` (видали перед завершенням).
- Ярлик запуску `папка/Запустити.command`:
  ```
  #!/bin/zsh
  cd "$(dirname "$0")" && "$HOME/Local AI/bin/pi/venv3d/bin/python" game.py
  ```
  і `chmod +x папка/Запустити.command`.

## Пастки Ursina 7 (тут модель найчастіше помиляється)
- Кольори 0–255: `color.rgb32(40, 40, 50)`. `color.rgb(...)` приймає 0–1 — з числами 0–255 вийде БІЛЕ.
- Свої картинки: `Texture(Path(повний_шлях))`. `load_texture(повний_шлях)` повертає None (буде білий колір).
- Камера гравця: `player.camera_pivot.y = 1.1` (очі), стіни висотою 2 — інакше дивишся поверх стін.
- `os.environ.get("GAMECHECK")` — якщо є, одразу запускай гру без меню (так працює перевірка).
- Карта: `MAP[рядок][стовпець]` = `MAP[z][x]`; позиція клітинки — `(x, висота, z)`.
- Спрайти-вороги `model="quad", billboard=True` ОБОВ'ЯЗКОВО з `double_sided=True` — інакше їх НЕ ВИДНО (до камери повернутий зворотний бік).
- У `update()` завжди `dt = min(time.dt, 0.05)`: перший кадр триває секунди (завантаження) — без обмеження вороги «телепортуються».
- Вороги не мають проходити крізь стіни: перед кроком перевір клітинку (`is_wall(x, z)` з шаблону), по осях X і Z окремо.
- Звуки: `Audio("повний/шлях")` не працює — `Audio(loader.loadSfx(Filename.fromOsSpecific(p)), autoplay=False)` (див. docs/sounds.md).
- `camera.clip_plane_near = 0.02` — інакше впритул до стіни вона частково зникає.

## Стиль PS1
- `Texture.default_filtering = None` (пікселі без згладжування) — ДО створення текстур.
- `camera.shader = pixelation_shader` (`from ursina.shaders.screenspace_shaders.pixelation_shader import pixelation_shader`).
- Туман: `scene.fog_density = 0.06; scene.fog_color = color.rgb32(10, 10, 18)`.
- Мало полігонів: кубики, площини, `model='quad', billboard=True` для ворогів-спрайтів (завжди повернені до камери).

## Графіка — малюй через FLUX
- Стіни/підлога: `texture "опис англійською" папка/textures/назва.png --size 128`
- Вороги/предмети (прозоре тло): `sprite "опис англійською" папка/sprites/назва.png --size 128`
- У коді: `Texture(Path(os.path.join(HERE, "textures", "brick.png")))`, з запасним варіантом, якщо файлу немає.

## Корисне
- Стрільба: `hit = raycast(camera.world_position, camera.forward, distance=30, ignore=[player])`; `hit.entity`.
- Відстань по підлозі: `distance_xz(a, b)`. Рух до гравця: `(Vec3(player.x, e.y, player.z) - e.position).normalized() * time.dt * швидкість`.
- Текст на екрані: `Text(text="...", position=(-.85, -.42), color=color.yellow)`; оновлюй `.text` в `update()`.
- Поранення: `entity.blink(color.red, duration=.15)`; знищення: `destroy(entity)`.
