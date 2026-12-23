"""Checks for the parts of CHASE that can lose data or act without permission.

Run from the project folder:  python -m unittest discover tests
No network and no model calls: the model is replaced with a stand-in.
"""
import itertools
import asyncio
import json
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from actions import (code_helper, computer_settings, desktop, file_controller, game_updater,
                     notes, open_app, reminder)
from core import confirm, gemini, local_ai, modes, undo
from memory import config_manager, memory_manager, store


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


class Lists(TempCase):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(store, "DB", self.tmp / "t.db")
        p.start(); self.addCleanup(p.stop)

    def test_list_round_trip_and_undo(self):
        notes.notes({"action": "add", "list": "my Shopping list", "items": ["milk", "oat milk", "eggs"]})
        self.assertEqual(notes.notes({"action": "show", "list": "shopping"}), "shopping: milk; oat milk; eggs")
        self.assertEqual(notes.notes({"action": "remove", "items": "Milk"}), "Removed: milk.")
        undo.undo_last()
        self.assertIn("milk; oat milk; eggs", notes.notes({}))
        notes.notes({"action": "clear", "list": "shopping"})
        self.assertIn("empty", notes.notes({"list": "shopping"}))
        undo.undo_last(); undo.undo_last()
        self.assertEqual(store.get_items(), [])

    def test_past_conversations_are_found_expire_and_can_be_wiped(self):
        def at(days, *lines):
            when = (datetime.now() - timedelta(days=days)).strftime(store._STAMP)
            with store._open() as db, db:
                db.executemany("INSERT INTO said VALUES (?,?,?)", [(when, w, x) for w, x in lines])
        at(200, ("User", "ancient boiler"))
        at(1, ("User", "the boilers need a service"), ("CHASE", "In September."), ("User", "thanks"))
        store.log_turn("User", "what about the boiler")          # the question itself
        found = store.search_conversations('boiler "OR (')       # punctuation is not a query
        self.assertIn("need a service", found); self.assertIn("In September.", found)
        self.assertNotIn("ancient", found); self.assertNotIn("what about", found)
        day = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        self.assertIn("thanks", store.search_conversations(date=day))
        self.assertEqual(store.search_conversations("", "yesterday"), "")
        store.clear_conversations()
        self.assertEqual(store.count_conversations(), 0)
        self.assertNotIn(b"September", store.DB.read_bytes())


class Reminders(TempCase):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(reminder, "_scripts_dir", lambda: self.tmp),
                  mock.patch.object(reminder.subprocess, "run",
                                    return_value=types.SimpleNamespace(returncode=0))):
            p.start(); self.addCleanup(p.stop)

    def set(self, minutes, text):
        return reminder.reminder({"in_minutes": minutes, "message": text})

    def test_two_at_the_same_moment_are_both_kept(self):
        when = datetime.now() + timedelta(days=1)
        for text in ("call mom", 'say "hi" to Bob'):
            reminder.reminder({"date": f"{when:%Y-%m-%d}", "time": "09:00", "message": text})
        self.assertEqual({t for _, t, _ in reminder.pending()}, {"call mom", "say hi to Bob"})

    def test_days_in_words(self):
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None): return cls(2026, 12, 23, 17, 33)      # a Wednesday
        with mock.patch.object(reminder, "datetime", Clock):
            for day, clock, expect in (
                    ("tonight", "21:00", "2026-12-23 21:00"), ("today", "18:00", "2026-12-23 18:00"),
                    ("Tomorrow morning", "08:00", "2026-12-24 08:00"),
                    ("the day after tomorrow", "08:00", "2026-12-25 08:00"),
                    ("Friday", "12:00", "2026-12-25 12:00"), ("next monday", "09:00", "2026-12-28 09:00"),
                    ("wednesday", "09:00", "2026-12-30 09:00"), ("wednesday", "20:00", "2026-12-23 20:00"),
                    ("2027-01-31", "07:15", "2027-01-31 07:15")):
                self.assertEqual(f"{reminder._due(day, clock):%Y-%m-%d %H:%M}", expect, day)
            for day, clock in (("someday", "09:00"), ("today", "9 pm")):
                self.assertRaises(ValueError, reminder._due, day, clock)

    def test_length_and_bad_input(self):
        self.set(1.5, "tea")
        self.assertAlmostEqual((reminder.pending()[0][0] - datetime.now()).total_seconds(), 90, delta=3)
        for bad in ({"in_minutes": "soon"}, {"in_minutes": -5}, {"message": "x"}, {"time": "09:00"},
                    {"date": "2020-01-01", "time": "09:00"}, {"in_minutes": 1e18}):
            reminder.reminder(bad)
        self.assertEqual(len(reminder.pending()), 1)

    def test_cancel_only_what_was_meant(self):
        for m, t in ((10, "pasta timer"), (20, "call mom"), (30, "call dad")):
            self.set(m, t)
        cancel = lambda text="": reminder.reminder({"action": "cancel", "message": text})
        for unclear in ("", "call", "the dentist"):
            self.assertIn("Nothing was cancelled", cancel(unclear))
        self.assertIn("pasta", cancel("the pasta timer"))
        self.assertIn("mom", cancel("call mom"))
        self.assertEqual([t for _, t, _ in reminder.pending()], ["call dad"])
        self.assertIn("dad", cancel("reminder"))
        self.assertIn("no reminders", reminder.reminder({"action": "list"}))


