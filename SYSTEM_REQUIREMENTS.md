# Which PCs can run Local Dictation?

Short answer: **any Windows 10/11 PC with 8 GB of RAM and a microphone can run it.** An NVIDIA graphics card makes it much faster and unlocks the best-quality models.

`Install.bat` checks your graphics card and picks the right setup for you, so you do not need to choose anything yourself. This page explains what you will get.

## Quick check: what do I have?

- **Graphics card:** press `Ctrl + Shift + Esc` to open Task Manager, go to **Performance** and click **GPU**. The name is shown top right, and **Dedicated GPU memory** is your VRAM.
- **RAM:** in the same Performance tab, click **Memory**.
- **Windows version:** press `Win + R`, type `winver`, press Enter.

## The three setups

| | Best | Good | Basic |
| --- | --- | --- | --- |
| **Graphics card** | NVIDIA, **6 GB+ VRAM** | NVIDIA, under 6 GB VRAM | No NVIDIA card (Intel, AMD, or none) |
| **RAM** | 16 GB | 8 GB+ | 8 GB+ (16 GB recommended) |
| **Speech model** | Whisper `large-v3-turbo` on GPU | Whisper `small` on GPU | Whisper `small` on CPU |
| **Text cleanup** | Full (local AI + rules) | Light (rules only) | Light (rules only) |
| **Accuracy** | Excellent, handles accents and jargon well | Good | Good |
| **Speed** | Near-instant for short phrases | Fast | Noticeably slower; a few seconds for a sentence on a modern CPU |
| **Free disk space** | about 8 GB | about 5 GB | about 3 GB |

Speed depends heavily on your exact hardware; treat the descriptions above as a rough guide.

### Example graphics cards for each setup

| Setup | NVIDIA cards (desktop or laptop) |
| --- | --- |
| **Best** (6 GB+) | RTX 2060, RTX 3060 / 3060 Ti / 3070 / 3080 / 3090, RTX 4060 / 4060 Ti / 4070 / 4080 / 4090, RTX 50-series, GTX 1660 / 1660 Ti / 1660 Super |
| **Good** (under 6 GB) | GTX 1650, RTX 2050, RTX 3050 4 GB |
| **Basic** (CPU) | Intel Iris / UHD graphics, AMD Radeon cards, any PC without a separate graphics card |

**Older NVIDIA cards** (GTX 10-series such as the 1050 Ti, 1070, 1080, and MX laptop chips) are too old for the GPU speech mode. The installer detects this and sets them up for CPU speech, so expect Basic-setup speed for speech.

Tested by the author on an **RTX 4060 Laptop GPU (8 GB)** with the Best setup.

## Minimum for every setup

| Part | Minimum |
| --- | --- |
| Operating system | Windows 10 or Windows 11 (64-bit) |
| Processor | Any 64-bit CPU from roughly the last 8 years (4 cores or more recommended for the Basic setup) |
| RAM | 8 GB |
| Microphone | Any. A headset mic gives the best accuracy |
| Internet | Only during install, to download Python, the models and, on the Best setup, Ollama (roughly 1 to 6 GB depending on the setup) |

## How the memory is used

| Piece | Size on disk | Memory while running |
| --- | --- | --- |
| Whisper `large-v3-turbo` | about 1.6 GB | about 2 GB of VRAM |
| Whisper `small` | about 0.5 GB | about 1 GB of VRAM or RAM |
| Cleanup AI `qwen3.5:4b` (through Ollama; only used by Full cleanup) | about 3.3 GB | about 3.5 to 4 GB of VRAM |
| The app itself and the Python environment | about 1 to 3 GB (more with NVIDIA libraries) | small |

To keep your PC free for other work, the models unload themselves after a while unused (Whisper after 10 minutes and the cleanup AI after 10 minutes, both adjustable in `config.py`). The first dictation after that takes a few seconds longer while they load again.

## Not supported (yet)

- **macOS and Linux.** The hotkey, tray and paste code are Windows-only. Help porting it is welcome, see [CONTRIBUTING.md](CONTRIBUTING.md).
- **AMD or Intel GPU acceleration for speech.** The speech engine only uses NVIDIA (CUDA) cards, so these PCs use the CPU for speech. Ollama may still use a supported AMD card for the cleanup AI.
- **32-bit Windows and Windows 7/8.**

## Changing the setup yourself

Have a strong CPU and want better accuracy, or a big GPU and want something lighter? Edit `settings.json` in the project folder:

```json
{
  "whisper_model": "large-v3-turbo",
  "cleanup": "full"
}
```

Then double-click `Install.bat` again to download anything new (Ollama and the AI cleanup model are only fetched when `cleanup` is `full`; choosing Full in the tray menu also downloads the AI model if it is missing). Whisper models from smallest and fastest to largest and most accurate: `tiny`, `base`, `small`, `medium`, `large-v3-turbo`, `large-v3`. English-only versions (`tiny.en`, `base.en`, `small.en`, `medium.en`) are a little more accurate for English.

## Tell us how it runs

Got it working on hardware not listed here, or found it too slow? Please open an issue with your CPU, GPU, RAM and the setup you used. It helps everyone pick the right settings.
