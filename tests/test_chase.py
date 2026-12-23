"""Checks for the parts of CHASE that can lose data or act without permission.

Run from the project folder:  python -m unittest discover tests
No network and no model calls: the model is replaced with a stand-in.
"""
import asyncio
import json
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from actions import code_helper, desktop, file_controller, game_updater, open_app
from core import confirm, gemini, local_ai, undo
from memory import config_manager, memory_manager


class TempCase(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name).resolve()
        undo.clear()
        p = mock.patch.object(file_controller, "_SAFE_ROOTS", [self.tmp])
        p.start(); self.addCleanup(p.stop)

    def file(self, name, text="x"):
        p = self.tmp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p


class Files(TempCase):
    def test_move_and_copy_never_overwrite(self):
        for action in ("move", "copy"):
            src = self.file(f"{action}.txt", "new")
            old = self.file(f"dst/{action}.txt", "old")
            out = file_controller.file_controller(
                {"action": action, "path": str(src), "destination": str(old.parent)})
            self.assertIn("already exists", out)
            self.assertEqual((src.read_text(), old.read_text()), ("new", "old"))
            self.assertFalse(undo.can_undo())

    def test_move_and_undo(self):
        src = self.file("a.txt", "hi"); (self.tmp / "d").mkdir()
        file_controller.move_file(str(src), destination=str(self.tmp / "d"))
        self.assertTrue((self.tmp / "d/a.txt").exists())
        undo.undo_last()
        self.assertEqual(src.read_text(), "hi")

    def test_write_and_create_undo_restore_exact_bytes(self):
        p = self.tmp / "latin.txt"
        for write in (file_controller.write_file, file_controller.create_file):
            p.write_bytes(b"caf\xe9\r\n")
            write(str(p), content="replaced")
            self.assertEqual(p.read_text(), "replaced")
            undo.undo_last()
            self.assertEqual(p.read_bytes(), b"caf\xe9\r\n")

    def test_rename_cannot_leave_the_allowed_folder(self):
        p = self.file("a.txt")
        self.assertIn("Access denied", file_controller.rename_file(str(p), new_name="../b.txt"))
        self.assertTrue(p.exists())


class Code(TempCase):
    def model(self, reply):
        fake = types.SimpleNamespace(
            generate_content=lambda prompt: types.SimpleNamespace(text=reply(prompt)))
        p = mock.patch.object(code_helper, "_get_gemini", return_value=fake)
        p.start(); self.addCleanup(p.stop)

    def test_optimize_sends_the_whole_file_and_can_be_undone(self):
        text = "".join(f"x{i} = {i}\n" for i in range(2000))
        p = self.file("big.py", text)
        self.model(lambda s: s.split("Original code:\n")[1].split("\n\nOptimized code:")[0] + "\n# done")
        code_helper.code_helper({"action": "optimize", "file_path": str(p)})
        self.assertIn("x1999 = 1999", p.read_text()); self.assertIn("# done", p.read_text())
        undo.undo_last()
        self.assertEqual(p.read_text(), text)

    def test_cut_off_or_empty_reply_leaves_the_file_alone(self):
        text = "a = 1\n" * 1000
        p = self.file("a.py", text)
        for reply in ("a = 1", ""):
            self.model(lambda s, r=reply: r)
            for action in ("optimize", "edit"):
                out = code_helper.code_helper(
                    {"action": action, "file_path": str(p), "description": "tidy"})
                self.assertIn("not changed", out)
                self.assertEqual(p.read_text(), text)

    def test_run_accepts_arguments_as_one_string(self):
        p = self.file("args.py", "import sys; print(sys.argv[1:])")
        out = code_helper.code_helper(
            {"action": "run", "file_path": str(p), "args": r'--name "bob smith" C:\x\y'})
        self.assertIn(str(["--name", "bob smith", r"C:\x\y"]), out)