class Talking(unittest.TestCase):
    def test_echo_does_not_interrupt_but_a_person_does(self):
        import main
        said = "The robot stirred the soup and waited for it to boil."
        for heard, name_only, expect in (
                ("the robot stirred the soup", False, False), ("the robots third soup", False, False),
                ("Stop.", False, True), ("robot stirred stop the soup", True, True),
                ("Chase", True, True), ("what's the weather tomorrow", False, True),
                ("waited for it to boil. What is the capital of France?", False, True),
                ("what's the weather tomorrow", True, False), ("", False, False)):
            self.assertEqual(bool(main._is_interruption(heard, said, {"chase"}, name_only)), expect, heard)
        self.assertFalse(main._is_interruption("stop", "They could not stop.", {"chase"}, False))

    def test_only_answers_to_its_name(self):
        import main
        me = types.SimpleNamespace(_flags={"name_only": True}, _names={"chase"}, _ptt_enabled=False,
                                   _phone_active=False, _wake_enabled=True, _voice_cut=False, _last_spoke=-99.0, _just_called=False,
                                   _turn_open=False, interrupt=mock.MagicMock(),
                                   _stops_autopilot=lambda words: False,
                                   _cut_said="A nine-second tea timer has been set.")
        hears = lambda text: bool(main.ChaseLive._for_me(me, text))
        self.assertFalse(hears("What time is it?"))
        self.assertTrue(hears("What time is it, Chase?"))
        me._last_spoke = time.monotonic()
        self.assertTrue(hears("And tomorrow?"))
        for heard, answer in (("Okay, stop.", False), ("Stop. Stop. second tea timers", False),
                              ("A 9-7-8.", False), ("Stop the music.", True), ("Who won?", True)):
            me._voice_cut = True                            # the first words after a cut
            self.assertEqual(hears(heard), answer, heard)
        self.assertTrue(hears("Stop."))                     # later on it is a request again
        me._turn_open = True                                # ... but not while it is thinking
        self.assertFalse(hears("Stop."))
        me.interrupt.assert_called_once()

    def test_what_is_heard_over_a_reply_in_a_clean_microphone(self):
        import main
        said = "The robot stirred the soup and waited for it to boil."
        for heard, name_only, expect in (("Stop.", False, "yes"), ("No.", False, "yes"), ("Wait, what?", True, "yes"),
                                         ("Mm-hmm, yeah.", False, ""), ("you", False, ""), ("", False, ""),
                                         ("What about tomorrow?", True, ""), ("Why the robot?", False, "yes"),
                                         ("the robot stirred the soup", False, "echo")):
            self.assertEqual(main._over_verdict(heard, said, {"chase"}, name_only, True), expect, heard)

    def test_pauses_at_once_then_stops_or_carries_on(self):
        from core import barge_in

        class Detector:                         # b"v" is a block of voice, b"-" is none
            voiced, talking = 0.0, False
            def reset(self): self.voiced, self.talking = 0.0, False
            def so_far(self, seconds): return np.zeros(9)
            def feed(self, block):
                if block == b"v":
                    self.voiced, self.talking = self.voiced + 0.064, True
                elif self.talking:
                    self.reset()
                    return np.zeros(9)

        def run(blocks, *verdicts):
            did, answers = [], iter(verdicts)
            b = barge_in.BargeIn(lambda heard, clean: next(answers, ""),
                                 lambda on: did.append("pause" if on else "go on"),
                                 lambda: did.append(b"".join(b.take())))
            with mock.patch.object(barge_in.local_ai, "SpeechDetector", return_value=Detector()), \
                 mock.patch.object(barge_in, "quick_ear", return_value=lambda sound: ""):
                for c in blocks:
                    b.feed(c.encode())
                end = time.monotonic() + 5
                while not b._queue.empty() and time.monotonic() < end:
                    time.sleep(0.01)
                time.sleep(0.05)
            return did
        quiet = "-" * barge_in._PROOF
        stopped = run(quiet + "v" * 6, "yes")
        self.assertEqual((stopped[0], stopped[1][-6:]), ("pause", b"v" * 6))
        self.assertEqual(run(quiet + "vvvv--", ""), ["pause", "go on"])         # a cough
        self.assertEqual(run("v" * 6, "maybe"), [])                             # not known to be clean
        self.assertEqual(run("v" * 14, "maybe", "maybe"), [b"v" * 14])
        self.assertEqual(run(quiet + "v" * 6, "echo"), ["pause", "go on"])

    def test_words_said_while_it_thinks_change_the_answer(self):
        async def go():
            cut = mock.MagicMock()
            s = local_ai.LocalSession(local_ai.LocalAI(), {"system": "", "tools": [], "voice": "", "interrupt": cut})
            s._in, s._out, s._loop, seen = asyncio.Queue(), asyncio.Queue(), asyncio.get_running_loop(), []

            def think():
                seen.append([m["content"].split("\n")[-1] for m in s._history if m["role"] == "user"])
                while len(seen) == 1 and not s._cancel.wait(5):
                    pass
                return "", [], 0
            words = {1: "open Paint", 2: "", 3: "no, Notepad"}
            with mock.patch.object(s, "_generate", think), \
                 mock.patch.object(local_ai, "transcribe", lambda a: words[len(a)]):
                job = asyncio.create_task(s._converse())
                for n in words:                 # the second is only a noise
                    s._heard(np.zeros(n))
                    await asyncio.sleep(0.2)
                    self.assertEqual(cut.call_count, n == 3)
                job.cancel()
            return seen
        self.assertEqual(asyncio.run(go()), [["open Paint"], ["open Paint", "no, Notepad"]])

    def test_plain_commands_skip_the_model_and_others_do_not(self):
        for text, action in (("Chase, next song, please.", "next_track"), ("Volume up!", "volume_up"),
                             ("Lock my computer", "lock_screen")):
            args = local_ai.instant_command(text)["function"]["arguments"]
            self.assertEqual(args, {"action": action})
            self.assertIn(action, computer_settings.ACTION_MAP)
        for text, mode in (("Switch to Ultron mode.", "ultron"), ("Hey Chase, Friday mode please", "friday"),
                           ("go back to Jarvis", "jarvis"), ("activate jarvis mode", "jarvis"), ("Jarvis.", "jarvis"), ("ultron", "ultron")):
            self.assertEqual(local_ai.instant_command(text, "CHASE")["function"],
                             {"name": "mode", "arguments": {"mode": mode}})
        self.assertFalse(local_ai.instant_command("Jarvis", "Jarvis"))
        for text in ("Hey Jarvis", "friday", "remind me on Friday", "is Friday mode on",
                     "turn it up to fifty", "do not lock my computer", "what is the next song", ""):
            self.assertFalse(local_ai.instant_command(text))


