# CHASE

A voice assistant for your computer. It listens, talks back, sees your screen, and controls apps, files and the browser. Runs on Windows, macOS and Linux.

CHASE is a modified version of [Mark LV](https://github.com/FatihMakes/Mark-LV) by **FatihMakes**. See [Credits and licence](#credits-and-licence).

## Quick start

```bash
python setup.py        # installs what your OS needs
python main.py
```

Needs Python 3.11 or newer, a microphone and speakers. On first launch, paste a Gemini API key when asked.

## What it can do

- **Talk:** live voice conversation, or type instead. Push-to-talk is Ctrl+Space.
- **Control the computer:** apps, volume, brightness, windows, keyboard and mouse.
- **Files:** find, read, write, move, rename and organise files in your user folder. Say "undo" to reverse a change.
- **Web:** search, news, weather, and browser control.
- **See:** answer questions about your screen or webcam.
- **Remember:** keeps facts about you in a local file you can view and delete.
- **Remind:** schedules reminders through your operating system.
- **Phone:** press Remote Control and scan the QR code to use it from your phone on the same Wi-Fi.
- **Plugins:** copy `plugins/_template.py`, edit it, and restart.

The optional wake phrase is still **"Hey Jarvis"**, because that is the phrase the ready-made voice model was trained on.

## Safety

- Restarting, shutting down, switching Wi-Fi, and running AI-written desktop code all wait for you to press a button on screen.
- Moving or copying a file never overwrites another one.
- Phone access is off until you press Remote Control.

## Project layout

| Path | What it holds |
|---|---|
| `main.py` | The live session: audio, tools, reconnecting |
| `ui.py` | The desktop window |
| `actions/` | Built-in skills, one file each |
| `plugins/` | Your own skills |
| `core/` | Model calls, undo, confirmations, avatar, wake word |
| `memory/` | Memory and settings storage |
| `dashboard/` | The phone page and its server |
| `tests/` | Run with `python -m unittest discover tests` |

## Your data

| What | Where |
|---|---|
| API key and settings | `config/api_keys.json` (plain text, so treat it like a password) |
| Phone connection certificate | `config/certs/` |
| What CHASE remembers | `memory/long_term.json` |

Git ignores all three. While a session is open, your voice is streamed to Google's Gemini API.

## Credits and licence

Original project: **Mark LV** by FatihMakes ([GitHub](https://github.com/FatihMakes/Mark-LV), [YouTube](https://www.youtube.com/@FatihMakes)). CHASE renames it and changes its file handling, memory storage, network access and confirmations.

Licensed under [Creative Commons BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): personal and non-commercial use only, with credit. See `LICENSE`.

`core/face_model.obj` is the [MediaPipe](https://github.com/google-ai-edge/mediapipe) canonical face model, Apache License 2.0.