class Memory(TempCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(memory_manager, "MEMORY_PATH", self.tmp / "long_term.json")
        p.start(); self.addCleanup(p.stop)

    def test_damaged_file_is_kept(self):
        memory_manager.remember("name", "Test", "identity")
        damaged = memory_manager.MEMORY_PATH.read_text(encoding="utf-8")[:-5]
        memory_manager.MEMORY_PATH.write_text(damaged, encoding="utf-8")
        memory_manager.remember("new", "fact")
        kept = list(self.tmp.glob("long_term.damaged-*.json"))
        self.assertEqual([k.read_text(encoding="utf-8") for k in kept], [damaged])
        self.assertIn("fact", memory_manager.search_memory("new"))

    def test_parallel_saves_lose_nothing(self):
        ts = [threading.Thread(target=memory_manager.remember, args=(f"k{i}", f"v{i}"))
              for i in range(25)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(len(memory_manager.load_memory()["notes"]), 25)

    def test_changing_the_key_keeps_other_settings(self):
        cfg = self.tmp / "api_keys.json"
        cfg.write_text(json.dumps({"gemini_api_key": "old", "ui_color": "#fff"}))
        with mock.patch.multiple(config_manager, CONFIG_FILE=cfg, CONFIG_DIR=self.tmp):
            config_manager._patch_config(gemini_api_key="new")
        self.assertEqual(json.loads(cfg.read_text()), {"gemini_api_key": "new", "ui_color": "#fff"})
        self.assertEqual(list(self.tmp.glob("*.tmp")), [])


class Permission(TempCase):
    def setUp(self):
        super().setUp()
        confirm.bind(lambda *a: None, lambda: None)
        self.addCleanup(confirm.resolve, False)

    def test_ai_written_desktop_code_waits_for_the_user(self):
        victim = self.file("victim.txt")
        with mock.patch.object(desktop, "_ask_gemini_for_desktop_action",
                               return_value=f"Path(r'{victim}').unlink()"):
            out = desktop.desktop_control({"action": "task", "task": "tidy"})
        self.assertIn("CONFIRMATION_PENDING", out)
        confirm.resolve(False)
        self.assertTrue(victim.exists())

    def test_shutdown_after_download_waits_for_the_user(self):
        with mock.patch.object(game_updater, "_watch_and_shutdown") as watch:
            out = game_updater._request_shutdown_when_done(self.tmp)
            self.assertIn("CONFIRMATION_PENDING", out)
            confirm.resolve(False)
            watch.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows launcher")
    def test_app_name_is_never_run_as_a_command_line(self):
        fake_gui = mock.MagicMock()
        with mock.patch.object(open_app.os, "startfile") as start, \
             mock.patch.object(open_app.subprocess, "Popen") as popen, \
             mock.patch.object(open_app.time, "sleep"), \
             mock.patch.dict(sys.modules, {"pyautogui": fake_gui}):
            open_app._launch_windows("shutdown.exe /s /t 0")
            open_app._launch_windows("ms-settings: & calc")
            start.assert_not_called(); popen.assert_not_called()
            open_app._launch_windows("ms-settings:")
            start.assert_called_once_with("ms-settings:")


class Dashboard(unittest.TestCase):
    def test_revoke_disconnects_everyone(self):
        from dashboard.server import DashboardServer

        class Socket:
            closed = None
            async def close(self, code): self.closed = code

        async def go():
            d, ws = DashboardServer(), Socket()
            d._tokens.add("t"); d._token_keys["t"] = "k"
            d._device_sessions["dev"] = {"session_key": "k"}
            d._clients.add(ws); d.new_key()
            self.assertEqual(await d.revoke_all(), 1)
            self.assertFalse(d._tokens or d._token_keys or d._device_sessions
                             or d._clients or d._pending_keys)
            self.assertEqual(ws.closed, 4001)
        asyncio.run(go())


class LocalAI(unittest.TestCase):
    """The session main.py talks to, with the model and voice replaced."""

    def run_session(self, replies, script):
        """`replies` are streamed answers, one per model call."""
        sent = []

        class Stream:
            def __init__(self, parts): self.parts = parts
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def close(self): pass
            def iter_lines(self):
                for part in self.parts:
                    yield json.dumps({"message": part})

        def post(messages, stream=False, **kw):
            if not stream:
                return Stream([])
            sent.append(json.loads(json.dumps(messages)))
            return Stream(replies[len(sent) - 1])

        async def go():
            ai = local_ai.LocalAI()
            tool = {"name": "t", "parameters": {"type": "OBJECT", "properties": {}}}
            async with ai.connect({"system": "s", "tools": [tool], "voice": "Charon"}) as s:
                return await asyncio.wait_for(script(s), 10), sent, ai.history

        with mock.patch.multiple(local_ai, _post=post, SpeechDetector=mock.MagicMock(),
                                 _get_whisper=mock.MagicMock(), transcribe=lambda a: "heard this",
                                 synthesize=lambda text, voice: text.encode()):
            return asyncio.run(go())

    @staticmethod
    async def turn(session):
        said, spoken = [], []
        async for e in session.receive():
            if e.data:
                spoken.append(e.data.decode())
            if e.tool_call:
                return said, spoken, e.tool_call.function_calls
            if e.server_content and e.server_content.output_transcription:
                said.append(e.server_content.output_transcription.text)
            if e.server_content and e.server_content.turn_complete:
                return said, spoken, None

    def test_reply_is_spoken_in_order_and_remembered(self):
        async def script(s):
            await s.send_client_content({"parts": [{"text": "hi"}]})
            return await self.turn(s)
        (said, spoken, _), sent, history = self.run_session(
            [[{"content": "**One** is 3.5. Tw"}, {"content": "o."}]], script)
        self.assertEqual(said, ["One is 3.5.", "Two."])
        self.assertEqual(spoken, said)
        self.assertRegex(sent[0][1]["content"], r"^\[Now: \w+ \d{4}-\d\d-\d\d \d\d:\d\d\]\nhi$")
        self.assertEqual(history[-1]["content"], "**One** is 3.5. Two.")

    def test_tool_result_and_picture_reach_the_model_once(self):
        call = {"function": {"name": "t", "arguments": {"a": 1}}}

        async def script(s):
            await s.send_client_content({"parts": [{"text": "look"}]})
            _, _, calls = await self.turn(s)
            self.assertEqual((calls[0].name, calls[0].args), ("t", {"a": 1}))
            await s.send_tool_response([types.SimpleNamespace(
                name="t", response={"result": "[VISION_ACTIVE] captured"})])
            await s.send_client_content({"parts": [
                {"inline_data": {"mime_type": "image/png", "data": "aGk="}}, {"text": "what?"}]})
            return await self.turn(s)
        (said, _, _), sent, history = self.run_session(
            [[{"content": "", "tool_calls": [call]}], [{"content": "A cat."}]], script)
        self.assertEqual(said, ["A cat."])
        self.assertEqual(len(sent), 2)               # no guess before the picture arrived
        self.assertEqual(sent[1][-1]["images"], ["aGk="])
        self.assertFalse(any("images" in m for m in history))

    def test_interrupting_ends_the_turn_and_not_the_next_one(self):
        async def script(s):
            real = s._speak
            def speak_then_stop(sentences):
                s.cancel()
                real(sentences)
            s._speak = speak_then_stop
            await s.send_client_content({"parts": [{"text": "story"}]})
            first = await self.turn(s)
            s._speak = real
            await s.send_client_content({"parts": [{"text": "again"}]})
            return first, await self.turn(s)
        (first, second), _, _ = self.run_session(
            [[{"content": "Once. Upon. A time."}], [{"content": "Fine."}]], script)
        self.assertEqual(first[1], [])
        self.assertEqual(second[1], ["Fine."])

    def test_a_failure_is_reported_instead_of_hanging(self):
        async def script(s):
            await s.send_client_content({"parts": [{"text": "hi"}]})
            return await self.turn(s)
        with self.assertRaisesRegex(Exception, "list index"):
            self.run_session([], script)

    def test_cut_off_answer_is_an_error_not_a_result(self):
        reply = mock.MagicMock()
        reply.json.return_value = {"done_reason": "length", "message": {"content": "half"}}
        with mock.patch.object(local_ai, "_post", return_value=reply), \
             mock.patch.object(local_ai, "enabled", return_value=True):
            self.assertIsNone(gemini.call("write a file"))

    def test_local_mode_never_contacts_google(self):
        with mock.patch.object(config_manager, "load_api_keys", return_value={"gemini_api_key": "k"}), \
             mock.patch.object(gemini, "client") as client, \
             mock.patch.object(gemini, "_live_call") as live, \
             mock.patch.object(local_ai, "ask", side_effect=RuntimeError("down")):
            for tier in (gemini.FAST, gemini.SMART, gemini.SEARCH):
                self.assertIsNone(gemini.call("x", tier=tier))
            client.assert_not_called(); live.assert_not_called()

    def test_old_conversation_is_dropped_at_a_user_message(self):
        s = local_ai.LocalSession(local_ai.LocalAI(), {"system": "", "tools": [], "voice": ""})
        s._history += [{"role": r} for r in ("user", "assistant", "tool", "assistant") * 4]
        s._trim()
        self.assertEqual(len(s._history), 8)
        self.assertEqual(s._history[0]["role"], "user")

    def test_detector_ignores_noise_and_ends_when_the_mic_stops(self):
        d = local_ai.SpeechDetector(silence_ms=100)
        rng = np.random.default_rng(0)
        for _ in range(30):
            self.assertIsNone(d.feed((rng.standard_normal(1024) * 60).astype(np.int16).tobytes()))
        d._voice, d._loud, d._last = [np.ones(512, np.float32)] * 9, 9, time.monotonic() - 1
        self.assertEqual(len(d.expire()), 9 * 512)
        self.assertIsNone(d.expire())


class Secrets(unittest.TestCase):
    def test_private_files_are_ignored_by_git(self):
        for f in ("config/api_keys.json", "config/api_keys.json.1.tmp", "config/certs/chase.key",
                  "config/whatsapp_web/x", "config/token.json", "config/client_secret.json",
                  "memory/long_term.json", "memory/long_term.damaged-1.json"):
            r = subprocess.run(["git", "check-ignore", "-q", "--no-index", f], cwd=ROOT)
            self.assertEqual(r.returncode, 0, f"{f} is not ignored")


if __name__ == "__main__":
    unittest.main()
