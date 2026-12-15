# Local Dictation

**Free, private voice dictation for Windows. Hold a key, talk, let go, and your words are typed wherever your cursor is.**

![Animated illustration: hold the Right Alt key, speak a sentence with "um" and a false start, release, and the cleaned-up text "The meeting is at six. Can you bring the slides?" appears in an email while the status pill goes from idle to recording to working.](docs/demo.gif)

<sub>Animated illustration of how it works, not a screen recording.</sub>

It works like Wispr Flow or Apple Dictation, but everything runs on your own PC. Speech is turned into text by [Whisper](https://github.com/SYSTRAN/faster-whisper), then tidied up by simple rules or, on stronger PCs, a small local AI model through [Ollama](https://ollama.com). No account, no subscription, and no audio or text ever leaves your computer.

[![CI](https://github.com/Devyath/WhisperDev/actions/workflows/ci.yml/badge.svg)](https://github.com/Devyath/WhisperDev/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6)
![Python 3.10-3.12](https://img.shields.io/badge/python-3.10--3.12-3776AB)

## Features

- **Push-to-talk or hands-free.** Hold the key to talk, or double-tap it to start hands-free and tap once more to stop.
- **Cleans up as you speak.** Removes "um" and "uh", repeated words, and false starts. Understands "scratch that", "new line", "bullet point", and spoken lists ("first... second...").
- **Fully offline.** After the one-time model download it never touches the internet (the only later download is the AI cleanup model, if you switch Cleanup to Full).
- **Private by default.** Nothing is saved to disk and the log never contains your words.
- **Runs on modest hardware.** Fast on an NVIDIA GPU, still usable on CPU only.
- **Custom dictionary.** Teach it names and jargon it gets wrong.
- **Tray icon and floating status pill** so you can see when it is listening.

## Install (about 5 minutes, mostly downloading)

1. **Download this project.** Click the green **Code** button on GitHub, then **Download ZIP**, and unzip it somewhere (for example your Documents folder). Or, if you use git: `git clone https://github.com/Devyath/WhisperDev.git`
2. **Double-click `Install.bat`.**

That is all. A window opens and does everything for you:

| Step | What happens |
| --- | --- |
| 1 | Finds Python, or installs it for you |
| 2 | Looks at your graphics card and picks models that fit it |
| 3 | Only if the AI cleanup is used: finds Ollama, or installs it for you, and starts it |
| 4 | Installs the Python packages into a private `.venv` folder |
| 5 | Downloads the speech model (and the AI cleanup model, if used) |
| 6 | Puts a **Local Dictation** shortcut on your Desktop and starts the app |

If Windows shows a blue "Windows protected your PC" box, click **More info** then **Run anyway**. The installer is plain text you can read in [`scripts/install.ps1`](scripts/install.ps1).

The first start can take a little longer while the models load.

### Don't have Python or Ollama?

You don't need to do anything. `Install.bat` installs whatever is missing, including the AI models. If Windows asks for permission, click **Yes**.

Only if the installer says it could not install one of them, do it by hand:

1. **Python:** open [Python 3.12](https://www.python.org/downloads/release/python-31210/), download **Windows installer (64-bit)**, and run it. Tick **Add python.exe to PATH** on the first screen.
2. **Ollama** (only if the installer asks for it): download it from [ollama.com/download](https://ollama.com/download) and run it.
3. Double-click `Install.bat` again. It carries on and downloads the models for you.

## Use it

Start **Local Dictation** from the Desktop shortcut. A small icon appears in the system tray (bottom right, near the clock) and a thin pill shows near the bottom of your screen.

| You do | What happens |
| --- | --- |
| **Hold** Right Alt, speak, release | Your words are typed at the cursor |
| **Double-tap** Right Alt | Hands-free mode. Talk as long as you like, then tap once to finish |
| Say "scratch that" | Removes the sentence you just said |
| Say "new line" or "bullet point" | Adds a line break or a list item |

**Change the key:** right-click the tray icon and choose **Dictation key**, or double-click `change_hotkey.bat`.

**Cleanup level** (tray icon, Cleanup menu):

- **Off**: exactly what Whisper heard.
- **Light**: instant rule-based fixes (fillers, repeats, "scratch that", lists). No AI model needed.
- **Full**: light fixes plus the local AI model for grammar and spoken corrections. If the model is not on your PC yet, it downloads in the background (a notice appears) and dictation keeps working meanwhile.

**Add your own words:** open `dictionary.txt` and add names or terms, one per line.

## System requirements

| | Minimum | Recommended |
| --- | --- | --- |
| OS | Windows 10 or 11 | Windows 11 |
| RAM | 8 GB | 16 GB |
| Graphics | none (CPU works, slower) | NVIDIA GPU with 6 GB or more VRAM |
| Disk | about 3 GB free | about 6 GB free |
| Other | Microphone, internet for the one-time install | |

The installer chooses for you:

| Your hardware | Speech model | Cleanup |
| --- | --- | --- |
| NVIDIA GPU, 6 GB+ | Whisper `large-v3-turbo` | Full (AI) |
| NVIDIA GPU, under 6 GB | Whisper `small` | Light (rules only) |
| No NVIDIA GPU | Whisper `small` on CPU | Light (rules only) |

You can override any of this in `settings.json` (see below).

**Full details, example graphics cards and memory use: [SYSTEM_REQUIREMENTS.md](SYSTEM_REQUIREMENTS.md).**

## Other buttons in the folder

| File | What it does |
| --- | --- |
| `Install.bat` | First-time setup (safe to run again) |
| `start_dictation.bat` | Start without the Desktop shortcut |
| `dictation_console.bat` | Start with a visible window, handy for seeing errors |
| `change_hotkey.bat` | Pick a different dictation key |
| `Update.bat` | After downloading a newer version, refresh packages and models |
| `Uninstall.bat` | Ask first, then remove the shortcut, environment and (optionally) models |

## Settings

Defaults live in [`config.py`](config.py). Your personal choices go in `settings.json`, which the installer creates and git ignores. Example:

```json
{
  "hotkey": "f9",
  "whisper_model": "small",
  "cleanup_model": "qwen3.5:4b",
  "cleanup": "light"
}
```

After changing `whisper_model` or `cleanup_model`, run `Install.bat` again to download the new model.

## Troubleshooting

| Problem | Try this |
| --- | --- |
| Nothing is typed | Run `dictation_console.bat` to see messages. Check Windows **Settings > Privacy > Microphone** is on. |
| The hotkey does not work in one app | If that app runs as Administrator, start Local Dictation as Administrator too. |
| Slow transcription | You are probably on CPU. Use a smaller model (`"whisper_model": "base"`) or an NVIDIA GPU. |
| "Ollama" errors | Full cleanup needs Ollama. Open the Ollama app from the Start menu, or choose **Light** in the tray Cleanup menu. If Ollama is not installed, double-click `Install.bat` again. |
| Installer could not install Python or Ollama, or says winget is missing | Follow [Don't have Python or Ollama?](#dont-have-python-or-ollama) |
| Wrong words | Add them to `dictionary.txt`. |

Still stuck? [Open an issue](../../issues/new/choose) and include the last lines of `data/dictation.log` (it contains timings and errors only, never your words).

## Privacy

- Audio is processed in memory and never written to disk.
- Transcripts are not stored unless you turn on `KEEP_HISTORY_HOURS` in `config.py`.
- After install, the speech model runs with Hugging Face set to offline mode.
- The only network traffic is the one-time model download (plus the AI cleanup model if you later switch to Full) and `winget` installs during setup.

## Project layout

```
dictate.py         main app: tray icon, hotkey, recording, Whisper, paste
cleanup.py         rule-based and AI text cleanup
overlay.py         floating status pill
hotkey.py, keys.py hotkey state machine and key names
config.py          defaults and overrides
setup_models.py    downloads the models
scripts/           installer and uninstaller (PowerShell)
tests/             unit tests
agent.py, tools.py optional local assistant (file sorting, PDF summaries) using the same model
```

## Contributing

Contributions are welcome, from typo fixes to new features. Read [CONTRIBUTING.md](CONTRIBUTING.md) to get set up in a few minutes. Look for issues labelled `good first issue`.

## Roadmap ideas

- macOS and Linux support
- Streaming transcription as you speak
- Per-app cleanup styles (email, chat, code)
- A settings window

## License

[MIT](LICENSE). Use it, change it, share it.

## Credits

Built on [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Ollama](https://ollama.com), [pynput](https://github.com/moses-palmer/pynput) and [pystray](https://github.com/moses-palmer/pystray).
