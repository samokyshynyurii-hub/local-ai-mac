"""Облік використання Local AI: кожен запит до моделі — один рядок у data/stats.db."""

import os
import sqlite3
import time

DB = os.path.expanduser("~/Local AI/data/stats.db")


def _conn():
    c = sqlite3.connect(DB, timeout=5)
    c.execute("""CREATE TABLE IF NOT EXISTS events (
        ts REAL, kind TEXT, model TEXT, in_tok INTEGER, out_tok INTEGER,
        seconds REAL, images INTEGER, cost_usd REAL)""")
    return c


def log(kind, model, in_tok=0, out_tok=0, seconds=0.0, images=0, cost_usd=None):
    """kind: chat | code | vision | agent | task | image_edit | image_gen | claude | search"""
    try:
        with _conn() as c:
            c.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?)",
                      (time.time(), kind, model, int(in_tok or 0), int(out_tok or 0),
                       float(seconds or 0), int(images or 0), cost_usd))
    except Exception:
        pass


def log_ollama(kind, resp_json, seconds=0.0):
    """Відповідь Ollama /api/chat -> рядок статистики."""
    try:
        log(kind, resp_json.get("model", ""), resp_json.get("prompt_eval_count", 0),
            resp_json.get("eval_count", 0), seconds or resp_json.get("total_duration", 0) / 1e9)
    except Exception:
        pass


def lang():
    try:
        with open(os.path.expanduser("~/Local AI/app/lang.txt")) as f:
            return "en" if f.read().strip() == "en" else "uk"
    except Exception:
        return "uk"
