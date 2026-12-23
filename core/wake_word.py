"""
Waking CHASE by voice: "Hey Chase", or "Hey" and whatever name it was given.

While CHASE is asleep the microphone comes here and nowhere else. A tiny speech
detector (well under 1% of a processor) waits for someone to talk; only then is
the opening of the sentence turned into words, on this computer, and compared
with the name. Nothing is kept or sent. Because the words decide, any name works
and there is no separate wake-word model to download.
"""
from __future__ import annotations

import queue
import re
import threading
from collections import deque
from functools import lru_cache
from typing import Callable

import numpy as np

from core import local_ai

# How speech recognition tends to write "hey" and "Chase".
_HEY   = {"hey", "hay", "he", "h", "hi", "eh", "ok", "okay", "8"}
_ALIKE = {"chase": {"chace", "chayce", "chaise", "chays", "jace", "jase", "trace"}}
_CALL  = re.compile(r"\W*(\w+)\W+(\w+)(?:'s)?\W*(.*)", re.S)

_LOOK_AT = 1.6        # seconds of a sentence to hear before checking it
_LEAD    = 8          # microphone blocks kept from before the speech, ~0.5 s


def split_call(heard: str, names: set[str], called: bool = False) -> tuple[bool, str]:
    """("Hey Chase, open Notepad") -> (True, "open Notepad"). `called`: it has
    just been woken, so either half is enough to know the call by, however the
    other was spelt: "Hey Jason", "Hate Chase"."""
    firsts = {n.split()[0].lower() for n in names if n.strip()}
    firsts |= {a for n in firsts for a in _ALIKE.get(n, ())}
    if called and (m := _CALL.match(heard)) and (m[1].lower() in _HEY or m[2].lower() in firsts):
        called, heard = True, m[3]
    else:
        called = False
    while (m := _CALL.match(heard)) and m[1].lower() in _HEY and m[2].lower() in firsts:
        called, heard = True, m[3]
    return called, heard.strip()


class QuickEar:
    """Speech recognition for a couple of seconds, some 30 times cheaper than
    local_ai.transcribe: that always works through half a minute of sound, on
    many threads, which would be felt in a game each time someone spoke."""

    _FRAMES = 600         # 6 s. Less is cheaper still, but the words fall apart.

    def __init__(self):
        from faster_whisper import WhisperModel
        from faster_whisper.tokenizer import Tokenizer
        local_ai._get_whisper()                  # downloads the files if need be
        self._model  = WhisperModel(local_ai.WHISPER, device="cpu", compute_type="int8",
                                    cpu_threads=2, local_files_only=True)
        self._tokens = Tokenizer(self._model.hf_tokenizer, False)

    def __call__(self, audio: np.ndarray, hint: str = "") -> str:
        sound = self._model.feature_extractor(audio)[..., :self._FRAMES]
        sound = np.pad(sound, ((0, 0), (0, self._FRAMES - sound.shape[-1])))
        t = self._tokens
        start = [t.sot_prev, *t.encode(" " + hint)] if hint else []
        start += [*t.sot_sequence, t.no_timestamps]
        found = self._model.model.generate(self._model.encode(sound), [start], beam_size=1,
                                           max_length=len(start) + 14)
        return t.decode(found[0].sequences_ids[0]).strip()


@lru_cache(maxsize=1)
def quick_ear() -> QuickEar:
    return QuickEar()


def is_call(hear: Callable[..., str], audio: np.ndarray, names: set[str], name: str) -> bool:
    if split_call(hear(audio), names)[0]:
        return True
    # Listen again to just the first words with the name in mind. That settles an
    # accent or a noisy room, and "Hey Jason" still comes back as Jason. As a
    # hint the name must look like one: "Hey CHASE" works far worse.
    first = audio[:int(1.2 * local_ai.MIC_RATE)]
    return split_call(hear(first, f"Hey {name.split()[0].capitalize()}"), names)[0]


class WakeListener:
    """feed() it microphone blocks; it calls on_wake() from its own thread."""

    def __init__(self, names: Callable[[], tuple[set[str], str]], on_wake: Callable[[], None]):
        self._names, self._on_wake = names, on_wake
        self._queue: queue.Queue = queue.Queue(maxsize=200)
        self._kept: deque = deque()          # the sentence so far, as raw blocks
        self._thread: threading.Thread | None = None

    def feed(self, block: bytes) -> None:
        """From the microphone callback: never blocks."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True, name="wake")
            self._thread.start()
        try:
            self._queue.put_nowait(block)
        except queue.Full:
            pass

    def take(self) -> list[bytes]:
        """Everything heard since the sentence began, so that a request made in
        the same breath as the name is not lost."""
        blocks = list(self._kept)
        self._kept.clear()
        while True:
            try:
                blocks.append(self._queue.get_nowait())
            except queue.Empty:
                return blocks

    def _loop(self) -> None:
        detector, hear, checked = local_ai.SpeechDetector(silence_ms=350), quick_ear(), False
        while True:
            block = self._queue.get()
            try:
                self._kept.append(block)
                whole   = detector.feed(block)
                opening = whole if whole is not None else detector.so_far(_LOOK_AT)
                woken   = False
                if opening is not None and not checked:
                    checked = True
                    woken   = is_call(hear, opening[:int(2 * local_ai.MIC_RATE)], *self._names())
                if woken:
                    self._on_wake()
                    detector.reset()
                if woken or not detector.talking:
                    checked = False
                    while len(self._kept) > _LEAD:
                        self._kept.popleft()
            except Exception as e:
                print(f"[Wake] {e}")
                self._kept.clear()
                detector.reset()
                checked = False
