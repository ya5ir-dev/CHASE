# CHASE

A voice assistant for your computer. It listens, talks back, sees your screen, and controls apps, files and the browser. Runs on Windows, macOS and Linux.

CHASE is a modified version of [Mark LV](https://github.com/FatihMakes/Mark-LV) by **FatihMakes**. See [Credits and licence](#credits-and-licence).

## Quick start

```bash
python setup.py              # installs what your OS needs
ollama pull qwen3.5:4b       # the AI model, about 3.3 GB; skip if you have it
python main.py
```

Needs Python 3.11 or newer, [Ollama](https://ollama.com), a microphone and speakers. A graphics card with 6 GB of memory or more keeps replies quick. There is no API key and no usage limit.

## The AI

Everything runs on your computer:

| Job | Runs on |
|---|---|
| Thinking, seeing, using tools | `qwen3.5:4b` in Ollama |
| Hearing (English) | Whisper `base.en` |
| Speaking | Kokoro |

Speech files already on the computer are reused, and missing ones are downloaded once. If Ollama does not list the model, for example because its folder was moved to another drive, CHASE starts its own private copy and closes it on exit.

To use Google's Gemini instead, add `"ai_provider": "gemini"` and your `gemini_api_key` to `config/api_keys.json`. CHASE never switches to it by itself.

## What it can do

- **Talk:** live voice conversation, or type instead. Push-to-talk is Ctrl+Space. Talk over a reply and it stops within about half a second; "yeah" or "okay" does not stop it. You can also correct yourself while it is still thinking.
- **Control the computer:** apps, music, volume, brightness, windows, keyboard and mouse. Plain commands such as "next song" or "volume up" run at once, without the AI.
- **Work inside apps:** give it a goal, such as "open Spotify and play my liked songs", and it reads the window, clicks and types step by step while you do the talking (Windows). Redirect it while it works ("no, the other one"), or say another task and it does that next. It needs no "Hey Chase" until the job is done.
- **Dictate:** hold Right Ctrl in any app, speak, let go, and your words are typed there (Windows; switch it on under **Controls**).
- **Work on selected text:** highlight something and say "explain this" or "make this more polite".
- **Files:** find, read, write, move, rename and organise files in your user folder. Say "undo" to reverse a change.
- **Web:** search, news, weather, and browser control.
- **See:** answer questions about your screen or webcam.
- **Remember:** keeps facts about you in a local file you can view and delete, and can look up what was said in past conversations.
- **Remind:** timers, alarms and reminders, spoken aloud. The notification appears even when CHASE is closed. Ask what is set, or cancel one.
- **Notes and lists:** "add milk to my shopping list", "what's on my to-do list".
- **Phone:** open **Settings → Use from your phone** and scan the QR code to use it from your phone on the same Wi-Fi.
- **Plugins:** copy `plugins/_template.py`, edit it, and restart.

In a busy room, switch on **Only answer to its name** under **Controls**. CHASE then ignores anything that does not include its name, except a follow-up straight after its reply.

## Modes

CHASE has three characters. Each one changes the colour, the centrepiece, the voice and the manner of speaking, in the large window and the orb alike. The name stays CHASE.

- **Jarvis:** blue, an arc reactor, calm and courteous.
- **Friday:** amber, three rings in orbit, warm and informal.
- **Ultron:** red, a crystal cage, cold and theatrical.

Say "switch to Ultron mode", press its button at the bottom of the large window, or right-click the orb. To keep a mode but change its colour or voice, use **Settings → Personalise**; choosing a mode again sets both back.

## The orb

CHASE starts as a small orb in the corner of the screen and sleeps until you say **"Hey Chase"** (or "Hey" and the name you gave it). You can go straight on: "Hey Chase, open Notepad". After an answer it listens for 10 more seconds, so a follow-up needs no name, and then it goes back to sleep.

- **Click** it to wake it without speaking, to send it back to sleep, or to cut an answer short.
- **Drag** it anywhere; it remembers the place.
- **Double-click** it for the large window. Closing that window brings the orb back.
- **Right-click** it to change mode, mute or quit.
- Say **"bye"** or "good night" to send it to sleep at once. Only "quit" or "close yourself" closes the program.

While it sleeps, sound is checked for the name on this computer and then thrown away. To have CHASE listen all the time instead, switch off **Sleep until "Hey Chase"** under **Controls**; the spoken morning briefing only runs that way.

## Safety

- Restarting, shutting down, switching Wi-Fi, and running AI-written desktop code all wait for you to press a button on screen.
- When CHASE works inside an app, moving the mouse, pressing Escape or saying "stop" ends it. It waits for you to press a button before clicking anything named like Send, Buy or Delete, never fills in password or card fields, and stays out of command windows. Buttons are recognised by their English names.
- Moving or copying a file never overwrites another one.
- Phone access is off until you open **Use from your phone**.

## Project layout

| Path | What it holds |
|---|---|
| `main.py` | The live session: audio, tools, reconnecting |
| `orb.py` | The floating orb |
| `ui.py` | The large window |
| `cockpit.py` | How it is drawn: the frame, the panels and the three centrepieces |
| `actions/` | Built-in skills, one file each |
| `plugins/` | Your own skills |
| `core/` | The local AI (`local_ai.py`), undo, confirmations, avatar, wake word, interruptions |
| `memory/` | Memory and settings storage |
| `dashboard/` | The phone page and its server |
| `tests/` | Run with `python -m unittest discover tests` |

## Your data

| What | Where |
|---|---|
| Settings, and the Gemini key if you use one | `config/api_keys.json` (plain text, so treat it like a password) |
| Phone connection certificate | `config/certs/` |
| What CHASE remembers | `memory/long_term.json` |
| Past conversations (90 days), notes and lists | `memory/chase.db` (not encrypted; delete conversations under **Settings → Memory**) |

Git ignores all of these. Your voice, screen and conversations stay on this computer. Web searches, weather, flights and similar requests still go to the internet. If you switch to Gemini, your voice is streamed to Google.

## Credits and licence

Original project: **Mark LV** by FatihMakes ([GitHub](https://github.com/FatihMakes/Mark-LV), [YouTube](https://www.youtube.com/@FatihMakes)). CHASE renames it, runs the AI locally, adds the features above, and changes its file handling, memory storage, network access and confirmations.

Licensed under [Creative Commons BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): personal and non-commercial use only, with credit. See `LICENSE`.

The layout of the large window is inspired by [ITACHI](https://github.com/techgptoffical/ITACHI) (MIT licence). The drawings are new; no code or artwork was copied.

`core/face_model.obj` is the [MediaPipe](https://github.com/google-ai-edge/mediapipe) canonical face model, Apache License 2.0.
