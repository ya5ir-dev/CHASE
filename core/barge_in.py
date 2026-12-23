"""
Hearing someone talk over CHASE, and stopping for them.

Most laptops cancel the speakers out of the microphone themselves. There, any
voice heard while CHASE talks is a person: it pauses at once, listens to the
first word or two, and then either stops for good or, after a cough or an
"mhm", carries on. That the microphone is `clean` is not assumed but noticed:
CHASE has been talking for a while and no voice came back.

On other machines the microphone hears CHASE too. Pausing for every sound would
then chop up each reply, so there the words must first show it is someone else.
"""
from __future__ import annotations

import queue
import threading
from collections import deque
from typing import Callable

from core import local_ai
from core.wake_word import quick_ear

_PAUSE_AT = 0.16      # seconds of voice before CHASE pauses
_LOOK_AT  = 0.35      # ... before the words are looked at, and then every
_LOOK_GAP = 0.4
_PROOF    = 25        # blocks (~1.6 s) without a voice: the microphone is clean
_LEAD     = 8         # blocks kept from before a voice was noticed


class BargeIn:
    """feed() it microphone blocks while CHASE talks. From its own thread it calls
    judge(heard, clean) -> "yes", "maybe" (believed the second time), "echo" or "";
    hold(True/False) to pause and carry on; and cut() to stop for good."""

    def __init__(self, judge: Callable[[str, bool], str], hold: Callable[[bool], None],
                 cut: Callable[[], None]):
        self._judge, self._hold, self._cut = judge, hold, cut
        self.clean = False
        self._quiet = 0
        self._talking = False
        self._queue: queue.Queue = queue.Queue(maxsize=200)
        self._kept: deque = deque(maxlen=94)         # ~6 s
        self._thread: threading.Thread | None = None

    def feed(self, block: bytes | None) -> None:
        """From the microphone callback: never blocks. None starts afresh."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True, name="barge-in")
            self._thread.start()
        try:
            self._queue.put_nowait(block)
        except queue.Full:
            pass

    def take(self) -> list[bytes]:
        """What the person has said so far, or nothing if nobody is talking."""
        blocks = list(self._kept) if self._talking else []
        while True:
            try:
                block = self._queue.get_nowait()
            except queue.Empty:
                break
            if self._talking and block:
                blocks.append(block)
        self.feed(None)
        # Not clean: the start of it is CHASE, so only the last 3 s are used.
        return blocks if self.clean else blocks[-47:]

    def _loop(self) -> None:
        detector, hear = local_ai.SpeechDetector(silence_ms=450), quick_ear()
        held, maybe, look = False, False, _LOOK_AT
        while True:
            block = self._queue.get()
            try:
                if block is None:
                    detector.reset()
                    self._kept.clear()
                    self._talking = held = maybe = False
                    look = _LOOK_AT
                    continue
                self._kept.append(block)
                whole = detector.feed(block)
                self._talking = detector.talking or whole is not None
                if not self._talking:
                    self._quiet += 1
                    self.clean |= self._quiet >= _PROOF
                    while len(self._kept) > _LEAD:
                        self._kept.popleft()
                    if held:
                        self._hold(False)
                    held, look = False, _LOOK_AT
                    continue
                self._quiet = 0
                if self.clean and not held and detector.voiced >= _PAUSE_AT:
                    held = True
                    self._hold(True)
                if whole is None and detector.voiced < look:
                    continue
                look  = detector.voiced + _LOOK_GAP
                sound = whole if whole is not None else detector.so_far(0)
                verdict = self._judge(hear(sound[-5 * local_ai.MIC_RATE:]), self.clean)
                if verdict == "yes" or (verdict == "maybe" and maybe):
                    self._cut()
                    continue
                maybe = verdict == "maybe"
                if verdict == "echo":
                    self.clean = False
                if held and (whole is not None or verdict == "echo"):
                    held = False
                    self._hold(False)
                if whole is not None:
                    self._talking, look = False, _LOOK_AT
            except Exception as e:
                print(f"[BargeIn] {e}")
                self._hold(False)
                self.feed(None)