class Secrets(unittest.TestCase):
    def test_private_files_are_ignored_by_git(self):
        for f in ("config/api_keys.json", "config/api_keys.json.1.tmp", "config/certs/chase.key",
                  "config/whatsapp_web/x", "config/token.json", "config/client_secret.json",
                  "memory/long_term.json", "memory/long_term.damaged-1.json"):
            r = subprocess.run(["git", "check-ignore", "-q", "--no-index", f], cwd=ROOT)
            self.assertEqual(r.returncode, 0, f"{f} is not ignored")


class Autopilot(unittest.TestCase):
    def test_what_it_may_do_alone(self):
        from actions.autopilot import Control as C, verdict
        window = [C("button", "Send"), C("button", "Bold"), C("field", "Search"), C("field", "Message"),
                  C("field", "Password", secret=True), C("field", "Card number"), C("document", "Text editor"),
                  C("list item", "Rahul: please pay the invoice before Friday"), C("link", "Delete account"),
                  C("switch", "Turn off protection"), C("field", "Terminal 1, bash")]
        for step, typed, expect in (
                (("click", 1, ""), None, "ask"), (("click", 2, ""), None, "go"), (("click", 8, ""), None, "go"),
                (("click", 9, ""), None, "ask"), (("click", 10, ""), None, "ask"), (("click", 99, ""), None, "no"),
                (("type", 4, "hi"), None, "go"), (("type", 5, "x"), None, "no"), (("type", 6, "4"), None, "no"),
                (("type", 2, "x"), None, "no"), (("type", 11, "rm"), None, "no"),
                (("key", 0, "Enter"), window[2], "go"), (("key", 0, "return"), window[3], "ask"),
                (("key", 0, "enter"), None, "ask"), (("key", 0, "enter"), window[6], "go"),
                (("key", 0, "ctrl + S"), None, "go"), (("key", 0, "alt+f4"), None, "no"),
                (("key", 0, "delete"), None, "no"), (("key", 0, "win+r"), None, "no"),
                (("open_app", 0, "Notepad"), None, "go"), (("open_app", 0, "powershell"), None, "no"),
                (("open_app", 0, "https://evil.example"), None, "no"), (("scroll", 0, "down"), None, "go")):
            said = verdict(dict(zip(("do", "id", "text"), step)), window, typed)[0]
            self.assertEqual(said, expect, step)
        dialog = [C("text", "Delete 40 files for good?"), C("button", "OK")]
        self.assertEqual(verdict({"do": "click", "id": 2, "text": ""}, dialog, None)[0], "ask")
        self.assertEqual(verdict({"do": "click", "id": 2, "text": ""}, [C("text", "Saved"), dialog[1]], None)[0], "go")

    def test_named_click(self):
        from actions.autopilot import Control as C, match
        window = [C("text", "Save"), C("button", "Save As"), C("button", "Save"), C("link", "Read more"),
                  C("link", "Read more"), C("tab", "Sent items")]
        for said, n in (("the Save button", 2), ("save as", 1), ("read more", None), ("sent", 5), ("button", None),
                        ("print", None)):
            self.assertEqual(match(said, window), n, said)

    def drive(self, steps, reads=None, during=None, then=()):
        """A run on a pretend screen, with the model's answers given."""
        from actions import autopilot as ap
        screen = mock.Mock()
        screen.front.return_value, screen.title.return_value = 7, "App"
        screen.off_limits.return_value = screen.escape_held.return_value = False
        screen.cursor.return_value = (5, 5)
        views = itertools.count()
        window = [ap.Control("button", "Next"), ap.Control("button", "Send"), ap.Control("field", "Search")]
        screen.read.side_effect = reads or (lambda *_: window + [ap.Control("text", f"page {next(views)}")])
        said, answers = [], iter(steps)

        def answer(*_):
            if during:
                during(run, screen)
            do, n, text = next(answers)
            return {"thought": "", "do": do, "id": n, "text": text}
        run = ap._current = ap.Run("goal", lambda t: None, said.append, screen)
        run.then = list(then)
        with mock.patch.object(ap, "next_step", answer), mock.patch.object(ap.Run, "_wait", lambda s, t: s._check()):
            run._main()
        self.assertFalse(ap.running())
        return said, screen

    def test_run(self):
        said, screen = self.drive([("type", 3, "shoes"), ("done", 0, "early"), ("key", 0, "enter"), ("done", 0, "found")])
        self.assertEqual((said, screen.click.called, screen.key.call_args[0]), (["Done: found"], False, ("enter",)))
        said, _ = self.drive([("done", 0, "one"), ("done", 0, "two")], then=["second job"])
        self.assertEqual(said, ["Done: two"])
        from actions import autopilot as ap
        def redirect(run, screen):              # while the second step is being chosen
            if len(run.done) == 1 and "CHANGED" not in run.goal:
                self.assertIn("goal", ap.status())
                self.assertIn("Changed course", ap.autopilot({"action": "change", "goal": "the blue one"}))
        said, screen = self.drive([("click", 1, ""), ("click", 2, "sent by mistake"), ("key", 0, "tab"),
                                   ("done", 0, ""), ("done", 0, "blue")], during=redirect)
        self.assertEqual((said, screen.click.call_count, ap.status()), (["Done: blue"], 1, ""))
        same = lambda *_: [__import__("actions.autopilot", fromlist=["Control"]).Control("button", "Next")]
        said, screen = self.drive([("click", 1, "")] * 9, reads=same)
        self.assertEqual((said[0][:9], screen.click.call_count), ("I'm stuck", 3))

    def test_stop_word_reaches_it_first(self):
        import main
        me = types.SimpleNamespace(_names={"chase"})
        for said, stops, swallowed in (("okay chase stop", True, True), ("stop the music", True, False), ("stop what you are doing", True, True),
                                       ("what time is it", False, False)):
            with mock.patch.object(main.autopilot, "stop", return_value=True) as stop:
                self.assertEqual(main.ChaseLive._stops_autopilot(me, set(said.split())), swallowed)
                self.assertEqual(stop.called, stops, said)

    def test_checks_what_it_typed(self):
        from actions.autopilot import Control as C, _missing
        field, doc = C("field", "Name"), C("document", "Text")
        for wrote, now, expect in (((field, "Sam Lee"), [C("field", "Name", "")], True),
                                   ((field, "Sam  Lee"), [C("field", "Name", "sam lee")], False),
                                   ((field, "Sam"), [], False), ((doc, "more"), [C("document", "Text", "old")], False)):
            self.assertEqual(_missing(wrote, now), expect)

    def test_a_click_without_a_place_uses_the_name(self):
        from actions import autopilot, computer_control as cc
        with mock.patch.object(autopilot, "click_named", return_value="Clicked Save.") as named, \
                mock.patch.object(cc, "_scroll", return_value="ok") as scroll:
            self.assertEqual(cc.computer_control({"action": "click", "text": "save button"}), "Clicked Save.")
            named.assert_called_once_with("save button")
            cc.computer_control({"action": "scroll_up"})
            self.assertEqual(scroll.call_args.kwargs["direction"], "up")

    def test_the_user_can_always_stop_it(self):
        def move(run, screen):
            if run.done: screen.cursor.return_value = (400, 5)
        for during, clicks, why in ((lambda run, screen: run.stop(), 0, "you told me"), (move, 1, "moved the mouse")):
            said, screen = self.drive([("click", 1, "")] * 4, during=during, then=["another job"])
            self.assertEqual(screen.click.call_count, clicks)
            self.assertIn(why, said[-1])
            self.assertIn("Not started: another job", said[-1])

    def test_risky_steps_wait_for_the_button(self):
        from core import confirm
        for accept, clicks in ((True, 1), (False, 0)):
            show = lambda *_: threading.Timer(0.05, confirm.resolve, (accept,)).start()
            with mock.patch.object(confirm, "_show_cb", show), mock.patch.object(confirm, "_hide_cb", None):
                said, screen = self.drive([("click", 2, ""), ("done", 0, "sent"), ("done", 0, "sent")])
            self.assertEqual(screen.click.call_count, clicks)
            self.assertIn("Done" if accept else "did not approve", said[-1])
        said, screen = self.drive([("click", 2, "")])           # nobody there to ask
        self.assertFalse(screen.click.called)


