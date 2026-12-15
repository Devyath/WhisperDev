# Changelog

All notable changes are listed here. Format based on [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

## [1.0.0]

### Added
- One-click `Install.bat`: installs Python (and Ollama, only when the AI cleanup is used) if missing, picks models for your hardware, downloads them, creates a Desktop shortcut and starts the app.
- `Update.bat` and `Uninstall.bat` (which asks for confirmation before removing anything).
- CPU-only and low-VRAM profiles. They skip Ollama and the AI cleanup model; choosing Full in the tray downloads the model in the background, with a notification.
- Per-machine overrides in `settings.json` (`whisper_model`, `cleanup_model`, `cleanup`, `hotkey`).
- Unit tests and GitHub Actions CI.
- `SYSTEM_REQUIREMENTS.md` listing which PCs and graphics cards can run it.
- README, contributing guide, issue and pull request templates.

### Changed
- CUDA libraries moved to `requirements-gpu.txt` and only installed on NVIDIA machines.
