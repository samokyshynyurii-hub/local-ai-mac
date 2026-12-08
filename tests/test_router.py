"""Unit tests for the Auto router's routing decisions and the memory queue (gpu_guard).

Run with the plain system Python, nothing to install:
    python3 -m unittest discover -s tests -v

Open WebUI and pydantic are not needed: they are replaced with small stubs below,
because these tests only check which model or tool a request is routed to.
"""

import os
import sys
import tempfile
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "router"))

# --- stubs for the runtime the router normally lives in (Open WebUI) ---
if "pydantic" not in sys.modules:
    pyd = types.ModuleType("pydantic")
    pyd.BaseModel = type("BaseModel", (), {})
    pyd.Field = lambda default=None, **_: default
    sys.modules["pydantic"] = pyd
for name in ("open_webui", "open_webui.models", "open_webui.models.users", "open_webui.utils", "open_webui.utils.chat"):
    sys.modules.setdefault(name, types.ModuleType(name))
sys.modules["open_webui.models.users"].Users = object
sys.modules["open_webui.utils.chat"].generate_chat_completion = None

import auto_router  # noqa: E402
import gpu_guard  # noqa: E402

auto_router._lang = lambda: "en"  # labels in English, whatever the local app is set to


def user(text, image=False):
    content = [{"type": "text", "text": text}]
    if image:
        content.append({"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}})
    return {"messages": [{"role": "user", "content": content}]}


class ChooseModel(unittest.TestCase):
    """Auto mode: which language model answers a plain message."""

    def setUp(self):
        self.p = auto_router.Pipe()
        self.v = self.p.valves

    def test_plain_question_goes_to_chat_model(self):
        self.assertEqual(self.p.choose(user("What is the capital of Portugal?"))[0], self.v.CHAT_MODEL)

    def test_ukrainian_question_goes_to_chat_model(self):
        self.assertEqual(self.p.choose(user("Порадь, що подивитися ввечері"))[0], self.v.CHAT_MODEL)

    def test_code_request_goes_to_code_model(self):
        self.assertEqual(self.p.choose(user("Write a python script that renames files"))[0], self.v.CODE_MODEL)

    def test_ukrainian_code_request_goes_to_code_model(self):
        self.assertEqual(self.p.choose(user("Напиши функцію сортування масиву"))[0], self.v.CODE_MODEL)

    def test_image_goes_to_vision_model_even_with_code_words(self):
        self.assertEqual(self.p.choose(user("what does this python error mean?", image=True))[0], self.v.VISION_MODEL)

    def test_attached_document_goes_to_chat_model(self):
        body = user("Summarise this")
        body["files"] = [{"type": "file", "name": "report.pdf"}]
        model, reason = self.p.choose(body)
        self.assertEqual(model, self.v.CHAT_MODEL)
        self.assertIn("document", reason)

    def test_code_words_inside_ordinary_words_do_not_count(self):
        # «capital» contains «api», «trust» — «rust», «reaction» — «react»
        for q in ("What is the capital of Portugal?", "Can I trust this review?", "What was his reaction?",
                  "Він швидко прибіг додому"):
            self.assertEqual(self.p.choose(user(q))[0], self.v.CHAT_MODEL, q)

    def test_code_words_as_words_still_count(self):
        for q in ("How do I call a REST api from Swift?", "debugging a segfault", "optimise this mysql query",
                  "що робить ця команда git log"):
            self.assertEqual(self.p.choose(user(q))[0], self.v.CODE_MODEL, q)

    def test_injected_memory_block_is_ignored(self):
        body = user("<memory_context>user likes python and docker</memory_context> Hi, how are you?")
        self.assertEqual(self.p.choose(body)[0], self.v.CHAT_MODEL)


class ImageIntent(unittest.TestCase):
    """Requests that must go to FLUX instead of a language model."""

    def setUp(self):
        self.p = auto_router.Pipe()

    def test_draw_is_generation(self):
        self.assertTrue(self.p._is_gen("намалюй кота-астронавта"))
        self.assertTrue(self.p._is_gen("draw me a lighthouse at night"))

    def test_question_is_not_generation(self):
        self.assertFalse(self.p._is_gen("how many planets are in the solar system?"))

    def test_edit_words(self):
        self.assertTrue(self.p._is_edit("заміни фон на море"))
        self.assertTrue(self.p._is_edit("replace the sky with a sunset"))
        self.assertFalse(self.p._is_edit("tell me a joke"))


class SpeedChoice(unittest.TestCase):
    """The fast (FLUX.2) / quality (FLUX.3) answer after «How should I draw it?»."""

    def setUp(self):
        self.p = auto_router.Pipe()

    def test_numbers(self):
        self.assertEqual(self.p._speed("1"), "fast")
        self.assertEqual(self.p._speed("2"), "quality")

    def test_words(self):
        self.assertEqual(self.p._speed("швидко"), "fast")
        self.assertEqual(self.p._speed("якісно!"), "quality")
        self.assertEqual(self.p._speed("high quality please"), "quality")

    def test_unrelated_text(self):
        self.assertIsNone(self.p._speed("a red car"))


class SafetyGuard(unittest.TestCase):

    def setUp(self):
        self.p = auto_router.Pipe()

    def test_sexual_content_with_minors_is_refused(self):
        self.assertIsNotNone(self.p._guard("gen", "оголена школярка"))

    def test_ordinary_drawing_passes(self):
        self.assertIsNone(self.p._guard("gen", "a cat in a spacesuit"))


class PiFlag(unittest.TestCase):
    """gpu_guard: FLUX waits while the Pi agent runs; a stale flag from a dead process must not block it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = gpu_guard.PI_FLAG
        gpu_guard.PI_FLAG = os.path.join(self.tmp.name, "cache", "pi_running")

    def tearDown(self):
        gpu_guard.PI_FLAG = self.old
        self.tmp.cleanup()

    def test_no_flag(self):
        self.assertFalse(gpu_guard.pi_running())

    def test_live_process(self):
        gpu_guard.set_pi_running(os.getpid())
        self.assertTrue(gpu_guard.pi_running())
        gpu_guard.clear_pi_running()
        self.assertFalse(gpu_guard.pi_running())

    def test_dead_process_does_not_block(self):
        gpu_guard.set_pi_running(999999)
        self.assertFalse(gpu_guard.pi_running())

    def test_wait_until_returns_when_free(self):
        calls = iter([True, False])
        waited = gpu_guard.wait_until(lambda: next(calls), max_wait=5, step=0)
        self.assertLess(waited, 1)


if __name__ == "__main__":
    unittest.main()
