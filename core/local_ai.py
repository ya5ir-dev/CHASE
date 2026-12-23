"""
CHASE's brain, ears and voice, running on this computer.

    ears   Whisper  (faster-whisper, CPU)   speech -> text
    brain  Qwen     (Ollama, GPU)           text, images, tools
    voice  Kokoro   (kokoro-onnx, CPU)      text -> speech

LocalSession offers the same few methods as a Gemini Live session, so main.py
runs one audio, tool and avatar pipeline whichever of the two is behind it.
Nothing here needs an API key or has a usage limit.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import requests

MODEL   = "qwen3.5:4b"
WHISPER = "base.en"
# One size for every request: Ollama reloads the model whenever this changes.
NUM_CTX = 32768
_TRIM_AT = 24000              # prompt tokens at which old conversation is dropped

_USER_SERVER = "http://127.0.0.1:11434"
_OWN_PORT    = 11435

MIC_RATE = 16000
_FRAME   = 512                # samples per speech-detector step (32 ms)

_BASE = Path(__file__).resolve().parent.parent
_VOICE_DIRS = (_BASE / "models",
               Path.home() / ".cache/hyperframes/tts/models",
               Path.home() / ".cache/hyperframes/tts/voices")
_VOICE_URL = ("https://github.com/thewh1teagle/kokoro-onnx/releases/download/"
              "model-files-v1.0/")
# The voice picker's names, and the Kokoro voice behind each.
_VOICES = {"Charon": "bm_george", "Puck": "am_puck", "Kore": "af_kore",
           "Fenrir": "am_fenrir", "Aoede": "af_aoede", "Leda": "bf_emma", "Algenib": "bm_lewis"}


def enabled() -> bool:
    from memory.config_manager import get_ai_provider
    return get_ai_provider() == "local"


# ── Brain: Ollama ─────────────────────────────────────────────────────────────

_server_lock = threading.Lock()
_server_url  = ""
_server_proc = None
_server_job  = None           # closing this handle ends the server with CHASE


def _has_model(url: str) -> bool:
    try:
        tags = requests.get(f"{url}/api/tags", timeout=3).json().get("models", [])
    except (requests.RequestException, ValueError):
        return False
    return any(m.get("name") == MODEL for m in tags)


def _start_own_server() -> None:
    global _server_proc, _server_job
    env = dict(os.environ)
    # resolve(): Ollama cannot read models through a linked folder, which is what
    # ~/.ollama/models becomes when they have been moved to another drive.
    models = Path(env.get("OLLAMA_MODELS") or Path.home() / ".ollama/models").resolve()
    env.update(OLLAMA_HOST=f"127.0.0.1:{_OWN_PORT}", OLLAMA_MODELS=str(models),
               OLLAMA_NOPRUNE="1")      # never tidy up the user's own model files
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        _server_proc = subprocess.Popen(
            ["ollama", "serve"], env=env, creationflags=flags,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        raise RuntimeError("Ollama is not installed. Get it from https://ollama.com") from None
    if sys.platform == "win32":
        try:
            import win32job
            job  = win32job.CreateJobObject(None, "")
            kind = win32job.JobObjectExtendedLimitInformation
            info = win32job.QueryInformationJobObject(job, kind)
            info["BasicLimitInformation"]["LimitFlags"] = win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(job, kind, info)
            win32job.AssignProcessToJobObject(job, int(_server_proc._handle))
            _server_job = job
        except Exception as e:
            print(f"[LocalAI] The model server may outlive CHASE: {e}")


def server() -> str:
    """Address of an Ollama that has the model. Starts a private one if needed."""
    global _server_url
    with _server_lock:
        for url in filter(None, (_server_url, _USER_SERVER, f"http://127.0.0.1:{_OWN_PORT}")):
            if _has_model(url):
                _server_url = url
                return url
        _server_url = ""
        if _server_proc is None or _server_proc.poll() is not None:
            _start_own_server()
        own = f"http://127.0.0.1:{_OWN_PORT}"
        for _ in range(60):
            try:
                requests.get(own, timeout=1)
                break
            except requests.RequestException:
                time.sleep(0.25)
        if not _has_model(own):
            raise RuntimeError(f"the AI model is missing. Run: ollama pull {MODEL}")
        _server_url = own
        return own


def _post(messages: list, *, tools=None, format=None, stream=False, timeout=120, **options):
    url  = server()
    body = {"model": MODEL, "messages": messages, "think": False, "stream": stream,
            "truncate": False,            # an error beats quietly losing the start
            # A private server ends with CHASE; the user's own must be given back.
            "keep_alive": -1 if url.endswith(str(_OWN_PORT)) else "30m",
            "options": {"num_ctx": NUM_CTX, "temperature": 0.3, **options}}
    if tools:
        body["tools"] = tools
    if format:
        body["format"] = format               # a JSON schema the answer must fit
    r = requests.post(f"{url}/api/chat", json=body, stream=stream, timeout=(5, timeout))
    if r.status_code != 200:
        try:
            msg = r.json().get("error", "")
        except ValueError:
            msg = r.text[:200]
        raise RuntimeError(msg or f"the model server answered {r.status_code}")
    return r


def _split_contents(contents) -> tuple[str, list[str]]:
    """Text and base64 images out of any shape the Gemini call sites pass."""
    texts, images = [], []

    def media(data, mime):
        raw = base64.b64decode(data) if isinstance(data, str) else data
        if (mime or "").startswith("audio/"):
            texts.append("Transcript of the audio:\n" + transcribe(io.BytesIO(raw)))
        elif (mime or "").startswith("image/"):
            images.append(base64.b64encode(raw).decode("ascii"))
        else:
            raise ValueError(f"the local model cannot read {mime or 'this kind of file'}")

    for item in contents if isinstance(contents, (list, tuple)) else [contents]:
        blob = item.get("inline_data", item) if isinstance(item, dict) else getattr(item, "inline_data", None)
        if isinstance(item, str):
            texts.append(item)
        elif isinstance(blob, dict) and "data" in blob:
            media(blob["data"], blob.get("mime_type"))
        elif blob is not None and not isinstance(blob, dict):
            media(blob.data, blob.mime_type)
        elif hasattr(item, "save"):                       # a PIL image
            buf = io.BytesIO()
            item.convert("RGB").save(buf, format="PNG")
            images.append(base64.b64encode(buf.getvalue()).decode("ascii"))
        else:
            texts.append(item["text"] if isinstance(item, dict) else item.text)
    return "\n\n".join(texts), images


def ask(contents, system: str = "", timeout: float = 120) -> str:
    """One question, one answer, outside the conversation. Raises on failure,
    including an answer that was cut off: callers save these to files."""
    text, images = _split_contents(contents)
    user = {"role": "user", "content": text}
    if images:
        user["images"] = images
    messages = ([{"role": "system", "content": system}] if system else []) + [user]
    reply = _post(messages, timeout=timeout, num_predict=8192).json()
    if reply.get("done_reason") == "length":
        raise RuntimeError("the answer was too long and was cut off")
    return (reply["message"].get("content") or "").strip()


def _json_schema(node):
    """Gemini tool schemas use upper-case type names; JSON Schema does not."""
    if isinstance(node, dict):
        return {k: v.lower() if k == "type" and isinstance(v, str) else _json_schema(v)
                for k, v in node.items()}
    return [_json_schema(x) for x in node] if isinstance(node, list) else node


def to_tools(declarations: list) -> list:
    return [{"type": "function", "function": {
                "name": d["name"], "description": d.get("description", ""),
                "parameters": _json_schema(d.get("parameters")
                                           or {"type": "object", "properties": {}})}}
            for d in declarations]


# ── Ears: Whisper, and the detector that decides when you have finished ───────

_load_lock = threading.Lock()
_whisper = None
_kokoro  = None


def _get_whisper():
    global _whisper
    with _load_lock:
        if _whisper is None:
            from faster_whisper import WhisperModel
            setup = dict(device="cpu", compute_type="int8",
                         cpu_threads=max(4, (os.cpu_count() or 4) * 3 // 5))
            try:
                _whisper = WhisperModel(WHISPER, local_files_only=True, **setup)
            except Exception:
                print(f"[LocalAI] Downloading speech recognition ({WHISPER}, about 140 MB)…")
                _whisper = WhisperModel(WHISPER, **setup)
        return _whisper


def transcribe(audio, **options) -> str:
    """Speech to text. `audio` is 16 kHz float32 samples, or a file."""
    segments, _ = _get_whisper().transcribe(
        audio, language="en", beam_size=1, condition_on_previous_text=False, **options)
    # Whisper invents a polite phrase for noise; it also says it doubts itself.
    return " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()


class SpeechDetector:
    """Feed microphone PCM; get each finished utterance back as float32."""

    def __init__(self, silence_ms: int = 650):
        import faster_whisper
        import onnxruntime
        opts = onnxruntime.SessionOptions()
        opts.inter_op_num_threads = opts.intra_op_num_threads = 1
        self._net = onnxruntime.InferenceSession(
            str(Path(faster_whisper.__file__).parent / "assets/silero_vad_v6.onnx"),
            opts, providers=["CPUExecutionProvider"])
        self._quiet_frames = max(1, silence_ms * MIC_RATE // 1000 // _FRAME)
        self._gap = silence_ms / 1000
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), np.float32)
        self._c = np.zeros((1, 1, 128), np.float32)
        self._context = np.zeros(64, np.float32)
        self._left  = np.zeros(0, np.float32)
        self._lead  = deque(maxlen=10)       # the moment before speech was noticed
        self._voice: list = []
        self._loud = self._quiet = 0
        self._last = 0.0

    @property
    def talking(self) -> bool:
        return bool(self._voice)

    @property
    def voiced(self) -> float:
        """Seconds of actual voice in the sentence being spoken."""
        return self._loud * _FRAME / MIC_RATE

    def so_far(self, seconds: float):
        """The sentence being spoken, once there is at least that much of it."""
        return np.concatenate(self._voice) if len(self._voice) * _FRAME >= seconds * MIC_RATE else None

    def _finish(self):
        voice, loud = self._voice, self._loud
        self.reset()
        # Under ~190 ms of actual speech is a click or a cough.
        return np.concatenate(voice) if loud >= 6 else None

    def feed(self, pcm: bytes):
        self._last = time.monotonic()
        x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
        x = np.concatenate([self._left, x])
        whole = len(x) // _FRAME * _FRAME
        self._left = x[whole:]
        for i in range(0, whole, _FRAME):
            frame = x[i:i + _FRAME]
            p, self._h, self._c = self._net.run(None, {
                "input": np.concatenate([self._context, frame])[None], "h": self._h, "c": self._c})
            self._context = frame[-64:]
            p = float(np.asarray(p).reshape(-1)[0])
            if not self._voice:
                self._lead.append(frame)
                if p > 0.5:
                    self._voice, self._loud, self._quiet = list(self._lead), 1, 0
                continue
            self._voice.append(frame)
            if p > 0.35:
                self._loud += 1
                self._quiet = 0
            else:
                self._quiet += 1
            if self._quiet >= self._quiet_frames or len(self._voice) * _FRAME >= 30 * MIC_RATE:
                self._left = x[i + _FRAME:]
                left, done = self._left, self._finish()
                self._left = left[-_FRAME:]
                return done
        return None

    def expire(self):
        """The microphone stopped sending mid-sentence: push-to-talk was
        released, or CHASE began to speak. That ends the sentence too."""
        if self._voice and time.monotonic() - self._last > self._gap:
            return self._finish()
        return None


# ── Voice: Kokoro ─────────────────────────────────────────────────────────────

def _voice_file(name: str) -> str:
    for d in _VOICE_DIRS:
        if (d / name).is_file():
            return str(d / name)
    target = _VOICE_DIRS[0] / name
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"[LocalAI] Downloading the voice file {name} (one time)…")
    part = target.with_name(name + ".tmp")
    with requests.get(_VOICE_URL + name, stream=True, timeout=30) as r:
        r.raise_for_status()
        with open(part, "wb") as f:
            for block in r.iter_content(1 << 20):
                f.write(block)
    part.replace(target)
    return str(target)


def _get_kokoro():
    global _kokoro
    with _load_lock:
        if _kokoro is None:
            import onnxruntime
            from kokoro_onnx import Kokoro
            # Hardly slower than using every core, and it leaves room to go on
            # listening for an interruption while the next sentence is made.
            opts = onnxruntime.SessionOptions()
            opts.intra_op_num_threads = min(4, os.cpu_count() or 4)
            _kokoro = Kokoro.from_session(
                onnxruntime.InferenceSession(_voice_file("kokoro-v1.0.onnx"), opts,
                                             providers=["CPUExecutionProvider"]),
                _voice_file("voices-v1.0.bin"))
        return _kokoro


def speakable(text: str) -> str:
    """Drop what should be seen rather than heard: markdown, links, emoji."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*`#~]+", "", text)
    text = re.sub(r"[_|>]+|^\s*[-•]\s+", " ", text, flags=re.M)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)
    return " ".join(text.split())