class Waking(unittest.TestCase):
    def test_knows_when_it_is_called(self):
        from core.wake_word import split_call
        names = {"chase", "bartholomew the third"}
        for heard, expect in (("Hey Chase, open Notepad.", (True, "open Notepad.")), ("Hey, Chase!", (True, "")),
                              ("8-Chase Open it", (True, "Open it")), ("Hey Bartholomew, hi", (True, "hi")),
                              ("Hey Chase. Hey Chase, stop", (True, "stop")), ("Hey Jason", (False, "Hey Jason")),
                              ("They chase the dog", (False, "They chase the dog")), ("", (False, ""))):
            self.assertEqual(split_call(heard, names), expect, heard)
        self.assertEqual(split_call("Hey, Jason. What time is it?", names, called=True)[1], "What time is it?")
        self.assertEqual(split_call("Hate Chase what is it?", names, called=True)[1], "what is it?")
        self.assertEqual(split_call("What time is it?", names, called=True), (False, "What time is it?"))

    def test_a_request_in_the_same_breath_arrives_whole_and_in_order(self):
        import main
        from core import wake_word
        me, sent, done = main.ChaseLive.__new__(main.ChaseLive), [], threading.Event()
        me.__dict__.update(_awake=False, _wake_lock=threading.Lock(), _show_idle=done.set, out_queue=mock.MagicMock(),
                           _loop=mock.MagicMock(call_soon_threadsafe=lambda f, item: sent.append(item["data"])))
        detector = mock.MagicMock(talking=True, feed=lambda b: None,
                                  so_far=lambda s: np.zeros(9) if listener._kept[-1] >= b"20" else None)
        listener = me._wake_listener = wake_word.WakeListener(lambda: ({"chase"}, "Chase"), lambda: me.wake(called=True))
        with mock.patch.object(local_ai, "SpeechDetector", return_value=detector), \
             mock.patch.object(wake_word, "QuickEar"), mock.patch.object(wake_word, "is_call", return_value=True):
            for i in range(10, 25):
                listener.feed(str(i).encode())
            self.assertTrue(done.wait(5))
        self.assertTrue(me._awake and me._just_called)
        self.assertEqual(sent, sorted(sent))
        self.assertEqual(sent[:11], [str(i).encode() for i in range(10, 21)])

    def test_a_goodbye_is_sleep_and_nothing_more(self):
        from main import _FAREWELL
        for heard in ("bye bye", "goodbye chase", "okay thanks bye", "good night", "that s all for now", "go to sleep"):
            self.assertTrue(_FAREWELL.fullmatch(heard), heard)
        from main import _asked_to_close
        for said, closes in (("Quit Chase.", True), ("turn yourself off", True), ("I'm done for today.", False)):
            history = [{"role": "user", "content": f"[Now: 20:10; use_app is busy with: close the tab]\n{said}"},
                       {"role": "assistant", "content": ""}]
            self.assertEqual(_asked_to_close(history), closes, said)
        self.assertFalse(_asked_to_close([]))
        for heard in ("say goodbye to my sister", "what does bye mean", "that s all i know about it", "thanks", ""):
            self.assertFalse(_FAREWELL.fullmatch(heard), heard)

    def test_sleeps_only_when_the_conversation_is_over(self):
        import main
        me  = main.ChaseLive.__new__(main.ChaseLive)
        old = time.monotonic() - 60
        for change, sleeps in (({}, True), ({"_is_speaking": True}, False), ({"_turn_open": True}, False),
                               ({"session": mock.MagicMock(busy=True)}, False), ({"session": None}, True),
                               ({"_last_spoke": time.monotonic()}, False), ({"_last_user_speech": time.monotonic()}, False)):
            me.__dict__.update({"_is_speaking": False, "_turn_open": False, "session": mock.MagicMock(busy=False),
                                "_last_spoke": old, "_last_user_speech": old, **change})
            self.assertEqual(me._done_talking(), sleeps, change)


