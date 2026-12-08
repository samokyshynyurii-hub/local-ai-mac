"""Робить Local AI переносним: якщо папку скопіювали на інший Mac / іншого користувача,
переписує абсолютні шляхи (Python-середовища, база Open WebUI) під нове місце.
Запускається автоматично з app/start.sh. Нічого не робить, якщо шлях не змінився."""

import os
import sqlite3
import sys

NEW = os.path.join(os.path.expanduser("~"), "Local AI")
MARK = os.path.join(NEW, "app", ".install_path")


def main():
    old = open(MARK).read().strip() if os.path.exists(MARK) else os.path.expanduser("~/Local AI")
    if old == NEW:
        return
    print(f"relocate: {old} -> {NEW}")
    oldb, newb = old.encode(), NEW.encode()

    for venv in ("webui/venv", "comfyui/venv"):
        root = os.path.join(NEW, venv)
        if not os.path.isdir(root):
            continue
        # текстові файли з абсолютними шляхами
        targets = [os.path.join(root, "pyvenv.cfg")]
        bindir = os.path.join(root, "bin")
        targets += [os.path.join(bindir, f) for f in os.listdir(bindir)]
        for dirpath, _, files in os.walk(os.path.join(root, "lib")):
            targets += [os.path.join(dirpath, f) for f in files if f.endswith((".pth", ".egg-link"))]
        for f in targets:
            if os.path.islink(f) or not os.path.isfile(f):
                continue
            try:
                data = open(f, "rb").read()
            except Exception:
                continue
            if oldb in data and b"\0" not in data[:4096]:
                open(f, "wb").write(data.replace(oldb, newb))
        # посилання на інтерпретатор
        for name in ("python", "python3", "python3.11"):
            link = os.path.join(bindir, name)
            if os.path.islink(link):
                target = os.readlink(link)
                if target.startswith(old):
                    os.remove(link)
                    os.symlink(NEW + target[len(old):], link)

    # шляхи до файлів у базі Open WebUI
    db = os.path.join(NEW, "data", "webui", "webui.db")
    if os.path.exists(db):
        c = sqlite3.connect(db)
        c.execute("UPDATE file SET path = ? || substr(path, ?) WHERE path LIKE ?", (NEW, len(old) + 1, old + "%"))
        c.execute("UPDATE config SET value = replace(value, ?, ?) WHERE value LIKE ?", (old, NEW, "%" + old + "%"))
        c.commit()

    # ярлик на робочому столі
    desk = os.path.join(os.path.expanduser("~"), "Desktop", "Local AI")
    if not os.path.lexists(desk):
        try:
            os.symlink(os.path.join(NEW, "Local AI.app"), desk)
        except Exception:
            pass

    open(MARK, "w").write(NEW)
    print("relocate: done")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("relocate error:", e, file=sys.stderr)
