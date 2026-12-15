"""Download the models this tool needs. Run by the installer; safe to re-run any time.

  python setup_models.py            download whatever is missing
  python setup_models.py --check    only report what is missing

Reads the model names from config.py / settings.json, so changing them there and re-running is enough.
"""
import os
import subprocess
import sys

import cleanup_model
import config
import settings

os.environ["HF_HOME"] = str(config.WHISPER_DIR / "hf")
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ.pop("HF_HUB_OFFLINE", None)      # this script is the one place that may go online


def whisper_present() -> bool:
    from faster_whisper.utils import download_model
    try:
        download_model(config.WHISPER_MODEL, local_files_only=True, cache_dir=str(config.WHISPER_DIR))
        return True
    except Exception:
        return False


def ollama_models() -> list[str]:
    try:
        return cleanup_model.list_models()
    except Exception:
        return []


def main() -> int:
    check = "--check" in sys.argv
    ok = True

    print(f"[1/2] Speech model: Whisper {config.WHISPER_MODEL}")
    if whisper_present():
        print("      already downloaded")
    elif check:
        print("      MISSING"); ok = False
    else:
        from faster_whisper.utils import download_model
        download_model(config.WHISPER_MODEL, cache_dir=str(config.WHISPER_DIR))
        print("      downloaded")

    needs_llm = str(config.CLEANUP_MODEL)
    level = cleanup_model.effective_level(settings.load())
    if level != "full":
        print(f"[2/2] Cleanup model: not needed (cleanup is '{level}'; Ollama is only used for 'full')")
        return 0 if ok else 1
    print(f"[2/2] Cleanup model: {needs_llm} (via Ollama)")
    if cleanup_model.has_model(ollama_models(), needs_llm):
        print("      already downloaded")
    elif check:
        print("      MISSING (or Ollama is not running)"); ok = False
    else:
        r = subprocess.run(["ollama", "pull", needs_llm])
        if r.returncode != 0:
            print("      FAILED - is Ollama installed and running? Try again after starting it.")
            return 1
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