class Window(unittest.TestCase):
    def setUp(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import ui
        self.ui, self.app = ui, ui.QApplication.instance() or ui.QApplication([])

    def test_reads_log_lines(self):
        parse = self.ui.LogWidget.parse
        for line, expect in (("You: open Notepad: now", ("you", "open Notepad: now")), ("Max: Done.", ("ai", "Done.")),
                             ("SYS: 🖱 1. click \"Save\"", ("sys", "1. click \"Save\"")),
                             ("SYS: Interrupted", ("sys", "Interrupted")), ("ERR: no", ("err", "no")),
                             ("[Computer] scroll", ("sys", "[Computer] scroll")), ("At 5:30 PM", ("sys", "At 5:30 PM"))):
            self.assertEqual(parse(line, "Max"), expect)

    def test_dial_draws_in_every_state_and_size(self):
        hud = self.ui.HudCanvas("", "CHASE")
        hud.set_notes([("Network", "1 KB/s")])
        hud.set_words("you", "hi")
        hud.set_words("ai", "a long answer " * 40)
        for size in ((300, 300), (820, 420), (1500, 950)):
            hud.resize(*size)
            for style, hud.mode in (("core", "jarvis"), ("core", "friday"), ("core", "ultron"), ("face", "ultron")):
                hud.hud_style = style
                for hud.state in ("LISTENING", "THINKING", "SPEAKING", "SOMETHING NEW"):
                    for hud.muted in (False, True):
                        hud._step()
                        self.assertFalse(hud.grab().isNull())
        hud.set_words("you", "next")
        self.assertEqual(hud._words["ai"], "")
        hud._tmr.stop()

    def test_a_mode_changes_everything_at_once(self):
        old = self.ui.current_palette()
        settings = {"ai_provider": "local", "os_system": "windows", "ui_color": "#ff000b"}
        with mock.patch.object(config_manager, "load_api_keys", side_effect=lambda: dict(settings)), \
             mock.patch.object(self.ui, "_read_full_config", side_effect=lambda: dict(settings)), \
             mock.patch.object(config_manager, "_patch_config", side_effect=lambda **kw: settings.update(kw)):
            self.assertEqual(config_manager.get_mode(), "ultron")       # nothing chosen yet: the nearest colour
            win = self.ui.MainWindow("")
            win.on_voice_change = mock.Mock()
            for name, mode in modes.MODES.items():
                win._mode_btns[name].click()
                self.assertEqual((settings["mode"], settings["voice_name"], settings["ui_color"], win.hud.mode),
                                 (name, mode["voice"], mode["colour"], name))
                self.assertIn(mode["voice"], config_manager.AVAILABLE_VOICES)
                self.assertIn(mode["voice"], local_ai._VOICES)
                self.assertEqual([m for m, b in win._mode_btns.items() if b.lit], [name])
                for size in ((820, 580), (1280, 800)):
                    win.resize(*size)
                    self.assertFalse(win.grab().isNull())
            self.assertEqual(win.on_voice_change.call_count, 3)
        for timer in win.findChildren(self.ui.QTimer):
            timer.stop()
        now = self.ui.current_palette()
        for key, colour in old.items():
            setattr(self.ui.C, key, colour)
        self.ui.retheme_all_widgets(now, old)

    def test_what_was_said_follows_the_colour(self):
        log = self.ui.LogWidget()
        for text, colour in (("CHASE", "#ff0000"), (" hello", "#ffffff"), ("CHASE", "#ff0000")):
            fmt = self.ui.QTextCharFormat()
            fmt.setForeground(self.ui.QColor(colour))
            log.textCursor().insertText(text, fmt)
        log.recolour({"#ff0000": "#2fb4ff"})
        cursor, seen = log.textCursor(), []
        for at in (1, 8, 14):
            cursor.setPosition(at)
            seen.append(cursor.charFormat().foreground().color().name())
        self.assertEqual(seen, ["#2fb4ff", "#ffffff", "#2fb4ff"])

    def test_orb_follows_the_conversation(self):
        import orb
        win = mock.MagicMock(asked=None, unseen=False, _assistant_name="CHASE", hud=self.ui.HudCanvas("", "CHASE"))
        with mock.patch.object(config_manager, "load_api_keys", return_value={"orb_at": [-9000, 99999]}):
            o = orb.Orb(win)                    # saved on a screen that is gone
        self.assertTrue(self.app.primaryScreen().availableGeometry().contains(o._centre()))

        def after(state, muted=False):
            win.hud.state, win.hud.muted = state, muted
            for _ in range(40):
                o._tick()
            self.assertFalse(o.grab().isNull())
            return o._r, not o._bubble.isHidden()
        self.assertEqual(after("SLEEPING"), (orb._ASLEEP, False))
        self.assertEqual(after("LISTENING"), (orb._AWAKE, True))
        win.asked = ("Send it?", "to Rahul")    # a question outranks being asleep
        self.assertEqual(after("SLEEPING"), (orb._AWAKE, True))
        self.assertFalse(o._bubble._yes.isHidden())
        win.asked, o._until = None, 0
        self.assertEqual(after("SLEEPING", muted=True), (orb._ASLEEP, False))
        o._tmr.stop(), win.hud._tmr.stop(), o._bubble.close(), o.close()


if __name__ == "__main__":
    unittest.main()
