# CHASE

**A voice assistant for your computer, in the spirit of Jarvis.** Say "Hey Chase", ask for something, and it answers out loud and does it: opens apps, clicks through them for you, manages files, searches the web and reads your screen. The AI runs on your own computer, with no API key and no usage limit.

![CHASE in Jarvis mode, with the arc reactor in the centre, system readings on the left and the conversation on the right](docs/images/jarvis.png)

CHASE is a modified version of [Mark LV](https://github.com/FatihMakes/Mark-LV) by **FatihMakes**. See [Credits and licence](#credits-and-licence). The pictures on this page are the real interface with example conversations.

**Contents:** [Three modes](#three-modes) · [The orb](#the-orb) · [What it can do](#what-it-can-do) · [Install](#install) · [How it works](#how-it-works) · [Controls and settings](#controls-and-settings) · [Safety](#safety) · [Your data](#your-data) · [Plugins](#plugins) · [Troubleshooting](#troubleshooting) · [Project layout](#project-layout) · [Credits and licence](#credits-and-licence)

## Three modes

Each mode changes the colour, the centrepiece, the voice and the manner of speaking. The name stays CHASE.

| Friday | Ultron |
|---|---|
| ![Friday mode: amber, with three rings in orbit](docs/images/friday.png) | ![Ultron mode: red, with a crystal cage](docs/images/ultron.png) |

- **Jarvis:** blue, an arc reactor, calm and courteous.
- **Friday:** amber, three rings in orbit, warm and informal.
- **Ultron:** red, a crystal cage, cold and theatrical.

Say "switch to Ultron mode", press its button at the bottom of the large window, or right-click the orb. To keep a mode but change its colour or voice, use **Settings → Personalise**; choosing a mode again sets both back.

## The orb

CHASE starts as a small orb in the corner of the screen and sleeps until you say **"Hey Chase"** (or "Hey" and the name you gave it).

![The orb in four moments: asleep, answering a question, working inside an app, and asking before it restarts the computer](docs/images/orb.png)

*Asleep, answering, working inside an app, and asking before it restarts the computer.*

You can go straight on: "Hey Chase, open Notepad". After an answer it listens for 10 more seconds, so a follow-up needs no name, and then it goes back to sleep.

| Do this | To |
|---|---|
| Click | Wake it, send it back to sleep, or cut an answer short |
| Drag | Move it; it remembers the place |
| Double-click | Open the large window. Closing that window brings the orb back |
| Right-click | Change mode, mute or quit |
| Say "bye" or "good night" | Send it to sleep at once |
| Say "quit" or "close yourself" | Close the program |

While it sleeps, sound is checked for the name on this computer and then thrown away. To have CHASE listen all the time instead, switch off **Sleep until "Hey Chase"** under **Controls**; the spoken morning briefing only runs that way.

## What it can do

| | Try saying |
|---|---|
| **Control the computer:** apps, music, volume, brightness, windows | "Next song", "Volume up", "Open Notepad" |
| **Work inside apps** (Windows): it reads the window, then clicks and types step by step | "Open Spotify and play my liked songs" |
| **Work on selected text** | "Explain this", "Make this more polite" |
| **Manage files:** find, read, write, move, rename and organise, with undo | "Move the PDFs on my desktop into Documents", "Undo that" |
| **Read a file you drop on the window** | "Summarise this" |
| **Use the web:** search, news, weather, flights and browser control | "What's the weather tomorrow?" |
| **See** your screen or webcam | "What's on my screen?" |
| **Remind:** timers, alarms and reminders, shown even when CHASE is closed | "Remind me at six to call home" |
| **Keep notes and lists** | "Add milk to my shopping list" |
| **Remember** facts about you and look up past conversations | "What did we talk about yesterday?" |
| **Send messages** through WhatsApp, Telegram and others | "Message Sam that I'm running late" |
| **Play video and YouTube** | "Play a lo-fi mix on YouTube" |
| **Install and update games** from Steam and Epic | "Update my Steam games" |
| **Write and run code** | "Write a script that renames these files" |

More about talking to it:

- **Interrupt it.** Talk over a reply and it stops within about half a second; "yeah" or "okay" does not stop it. You can also correct yourself while it is still thinking.
- **Redirect it.** While it works inside an app, say "no, the other one", or give it another task to do next. It needs no "Hey Chase" until the job is done.
- **Dictate** (Windows). Hold Right Ctrl in any app, speak, let go, and your words are typed there. Switch it on under **Controls**.
- **Type instead,** in the box at the bottom of the large window.
- **Use it from your phone.** Open **Settings → Use from your phone** and scan the QR code. The phone must be on the same Wi-Fi.
- **In a busy room,** switch on **Only answer to its name** under **Controls**. CHASE then ignores anything that does not include its name, except a follow-up straight after its reply.

It understands spoken English.

## Install

You need:

- **Python** 3.11 or newer (tested up to 3.13; newer versions usually work)
- **[Ollama](https://ollama.com)**, which runs the AI model
- **A microphone and speakers**
- **A graphics card with 6 GB of memory or more** for quick replies. Without one it still runs, but answers slowly.

CHASE runs on Windows, macOS and Linux. Working inside apps and dictation are Windows only.

```bash
git clone https://github.com/ya5ir-dev/CHASE.git
cd CHASE
python setup.py              # installs what your system needs
ollama pull qwen3.5:4b       # the AI model, about 3.3 GB
python main.py
```

The first start also downloads the speech files it does not find on your computer. After that, look for the orb at the bottom right of your screen.

To start it without a terminal, use **Settings → Create desktop shortcut**, or switch on **Start with Windows** in the same menu.

## How it works

```mermaid
flowchart LR
    you([You speak]) --> wake{Heard<br/>Hey Chase?}
    wake -- no --> bin[Sound is thrown away]
    wake -- yes --> ears[Whisper<br/>speech to text]
    ears --> brain[Qwen in Ollama<br/>decides what to do]
    brain <--> tools[Skills<br/>apps, files, web, screen]
    tools -. risky step .-> ask[Asks you to press a button]
    brain --> voice[Kokoro<br/>text to speech]
    voice --> reply([CHASE answers])
```

| Job | Runs on |
|---|---|
| Thinking, seeing, using tools | `qwen3.5:4b` in Ollama, on the graphics card |
| Hearing (English) | Whisper `base.en`, on the processor |
| Speaking | Kokoro, on the processor |

Plain commands such as "next song" or "volume up" skip the AI and run at once.

If Ollama does not list the model, for example because its folder was moved to another drive, CHASE starts its own private copy and closes it on exit.

To use Google's Gemini instead, add `"ai_provider": "gemini"` and your `gemini_api_key` to `config/api_keys.json`. CHASE never switches to it by itself.

## Controls and settings

![The Controls menu, the Settings menu and the Personalise window](docs/images/menus.png)

**Controls** holds the everyday switches, **Settings** the things you set once, and **Personalise** the name, voice and colour.

| Key | What it does |
|---|---|
| F4 | Microphone on or off |
| Esc | Stop talking |
| F11 | Full screen |
| Ctrl+Space | Push to talk, when switched on under Controls |
| Right Ctrl (hold) | Dictate into any app, when switched on under Controls (Windows) |

F4, Esc and F11 work while the large window is in front.

## Safety

- Restarting, shutting down, switching Wi-Fi, and running AI-written desktop code all wait for you to press a button on screen.
- When CHASE works inside an app, moving the mouse, pressing Escape or saying "stop" ends it. It waits for you to press a button before clicking anything named like Send, Buy or Delete, never fills in password or card fields, and stays out of command windows. Buttons are recognised by their English names.
- Moving or copying a file never overwrites another one.
- Phone access is off until you open **Use from your phone**.

Like any AI, it can misunderstand you or get facts wrong. Check anything important.

## Your data

| What | Where |
|---|---|
| Settings, and the Gemini key if you use one | `config/api_keys.json` (plain text, so treat it like a password) |
| Phone connection certificate | `config/certs/` |
| What CHASE remembers | `memory/long_term.json` |
| Past conversations (90 days), notes and lists | `memory/chase.db` (not encrypted; delete conversations under **Settings → Memory**) |

Git ignores all of these. Your voice, screen and conversations stay on this computer. Web searches, weather, flights and similar requests still go to the internet. If you switch to Gemini, your voice is streamed to Google.

## Plugins

A plugin is one Python file that teaches CHASE a new skill:

```python
# plugins/coin.py
import random

PLUGIN = {
    "name": "flip_coin",
    "description": "Flips a coin. Use when the user asks for heads or tails.",
    "parameters": {"type": "OBJECT", "properties": {}, "required": []},
}

def run(parameters: dict, player=None, session_memory=None) -> str:
    return random.choice(["Heads.", "Tails."])
```

Save it in `plugins/` and restart CHASE. The text that `run` returns is what CHASE works from when it answers. For a skill that takes details from the user, start from [`plugins/_template.py`](plugins/_template.py). Switch plugins on and off under **Settings → Plugins**.

## Troubleshooting

| Problem | Try this |
|---|---|
| "The AI model is missing" | Run `ollama pull qwen3.5:4b` |
| Replies are slow | Close games and other programs that use the graphics card |
| It does not hear you | Check the microphone under **Settings → Audio devices**, and that it is not muted (F4) |
| Browser control does not work | Run `python -m playwright install chromium firefox` |
| YouTube videos will not play | Run `pip install -U yt-dlp` |
| Volume, brightness or reminders do nothing on Linux | Install the tools that `python setup.py` lists at the end |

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
| `docs/images/` | The pictures on this page |
| `tests/` | Run with `python -m unittest discover tests` |

## Credits and licence

Original project: **Mark LV** by FatihMakes ([GitHub](https://github.com/FatihMakes/Mark-LV), [YouTube](https://www.youtube.com/@FatihMakes)). CHASE renames it, runs the AI locally, adds the orb, the three modes, working inside apps and dictation, and changes its file handling, memory storage, network access and confirmations.

Licensed under [Creative Commons BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): personal and non-commercial use only, with credit. See [`LICENSE`](LICENSE).

The layout of the large window is inspired by [ITACHI](https://github.com/techgptoffical/ITACHI) (MIT licence). The drawings are new; no code or artwork was copied.

`core/face_model.obj` is the [MediaPipe](https://github.com/google-ai-edge/mediapipe) canonical face model, Apache License 2.0.

Jarvis, Friday and Ultron are characters owned by Marvel. This is a fan project with no connection to Marvel.