def synthesize(text: str, voice: str) -> bytes:
    """24 kHz mono int16, which is exactly what main.py's player expects."""
    name = _VOICES.get(voice, "bm_george")
    samples, _rate = _get_kokoro().create(
        text, voice=name, lang="en-gb" if name.startswith("b") else "en-us")
    return (np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes()


# A sentence is finished once whitespace follows it, so "3.5" stays whole.
_SENTENCE_END = re.compile(r"(?<=[.!?…])\s+|\n+")
# Making speech takes about a third as long as saying it, so a reply opens with
# its first clause instead of leaving the user in silence for a whole sentence.
_FIRST_PAUSE = re.compile(r"(?<=[.!?…])\s+|\n+|(?<=[,;:])\s+(?<=.{20})")


# ── Commands that need no thinking ────────────────────────────────────────────
# Whole sentences only, so nothing with more to it is ever cut short.
_INSTANT = {phrase: action for action, phrases in {
    "volume_up":   "volume up|turn it up|turn the volume up|turn up the volume|louder",
    "volume_down": "volume down|turn it down|turn the volume down|turn down the volume|quieter",
    "play_pause":  "pause the music|pause the video|pause music|resume the music|resume music|play pause",
    "next_track":  "next song|next track|skip this song|skip song|play the next song",
    "prev_track":  "previous song|previous track|last song|play the previous song",
    "lock_screen": "lock my computer|lock the computer|lock my pc|lock the screen|lock my screen",
}.items() for phrase in phrases.split("|")}


_MODE = re.compile(r"(?:(?:switch|change|go|turn)(?: back)? (?:to |into |on )?|activate |enable )?"
                   r"(jarvis|friday|ultron)(?: mode)?(?: on)?")


def instant_command(text: str, name: str = "") -> dict | None:
    """The tool call for a plain command like "volume up", without the model."""
    said = re.sub(rf"^(?:(?:hey|ok|okay|please|chase|{re.escape(name.lower() or 'chase')}) )+| please$", "",
                  " ".join(re.findall(r"[a-z]+", text.lower())))
    mode = _MODE.fullmatch(said)
    # "Hey Jarvis" is somebody being called, and "Friday" alone may answer "which day?"
    if mode and (" " in said or text.lower().strip(" .!?") in {"jarvis", "ultron"} - {name.lower()}):
        return {"function": {"name": "mode", "arguments": {"mode": mode[1]}}}
    words = re.findall(r"[a-z]+", text.lower())
    extra = {"hey", "ok", "okay", "please", "chase", "jarvis", name.lower()}
    action = _INSTANT.get(" ".join(w for w in words if w not in extra))
    return action and {"function": {"name": "computer_settings", "arguments": {"action": action}}}


# ── The session main.py talks to ──────────────────────────────────────────────

def _event(**kw):
    base = dict(data=None, server_content=None, tool_call=None, session_resumption_update=None)
    return SimpleNamespace(**{**base, **kw})


def _content(said=None, heard=None, done=False):
    text = lambda t: SimpleNamespace(text=t) if t else None
    return _event(server_content=SimpleNamespace(
        output_transcription=text(said), input_transcription=text(heard), turn_complete=done))


class LocalAI:
    """Lives as long as the app; its conversation survives a rebuilt session."""

    def __init__(self):
        self.history: list[dict] = []

    def connect(self, config: dict) -> "LocalSession":
        return LocalSession(self, config)


class LocalSession:
    def __init__(self, ai: LocalAI, config: dict):
        self._history = ai.history
        # A session that ended mid-tool leaves a question nothing will ever answer.
        while self._history and self._history[-1].get("tool_calls"):
            self._history.pop()
        self.configure(config)
        self._cancel  = threading.Event()
        self._working = False
        self._tasks: list = []

    def configure(self, config: dict) -> None:
        """Also while it runs: a new voice or manner starts with the next sentence."""
        self._system  = {"role": "system", "content": config["system"]}
        self._tools   = to_tools(config["tools"])
        self._voice   = config["voice"]
        self._silence = config.get("silence_ms", 650)
        self._name    = config.get("name", "")
        self._for_me  = config.get("for_me", lambda heard: heard)
        self._status  = config.get("status", lambda: "")
        self._interrupt = config.get("interrupt", lambda: None)

    async def __aenter__(self):
        self._loop = asyncio.get_running_loop()
        self._in   = asyncio.Queue()          # what the user said or typed, or an alert
        self._out  = asyncio.Queue()          # what main.py should react to
        self._tool_results = asyncio.Queue()

        def warm_model():
            # Loads the model and reads the long instructions once, up front, so
            # the first real question does not have to wait for either.
            _post([self._system, {"role": "user", "content": "hi"}],
                  tools=self._tools, timeout=300, num_predict=1).close()

        detector, *_ = await asyncio.gather(
            asyncio.to_thread(SpeechDetector, self._silence),
            asyncio.to_thread(_get_whisper),
            asyncio.to_thread(synthesize, "Ready.", self._voice),
            asyncio.to_thread(warm_model))
        self._detector = detector
        self._tasks = [asyncio.create_task(self._guard(t)) for t in (self._converse(), self._watch_mic())]
        return self

    async def __aexit__(self, *_):
        self._cancel.set()
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _guard(self, job):
        try:
            await job
        except Exception as e:
            self._out.put_nowait(e)           # receive() raises it for main.py

    # ── what main.py calls ───────────────────────────────────────────────────

    async def send_realtime_input(self, audio):
        self._heard(self._detector.feed(audio.data))

    async def send_client_content(self, turns, turn_complete=True):
        text, images = _split_contents(turns["parts"])
        self._in.put_nowait((text, images))

    async def send_tool_response(self, function_responses):
        self._tool_results.put_nowait(function_responses)

    async def receive(self):
        while True:
            event = await self._out.get()
            if isinstance(event, Exception):
                raise event
            yield event

    def cancel(self) -> None:
        """Stop thinking and speaking now. Safe from any thread."""
        self._cancel.set()

    @property
    def busy(self) -> bool:
        """Someone is talking, or something said has not been dealt with yet."""
        return self._working or self._detector.talking or not self._in.empty()

    # ── listening ────────────────────────────────────────────────────────────

    def _heard(self, utterance) -> None:
        if utterance is None:
            return
        if self._working:
            self._tasks.append(asyncio.create_task(self._guard(self._change_course(utterance))))
        else:
            self._in.put_nowait(utterance)

    async def _change_course(self, utterance) -> None:
        """Said while an answer is still being worked out: "no, the other one".
        That answer is dropped, and the next one takes both into account."""
        text = await asyncio.to_thread(transcribe, utterance)
        text = self._for_me(text) if re.search(r"\w", text) else ""
        if text:
            self._interrupt()                 # it may have just begun to speak
            self._cancel.set()
            self._in.put_nowait(text)

    async def _watch_mic(self):
        while True:
            await asyncio.sleep(0.1)
            self._heard(self._detector.expire())

    # ── answering ────────────────────────────────────────────────────────────

    async def _converse(self):
        while True:
            self._working = False
            item = await self._in.get()
            self._working = True
            self._cancel.clear()
            if isinstance(item, np.ndarray):
                text, images = await asyncio.to_thread(transcribe, item), []
                text = self._for_me(text) if re.search(r"\w", text) else ""
                if not text:
                    continue
                self._out.put_nowait(_content(heard=text))
            elif isinstance(item, str):       # heard and checked already
                text, images = item, []
                self._out.put_nowait(_content(heard=text))
            else:
                text, images = item
            # The clock goes with the message, not in the instructions: a session
            # lasts for hours, and unchanged instructions stay cached.
            message = {"role": "user",
                       "content": f"[Now: {datetime.now():%A %Y-%m-%d %H:%M}{self._status()}]\n{text}"}
            if images:
                message["images"] = images
            self._history.append(message)
            if await self._answer(instant_command(text, self._name)):
                self._out.put_nowait(_content(done=True))

    async def _answer(self, command: dict | None = None) -> bool:
        """Reply to the conversation so far, running tools as asked. False when
        an image is about to follow and the turn is therefore not over."""
        for _ in range(12):                   # a runaway chain of tools ends here
            if command:
                text, calls, used, command = "", [command], 0, None
            else:
                text, calls, used = await asyncio.to_thread(self._generate)
            reply = {"role": "assistant", "content": text}
            if calls and not self._cancel.is_set():
                reply["tool_calls"] = calls
            self._history.append(reply)
            for m in self._history:
                m.pop("images", None)         # seen once; too large to keep resending
            if used > _TRIM_AT:
                self._trim()
            if "tool_calls" not in reply:
                return True

            self._out.put_nowait(_event(tool_call=SimpleNamespace(function_calls=[
                SimpleNamespace(id=str(i), name=c["function"]["name"],
                                args=c["function"].get("arguments") or {})
                for i, c in enumerate(calls)])))
            results = await self._tool_results.get()
            image_next = False
            for r in results:
                result = str((r.response or {}).get("result", ""))
                image_next |= result.startswith("[VISION_ACTIVE]")
                self._history.append({"role": "tool", "tool_name": r.name, "content": result})
            if image_next:
                return False
            if self._cancel.is_set():
                return True
        return True

    def _trim(self) -> None:
        """Forget the older half, cutting where a user message starts."""
        starts = [i for i, m in enumerate(self._history) if m["role"] == "user"]
        if len(starts) > 1:
            del self._history[:starts[len(starts) // 2]]

    def _generate(self):
        """Runs in a thread: stream the reply, speaking each sentence as soon as
        it is complete while the next one is still being written."""
        sentences: queue.Queue = queue.Queue()
        speaker = threading.Thread(target=self._speak, args=(sentences,), daemon=True)
        speaker.start()
        text, spoken, calls, used = "", 0, [], 0
        try:
            with _post([self._system, *self._history], tools=self._tools,
                       stream=True, num_predict=1024) as r:
                for line in r.iter_lines():
                    if self._cancel.is_set():
                        break
                    part = json.loads(line)
                    if "error" in part:
                        raise RuntimeError(part["error"])
                    text  += part["message"].get("content") or ""
                    calls += part["message"].get("tool_calls") or []
                    used   = part.get("prompt_eval_count", used)
                    while (end := (_SENTENCE_END if spoken else _FIRST_PAUSE).search(text, spoken)):
                        sentences.put(text[spoken:end.start()])
                        spoken = end.end()
            sentences.put(text[spoken:])
        finally:
            sentences.put(None)
            speaker.join()
        return text.strip(), calls, used

    def _speak(self, sentences: queue.Queue) -> None:
        emit = lambda e: self._loop.call_soon_threadsafe(self._out.put_nowait, e)
        while (raw := sentences.get()) is not None:
            text = speakable(raw)
            if self._cancel.is_set() or not re.search(r"\w", text):
                continue
            try:
                audio = synthesize(text, self._voice)
            except Exception as e:
                print(f"[LocalAI] Could not speak: {e}")
                audio = None                  # the words still reach the log
            if not self._cancel.is_set():
                emit(_content(said=text))
                if audio:
                    emit(_event(data=audio))
